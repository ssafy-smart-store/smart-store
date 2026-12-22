#!/usr/bin/env bash
# ACT 학습 (12강 방식: 200스텝 테스트 -> 본 학습)
#   테스트:  bash act/train.sh ssafy_task/pick_box_20261221_163442 test           # 200스텝, 오류만 확인
#   본 학습: bash act/train.sh ssafy_task/pick_box_20261221_163442 v2 100000     # 스텝 수 (기본 10000)
# 결과: act/outputs/train/act_box_<ver>/checkpoints/<스텝>/pretrained_model  (전체 스텝의 1/5마다 저장 = 5개)
#       act/outputs/train/act_box_<ver>.log  (loss 등 학습 로그)
# 참고: RTX 4050 노트북에서 약 1.8스텝/초 (10만 스텝 ≈ 15시간)
set -euo pipefail
cd "$(dirname "$0")"

REPO=${1:?데이터셋 이름 (날짜·시각 포함)}
VER=${2:?test | v1 | v2 ...}
STEPS=${3:-10000}
[[ "$VER" == test ]] && STEPS=200
SAVE=$(( STEPS / 5 ))

# 학습 중 노트북이 절전 모드로 가면 GPU가 먹통이 되므로 막아 둔다 (덮개를 닫아도 계속 돈다). Kaggle 등에는 없으면 생략.
INHIBIT=()
systemd-inhibit --list >/dev/null 2>&1 && INHIBIT=(systemd-inhibit --what=sleep:idle:handle-lid-switch --why="lerobot 학습")

mkdir -p outputs/train
"${INHIBIT[@]}" lerobot-train \
  --dataset.repo_id="$REPO" \
  --policy.type=act --policy.device=cuda --policy.push_to_hub=false \
  --output_dir="outputs/train/act_box_${VER}" --job_name="act_box_${VER}" \
  --batch_size=8 --steps="$STEPS" --save_freq="$SAVE" --log_freq=100 \
  --wandb.enable="${WANDB:-false}" 2>&1 | tee "outputs/train/act_box_${VER}.log"
