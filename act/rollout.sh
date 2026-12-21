#!/usr/bin/env bash
# 학습한 정책을 팔에서 단독 실행 (평가용, 14강 방식)
#   bash act/rollout.sh                                         # act_box_v1 의 last
#   bash act/rollout.sh outputs/train/act_box_v1/checkpoints/006000/pretrained_model
# 평가할 때는 카메라·시작 자세·박스 위치를 매번 같게 두고 성공/실패와 실패 상황을 기록한다.
set -euo pipefail
cd "$(dirname "$0")"
source ./env.sh

POLICY=${1:-outputs/train/act_box_v1/checkpoints/last/pretrained_model}

lerobot-rollout --strategy.type=base \
  --robot.type=so101_follower --robot.port="$FOLLOWER" --robot.id="$FOLLOWER_ID" \
  --robot.cameras="$CAMS" \
  --policy.path="$POLICY" \
  --task="$TASK" --duration=35
