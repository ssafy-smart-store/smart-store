#!/usr/bin/env bash
# Kaggle 노트북에서 ACT / Diffusion 학습 (1만 스텝마다 저장, 12시간 제한에 걸리면 다음 실행에서 이어서)
#
# [준비] Kaggle 노트북 설정: Accelerator = GPU T4 x2 (P100은 이 torch 버전에서 지원 안 됨), Internet = On
#        Add Input: 데이터셋(pick_box_... 폴더를 올린 Kaggle Dataset)
# [실행] 셀 하나에 이 파일 내용을 통째로 붙여 넣고 맨 위에 %%bash 를 붙인 뒤, 아래 두 줄만 고친다:
POLICY=${POLICY:-act}                          # act 또는 diffusion
DS=${DS:-pick_box_all140}            # 데이터셋 폴더 이름
STEPS=${STEPS:-100000}
SAVE=${SAVE:-10000}                            # 저장 간격 (1만이면 1·2·…·10만 = 10개, rollout 비교용)
WANDB=${WANDB:-false}                          # true 로 바꾸면 W&B(wandb.ai)에서 loss 그래프를 실시간으로 봄 (API 키 필요)
# 끝까지 돌리려면 Save Version → "Save & Run All (Commit)". 결과는 Output 탭의 <POLICY>_box/ 와 <POLICY>_box.log
# 12시간 안에 안 끝나면: 새 버전에서 Add Input 으로 "이전 버전의 Output"을 추가하고 다시 실행 → 마지막 저장분부터 이어서 학습
set -euo pipefail
trap 'echo "!! 실패: ${LINENO}번째 줄: ${BASH_COMMAND}"' ERR
W=/kaggle/working
RUN=${POLICY}_box

# W&B: 키를 Kaggle Secrets(이름 WANDB_API_KEY, 이 노트북에 체크)에서 직접 읽는다. 없으면 W&B만 끄고 학습은 계속.
if [[ $WANDB == true && -z "${WANDB_API_KEY:-}" ]]; then
  WANDB_API_KEY=$(python3 -c "from kaggle_secrets import UserSecretsClient as U; print(U().get_secret('WANDB_API_KEY'))" 2>/dev/null || true)
  export WANDB_API_KEY
fi
if [[ $WANDB == true && -z "${WANDB_API_KEY:-}" ]]; then
  echo "!! W&B 키가 없어서 W&B 없이 학습합니다 (Add-ons → Secrets 에 WANDB_API_KEY 추가 + 이 노트북 체크)"
  WANDB=false
fi
echo "W&B: $WANDB"

echo "== 1. Python 3.12 환경 + LeRobot 0.6.0 설치 (LeRobot이 3.12 이상 필요)"
pip install -q uv
uv --version
[[ -x /tmp/venv/bin/python ]] || uv venv -q -p 3.12 /tmp/venv
[[ -d /tmp/lerobot ]] || git clone -q -b v0.6.0 --depth 1 https://github.com/huggingface/lerobot.git /tmp/lerobot
uv pip install -q -p /tmp/venv/bin/python torch==2.11.0 torchvision==0.26.0 --index-url https://download.pytorch.org/whl/cu128
EXTRA=dataset,training; [[ $POLICY == diffusion ]] && EXTRA=$EXTRA,diffusion
uv pip install -q -p /tmp/venv/bin/python -e "/tmp/lerobot[$EXTRA]"
export PATH=/tmp/venv/bin:$PATH
python -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')"

echo "== 2. 데이터셋 찾기"
# Kaggle은 zip을 풀 때 맨 위 폴더를 빼기도 해서, 폴더 이름과 상관없이 LeRobot 데이터셋(meta/info.json)을 찾는다
INFO=$(find /kaggle/input -path "*/$DS/meta/info.json" 2>/dev/null | head -1)
[[ -n "$INFO" ]] || INFO=$(find /kaggle/input -path "*/meta/info.json" -not -path "*/checkpoints/*" 2>/dev/null | head -1)
if [[ -z "$INFO" ]]; then
  echo "LeRobot 데이터셋(meta/info.json)을 /kaggle/input 에서 못 찾음. 지금 들어 있는 것:"
  find /kaggle/input -maxdepth 4 | head -40
  exit 1
fi
SRC=$(dirname "$(dirname "$INFO")")
echo "데이터셋: $SRC"
mkdir -p /tmp/data/ssafy_task
[[ -d /tmp/data/ssafy_task/$DS ]] || cp -r "$SRC" /tmp/data/ssafy_task/$DS
export HF_LEROBOT_HOME=/tmp/data

echo "== 3. 이전 실행의 저장분이 있으면 이어서"
PREV=$(find /kaggle/input -type d -path "*/$RUN/checkpoints" 2>/dev/null | head -1 || true)
if [[ -n "$PREV" && ! -d $W/$RUN ]]; then
  cp -r "${PREV%/checkpoints}" $W/$RUN
  [[ -f "${PREV%/$RUN/checkpoints}/$RUN.log" ]] && cp "${PREV%/$RUN/checkpoints}/$RUN.log" $W/ || true
fi
# 가장 큰 번호의 저장분을 찾고, last 를 그쪽 링크로 다시 만든다 (Kaggle Output 은 링크를 폴더로 바꿔 저장할 수 있음)
# 12시간 제한으로 저장 도중 끊긴 저장분(training_state 없음)은 건너뛴다
LATEST=$(ls -d $W/$RUN/checkpoints/[0-9]*/training_state 2>/dev/null | sort | tail -1 || true)
LATEST=${LATEST%/training_state}
if [[ -n "$LATEST" ]]; then
  for d in $W/$RUN/checkpoints/[0-9]*; do [[ "$d" > "$LATEST" ]] && { echo "끊긴 저장분 삭제: $(basename "$d")"; rm -rf "$d"; }; done
  rm -rf $W/$RUN/checkpoints/last
  ln -s "$(basename "$LATEST")" $W/$RUN/checkpoints/last
fi

# 용량 절약 (Kaggle Output 20GB 제한): 마지막 저장분만 이어 학습용 상태(training_state, 옵티마이저)를 남기고,
# 이전 저장분은 모델(pretrained_model)만 남긴다. rollout 비교에는 pretrained_model만 있으면 된다.
( while sleep 60; do
    L=$(ls -d $W/$RUN/checkpoints/[0-9]* 2>/dev/null | sort | tail -1)
    for d in $W/$RUN/checkpoints/[0-9]*; do [[ "$d" != "$L" ]] && rm -rf "$d/training_state"; done
  done ) 2>/dev/null &
CLEAN=$!
trap 'kill $CLEAN 2>/dev/null' EXIT

cd $W
if [[ -n "$LATEST" ]]; then
  echo "이어서 학습: $(basename "$LATEST") 스텝부터"
  lerobot-train --config_path=$LATEST/pretrained_model/train_config.json --resume=true --steps=$STEPS \
    2>&1 | tee -a $W/$RUN.log
else
  ARGS=(--policy.type=$POLICY --batch_size=8)
  [[ $POLICY == diffusion ]] && ARGS=(--policy.type=diffusion --policy.resize_shape="[224, 224]" --batch_size=8)
  lerobot-train --dataset.repo_id=ssafy_task/$DS "${ARGS[@]}" \
    --policy.device=cuda --policy.push_to_hub=false \
    --output_dir=$W/$RUN --job_name=$RUN \
    --steps=$STEPS --save_freq=$SAVE --log_freq=100 --wandb.enable=${WANDB:-false} --wandb.disable_artifact=true \
    2>&1 | tee $W/$RUN.log
fi
echo "== 끝. Output 탭에서 $RUN/checkpoints/<스텝>/pretrained_model 을 받으면 된다"
