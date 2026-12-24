# 손·발 감지 모델

Pi는 OpenCV DNN에서 Open Images 기반 YOLOv8n과 손바닥 모델을 사용한다. 두 가중치는 개발 PC에서 준비해 `robot_closet/conveyor_edge/runtime/models`에 둔다. 기존 모델 파일이 있다면 `parts.onnx`와 `palm.onnx`를 같은 위치에 복원한다. 설치 프로그램은 알려진 해시와 일치하는 파일을 사용한다.

Windows PowerShell에서 `robot_closet/conveyor_edge`를 기준으로 YOLO 모델을 내보내고 손바닥 모델을 내려받는다.

```powershell
..\..\.venv\Scripts\python.exe -m venv runtime/export
.\runtime\export\Scripts\python.exe -m pip install torch==2.16.0 torchvision==0.29.2 ultralytics==8.4.254 onnx==1.24.0
.\runtime\export\Scripts\python.exe -B people/export_parts.py
curl.exe -fsSL https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/palm_detection_mediapipe/palm_detection_mediapipe_2023feb.onnx -o runtime/models/palm.onnx
```

YOLO는 손·발·신발·장갑의 존재 점수를 계산한다. 손바닥 모델은 손 판독을 보완한다. 현장의 방호·독립 전원 차단은 카메라 판독과 별도로 운영한다.
