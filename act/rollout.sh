#!/usr/bin/env bash
# 학습한 정책을 팔에서 단독 실행 (평가용, 14강 방식)
#   bash act/rollout.sh left                                   # act_left_v1 의 last
#   bash act/rollout.sh left outputs/train/act_left_v1/checkpoints/006000/pretrained_model
# 평가할 때는 카메라·시작 자세·박스 위치를 매번 같게 두고 성공/실패와 실패 상황을 기록한다.
set -euo pipefail
cd "$(dirname "$0")"
source ./env.sh

SIDE=${1:?left 또는 right}
POLICY=${2:-outputs/train/act_${SIDE}_v1/checkpoints/last/pretrained_model}

lerobot-rollout --strategy.type=base \
  --robot.type=so101_follower --robot.port="$FOLLOWER" --robot.id="$FOLLOWER_ID" \
  --robot.cameras="$CAMS" \
  --policy.path="$POLICY" \
  --task="$(task_of "$SIDE")" --duration=20
