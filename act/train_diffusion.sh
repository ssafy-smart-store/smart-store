#!/usr/bin/env bash
# Diffusion Policy 학습 (16강 방식). ACT와 같은 데이터셋을 쓴다.
#   테스트:  bash act/train_diffusion.sh ssafy_task/pick_box_20261221_163442 test   # 50스텝, 오류만 확인
#   본 학습: bash act/train_diffusion.sh ssafy_task/pick_box_20261221_163442 v1     # 기본 100000스텝
# 결과: act/outputs/train/diffusion_box_<ver>/checkpoints/<스텝>/pretrained_model  (1/5마다 저장 = 5개)
#       act/outputs/train/diffusion_box_<ver>.log  (loss 등 학습 로그)
#   → 이 PC로 가져와서 bash act/rollout.sh <그 경로> 로 실행 (rollout은 정책 종류를 자동으로 읽는다)
# 다른 PC에서 돌릴 때: 데이터셋 폴더 ~/.cache/huggingface/lerobot/ssafy_task/<이름> 을 같은 경로로 복사.
# GPU 메모리가 모자라면(CUDA out of memory) BATCH=4 bash act/train_diffusion.sh ...
# 비교는 스텝 수·loss가 아니라 실제 성공률로 한다 (ACT와 loss 단위가 다름).
set -euo pipefail
cd "$(dirname "$0")"

REPO=${1:?데이터셋 이름 (날짜·시각 포함)}
VER=${2:?test | v1 | v2 ...}
STEPS=${3:-100000}
[[ "$VER" == test ]] && STEPS=50
SAVE=$(( STEPS / 5 ))

# 학습 중 노트북이 절전 모드로 가면 GPU가 먹통이 되므로 막아 둔다. Kaggle 등에는 없으면 생략.
INHIBIT=()
systemd-inhibit --list >/dev/null 2>&1 && INHIBIT=(systemd-inhibit --what=sleep:idle:handle-lid-switch --why="lerobot 학습")

mkdir -p outputs/train
"${INHIBIT[@]}" lerobot-train \
  --dataset.repo_id="$REPO" \
  --policy.type=diffusion --policy.device=cuda --policy.push_to_hub=false \
  --policy.resize_shape="[224, 224]" \
  --output_dir="outputs/train/diffusion_box_${VER}" --job_name="diffusion_box_${VER}" \
  --batch_size="${BATCH:-8}" --steps="$STEPS" --save_freq="$SAVE" --log_freq=100 \
  --wandb.enable="${WANDB:-false}" 2>&1 | tee "outputs/train/diffusion_box_${VER}.log"
