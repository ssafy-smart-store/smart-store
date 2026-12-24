# 학습 결과 (SO-101 박스 집기)

체크포인트와 원본 로그는 용량이 커서 GitHub에 올리지 않는다 (`act/outputs/`, Hugging Face로 공유).
여기에는 결과 확인용 작은 파일만 둔다.

| 파일 | 내용 |
|---|---|
| `act_box_loss.png`, `act_box_loss.csv` | ACT loss (step, epoch, loss) |
| `diffusion_box_loss.png`, `diffusion_box_loss.csv` | Diffusion Policy loss |
| `act_train_config.json`, `diffusion_train_config.json` | 10만 스텝 체크포인트의 학습 설정 |

- 데이터셋: `pick_box_all140` (140 에피소드), Kaggle T4에서 학습, 10만 스텝 (1만 스텝마다 저장)
- 공통: batch 8, ResNet18, 데이터 증강 없음
- ACT: 1프레임 → 100스텝 청크, AdamW lr 1e-5. 최종 loss 0.089
- Diffusion: 2프레임 → 64스텝 예측 / 32스텝 실행, 224×224, Adam lr 1e-4. 최종 loss 0.008
- 두 loss는 단위가 달라 서로 비교할 수 없다. 체크포인트는 실물 집기 결과로 골랐다.
- 실물에서는 Diffusion 10만이 집기에 성공해 사용한다. 추론은 DDIM 10스텝
  (`ros2_ws/src/store_robots/config/so101_worker.yaml`의 `extra_args`).
- 학습 중 12시간 제한으로 끊겨 이어서 학습했기 때문에 config의 `pretrained_path`·`checkpoint_path`가 중간 저장분(Kaggle 경로)을 가리킨다.
