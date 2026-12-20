#!/usr/bin/env bash
# ACT 학습 (12강 방식: 200스텝 테스트 -> 본 학습)
#   테스트:  bash act/train.sh left ssafy_task/pick_left_20261221_101500 test
#   본 학습: bash act/train.sh left ssafy_task/pick_left_20261221_101500 v1        # 10000스텝
#   밤에 둘 다: bash act/train.sh left <왼쪽 이름> v1 && bash act/train.sh right <오른쪽 이름> v1
# 결과: act/outputs/train/act_<side>_<ver>/checkpoints/{002000,...,last}/pretrained_model
# 참고: 실습 때 RTX 4050 노트북에서 5000스텝(배치 8)에 약 45분
set -euo pipefail
cd "$(dirname "$0")"

SIDE=${1:?left 또는 right}
REPO=${2:?데이터셋 이름 (날짜·시각 포함)}
VER=${3:?test | v1 | v2 ...}
STEPS=${4:-10000}
[[ "$VER" == test ]] && STEPS=200

lerobot-train \
  --dataset.repo_id="$REPO" \
  --policy.type=act --policy.device=cuda --policy.push_to_hub=false \
  --output_dir="outputs/train/act_${SIDE}_${VER}" --job_name="act_${SIDE}_${VER}" \
  --batch_size=8 --steps="$STEPS" --save_freq=2000 --log_freq=100 \
  --wandb.enable="${WANDB:-false}"
