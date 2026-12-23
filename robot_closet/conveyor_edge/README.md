# 스마트스토어 컨베이어

라즈베리파이가 카메라 영상에서 상품의 ArUco 마커를 읽고 컨베이어 상태를 관리한다. 관리자 웹은 판독 결과와 작업 이력을 표시하며, CCTV를 켰을 때만 저해상도 영상을 수신한다. 같은 상품의 인접한 측면에 붙인 동일 ID는 하나의 상품 후보로 묶는다.

## 구성

- Pi 서비스는 OpenCV로 ArUco와 상자 위치를 판독하고 SQLite에 작업 결과를 저장한다. 노트북과는 인증된 HTTPS로 통신한다.
- 관리자 웹은 기존 Vue 관리자 화면에 **컨베이어 검수** 메뉴를 추가한다. 노트북에서 연결이 복구되면 Pi의 결과를 다시 받아 저장한다.
- 기본 가상 모터 모드에서는 실제 카메라로 검수와 모의 분류를 확인한다. 손·발 보조 감지는 YOLO 점수 0.20과 손바닥 모델 점수 0.75를 사용한다.

## 설치 및 실행

1. 프로젝트의 Python·Node 환경과 기존 `robot_closet/web`, `robot_closet/backend` 의존성을 준비한다.
2. [Pi 연결 및 카메라 환경](../conveyor_pi/README.md)을 준비하고 [감지 모델](people/README.md)을 `runtime/models`에 둔다.
3. 같은 PowerShell 세션에서 저장소 루트 기준으로 실행한다. Pi IPv4 주소는 `SMART_STORE_CONVEYOR_PI_HOST`에 설정한다.

```powershell
Set-Location .\robot_closet\conveyor_edge
.\install.cmd
.\start.cmd
```

[관리자 웹](http://127.0.0.1:5261/admin#conveyor)에서 실제 카메라와 가상 모터 상태를 확인한다. 서비스는 노트북이나 관리자 웹이 닫혀도 Pi에서 실행된다. 매장 서버를 별도로 켜면 같은 화면에서 기존 관리자 메뉴를 사용할 수 있다.

가상 모드로 복귀하려면 `mode.cmd virtual`, 서비스 상태를 확인하려면 `mode.cmd status`를 사용한다. 실제 모드는 현장 담당자가 방호 장치와 독립 차단 수단을 확인한 뒤 전환한다. 카메라 감지와 웹 정지는 보조 기능이며 독립 전원 차단 장치는 장비에 연결한다. [컨베이어 방호 참고](https://www.osha.gov/laws-regs/regulations/standardnumber/1917/1917.48)

Pi 접속 설정과 인증 토큰, 모델 파일, 카메라 영상, SQLite 기록은 각 장비의 로컬 `runtime` 또는 Pi 사용자 데이터 디렉터리에 보관한다.
