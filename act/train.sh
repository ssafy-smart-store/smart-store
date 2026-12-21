#!/usr/bin/env bash
# ACT 학습 (12강 방식: 200스텝 테스트 -> 본 학습)
#   테스트:  bash act/train.sh ssafy_task/pick_box_20261221_101500 test     # 200스텝, 오류만 확인
#   본 학습: bash act/train.sh ssafy_task/pick_box_20261221_101500 v1       # 10000스텝
# 결과: act/outputs/train/act_box_<ver>/checkpoints/{002000,...,last}/pretrained_model
# 참고: 실습 때 RTX 4050 노트북에서 5000스텝(배치 8)에 약 45분
set -euo pipefail
cd "$(dirname "$0")"

REPO=${1:?데이터셋 이름 (날짜·시각 포함)}
VER=${2:?test | v1 | v2 ...}
STEPS=${3:-10000}
[[ "$VER" == test ]] && STEPS=200

lerobot-train \
  --dataset.repo_id="$REPO" \
  --policy.type=act --policy.device=cuda --policy.push_to_hub=false \
  --output_dir="outputs/train/act_box_${VER}" --job_name="act_box_${VER}" \
  --batch_size=8 --steps="$STEPS" --save_freq=2000 --log_freq=100 \
  --wandb.enable="${WANDB:-false}"
