#!/usr/bin/env bash
# Diffusion Policy 학습 (16강 방식). ACT와 같은 데이터셋을 쓴다.
#   테스트:  bash act/train_diffusion.sh ssafy_task/pick_box_20261221_163442 test   # 50스텝, 오류만 확인
#   본 학습: bash act/train_diffusion.sh ssafy_task/pick_box_20261221_163442 v1     # 기본 20000스텝
# 결과: act/outputs/train/diffusion_box_<ver>/checkpoints/last/pretrained_model
#   → 이 PC로 가져와서 bash act/rollout.sh <그 경로> 로 실행 (rollout은 정책 종류를 자동으로 읽는다)
# 다른 PC에서 돌릴 때: 데이터셋 폴더 ~/.cache/huggingface/lerobot/ssafy_task/<이름> 을 같은 경로로 복사.
# GPU 메모리가 모자라면(CUDA out of memory) BATCH=4 bash act/train_diffusion.sh ...
# 비교는 스텝 수·loss가 아니라 실제 성공률로 한다 (ACT와 loss 단위가 다름).
set -euo pipefail
cd "$(dirname "$0")"

REPO=${1:?데이터셋 이름 (날짜·시각 포함)}
VER=${2:?test | v1 | v2 ...}
STEPS=${3:-20000}
[[ "$VER" == test ]] && STEPS=50

lerobot-train \
  --dataset.repo_id="$REPO" \
  --policy.type=diffusion --policy.device=cuda --policy.push_to_hub=false \
  --policy.resize_shape="[224, 224]" \
  --output_dir="outputs/train/diffusion_box_${VER}" --job_name="diffusion_box_${VER}" \
  --batch_size="${BATCH:-8}" --steps="$STEPS" --save_freq=5000 --log_freq=100 \
  --wandb.enable="${WANDB:-false}"
