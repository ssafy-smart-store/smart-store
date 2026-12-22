#!/usr/bin/env bash
# ACT 데이터 녹화 (리더 팔로 텔레옵). 동작은 하나: 팔 앞쪽 가까이 둔 작은 정사각형 박스를 집어
# 먼 쪽(TurtleBot3 트레이 자리)에 놓는다. 무슨 상품인지는 컨베이어에서 인식하므로 팔은 구분하지 않는다.
#   새로 녹화:   bash act/record.sh 50
#   이어 녹화:   bash act/record.sh 30 ssafy_task/pick_box_20261221_101500   (num은 "추가할 개수")
# 녹화 중 키: → 에피소드 일찍 끝내기, ← 다시 찍기, ESC 종료
# 규칙: 매 에피소드 같은 대기 자세에서 시작해 같은 대기 자세로 끝낸다.
#       박스 시작 위치는 정해 둔 자리 근처에서 조금씩(1~2cm) 바꿔 가며 찍으면 실제에서 덜 빗나간다.
set -euo pipefail
cd "$(dirname "$0")"
source ./env.sh

NUM=${1:-50}
RESUME_REPO=${2:-}

if [[ -n "$RESUME_REPO" ]]; then
  REPO=$RESUME_REPO; EXTRA=(--resume=true)
else
  REPO=$DATA_PREFIX/${NAME:-pick_box}; EXTRA=()   # NAME=... 으로 이름 앞부분을 바꿀 수 있음
fi

lerobot-record \
  --robot.type=so101_follower --robot.port="$FOLLOWER" --robot.id="$FOLLOWER_ID" \
  --robot.cameras="$CAMS" \
  --teleop.type=so101_leader --teleop.port="$LEADER" --teleop.id="$LEADER_ID" \
  --dataset.repo_id="$REPO" \
  --dataset.single_task="$TASK" \
  --dataset.num_episodes="$NUM" --dataset.episode_time_s=30 --dataset.reset_time_s=20 \
  --dataset.push_to_hub=false --display_data=true \
  --dataset.streaming_encoding=true --dataset.encoder_threads=2 \
  "${EXTRA[@]}"
# streaming_encoding: 녹화하면서 바로 영상 압축 → 에피소드 끝나고 저장할 때 기다리지 않음
# (끄면 매 에피소드 끝마다 카메라 2대 x 30초 영상을 한꺼번에 압축하느라 다음 녹화가 늦게 시작된다)

echo
echo "저장된 데이터셋 이름(뒤에 날짜·시각이 붙음)을 확인해서 적어 두세요:"
ls -dt ~/.cache/huggingface/lerobot/$DATA_PREFIX/${NAME:-pick_box}_* 2>/dev/null | head -3
