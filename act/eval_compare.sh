#!/usr/bin/env bash
# 체크포인트 여러 개를 실물로 번갈아 돌려서 성공률 비교 (한 번씩 돌아가며 반복 → 시간·조명 변화가 한쪽에 몰리지 않게)
#
#   bash act/eval_compare.sh                       # Diffusion 1만·5만·10만, 각 5회
#   TRIALS=3 bash act/eval_compare.sh
#   bash act/eval_compare.sh 이름=경로 이름=경로 ...   # 직접 고르기 (ACT도 됨: act_v1=outputs/train/act_box_v1/checkpoints/last/pretrained_model)
#
# 매 회: 박스를 기준 위치에 놓고 Enter → rollout → 결과 입력.  결과는 outputs/eval/<시각>.csv
# Diffusion은 DDIM 10스텝으로 돌린다 (기본 DDPM 100스텝은 이 PC에서 덩어리 하나에 2.9초라 팔이 멈칫거림, DDIM 10은 0.28초).
# 웹 카메라 서비스가 SO-101 카메라를 잡고 있으면 rollout이 카메라를 못 열어서, 시작할 때 서비스를 끈다.
set -euo pipefail
cd "$(dirname "$0")"
source ./env.sh

TRIALS=${TRIALS:-5}
DURATION=${DURATION:-40}
DDIM_STEPS=${DDIM_STEPS:-10}
D=outputs/train/diffusion_box_kaggle/diffusion_box/checkpoints
if (( $# )); then CANDS=("$@"); else
  CANDS=("diff_10k=$D/010000/pretrained_model" "diff_50k=$D/050000/pretrained_model" "diff_100k=$D/100000/pretrained_model")
fi

command -v lerobot-rollout >/dev/null || { echo "lerobot-rollout이 없습니다: conda activate lerobot 후 실행"; exit 1; }
for c in "${CANDS[@]}"; do
  [[ -f "${c#*=}/config.json" ]] || { echo "체크포인트 없음: ${c#*=}"; exit 1; }
done

if pgrep -f "[r]ealsense_stream.py" >/dev/null; then
  echo "웹 카메라 서비스를 끕니다 (SO-101 카메라를 rollout이 써야 함). 비교가 끝나면 control_pc 의 camera 탭에서 다시 실행하세요."
  pkill -INT -f "[r]ealsense_stream.py"; sleep 2
fi
if curl -sf -m 1 http://127.0.0.1:8100/status | grep -q '"RUNNING"'; then
  echo "SO-101 worker가 작업 중입니다. 끝난 뒤 다시 실행하세요."; exit 1
fi

mkdir -p outputs/eval
CSV=outputs/eval/$(date +%Y%m%d_%H%M%S).csv
echo "trial,name,result,seconds,note,policy" > "$CSV"
echo "결과 파일: $CSV   (후보 ${#CANDS[@]}개 x ${TRIALS}회, 회당 최대 ${DURATION}초)"
echo "결과 입력: s=성공  g=잡기 실패  p=놓기 실패(트레이 밖)  x=기타   / q=그만"

declare -A OK RUNS
trial=0
for ((r = 1; r <= TRIALS; r++)); do
  for c in "${CANDS[@]}"; do
    name=${c%%=*}; path=${c#*=}; trial=$((trial + 1))
    extra=()
    grep -q '"type": *"diffusion"' "$path/config.json" &&
      extra=(--policy.noise_scheduler_type=DDIM --policy.num_inference_steps="$DDIM_STEPS")
    echo
    echo "=== $trial / $(( TRIALS * ${#CANDS[@]} ))  [$name]  (어떤 모델인지 보지 않고 평가하려면 화면을 가리세요)"
    read -rp "박스를 기준 위치에, 팔을 대기 자세로 두고 Enter (q=그만): " go
    [[ $go == q ]] && break 2
    t0=$(date +%s)
    lerobot-rollout --strategy.type=base \
      --robot.type=so101_follower --robot.port="$FOLLOWER" --robot.id="$FOLLOWER_ID" \
      --robot.cameras="$CAMS" --policy.path="$path" "${extra[@]}" \
      --task="$TASK" --duration="$DURATION" > "outputs/eval/last_rollout.log" 2>&1 ||
      { echo "!! rollout 실패 (outputs/eval/last_rollout.log 마지막 줄):"; tail -3 outputs/eval/last_rollout.log; }
    secs=$(( $(date +%s) - t0 ))
    while read -rp "결과 [s/g/p/x]: " res && [[ ! $res =~ ^[sgpx]$ ]]; do :; done
    read -rp "메모(없으면 Enter): " note
    echo "$trial,$name,$res,$secs,\"${note//\"/\'}\",$path" >> "$CSV"
    RUNS[$name]=$(( ${RUNS[$name]:-0} + 1 ))
    [[ $res == s ]] && OK[$name]=$(( ${OK[$name]:-0} + 1 ))
  done
done

echo
echo "=== 결과 ($CSV)"
for c in "${CANDS[@]}"; do
  name=${c%%=*}
  n=${RUNS[$name]:-0}; s=${OK[$name]:-0}
  printf "%-12s 성공 %d / %d" "$name" "$s" "$n"
  (( n )) && printf "  (%d%%)" $(( 100 * s / n ))
  printf "   실패: %s\n" "$(awk -F, -v n="$name" '$2==n && $3!="s"{print $3}' "$CSV" | sort | uniq -c | tr -s ' \n' ' ')"
done
