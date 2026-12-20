#!/usr/bin/env bash
# ACT 데이터 녹화 (리더 팔로 텔레옵)
#   새로 녹화:   bash act/record.sh left 50
#   이어 녹화:   bash act/record.sh left 30 ssafy_task/pick_left_20261221_101500   (num은 "추가할 개수")
# 녹화 중 키: → 에피소드 일찍 끝내기, ← 다시 찍기, ESC 종료
# 규칙: 매 에피소드 같은 대기 자세에서 시작해 같은 대기 자세로 끝낸다. 반대쪽 박스도 그대로 둔다.
set -euo pipefail
cd "$(dirname "$0")"
source ./env.sh

SIDE=${1:?left 또는 right}
NUM=${2:-50}
RESUME_REPO=${3:-}

if [[ -n "$RESUME_REPO" ]]; then
  REPO=$RESUME_REPO; EXTRA=(--resume=true)
else
  REPO=$DATA_PREFIX/pick_$SIDE; EXTRA=()
fi

lerobot-record \
  --robot.type=so101_follower --robot.port="$FOLLOWER" --robot.id="$FOLLOWER_ID" \
  --robot.cameras="$CAMS" \
  --teleop.type=so101_leader --teleop.port="$LEADER" --teleop.id="$LEADER_ID" \
  --dataset.repo_id="$REPO" \
  --dataset.single_task="$(task_of "$SIDE")" \
  --dataset.num_episodes="$NUM" --dataset.episode_time_s=15 --dataset.reset_time_s=10 \
  --dataset.push_to_hub=false --display_data=true \
  "${EXTRA[@]}"

echo
echo "저장된 데이터셋 이름(뒤에 날짜·시각이 붙음)을 확인해서 적어 두세요:"
ls -dt ~/.cache/huggingface/lerobot/$DATA_PREFIX/pick_${SIDE}_* 2>/dev/null | head -3
