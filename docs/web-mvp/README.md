# Smart Store 웹·백엔드 문서

저장소를 처음 내려받았거나 업데이트했다면 **웹을 기본 모드로 실행 → 주문 한 건으로 확인 → 필요한 장비 연결** 순서로 진행하세요.

## 1. 웹부터 실행하기

| 사용 환경 | 읽을 문서 |
| --- | --- |
| Ubuntu / macOS | [Node.js 24 확인과 웹·백엔드 실행](../../README.md#웹back-실행-mock-ros-없이) |
| Windows | [Windows 시연 가이드](guides/WINDOWS_DEMO.md) · PowerShell 또는 Git Bash |

두 터미널에서 각각 Node.js 24가 선택됐는지 확인한 뒤 백엔드와 웹을 실행합니다. 처음에는 `MOCK` 모드를 사용하면 실제 로봇 없이 주문 과정을 확인할 수 있습니다.

## 2. 주문 한 건으로 확인하기

1. [백엔드 상태](http://127.0.0.1:3000/api/health)에서 `"status":"ok"`와 `"robot_mode":"MOCK"`를 확인합니다.
2. [고객 화면](http://127.0.0.1:5173/)에서 상품 한 개를 주문합니다.
3. [관리자 주문 관리](http://127.0.0.1:5173/admin#orders)에서 같은 주문이 **완료** 상태로 바뀌는지 확인합니다.

## 3. 필요한 장비만 연결하기

| 하려는 일 | 읽을 문서 |
| --- | --- |
| 새 PC에서 카메라를 장비 카드에 배정하기 | [팀원용 카메라 설정](guides/REALSENSE_INTEGRATION.md#팀원이-저장소를-내려받은-뒤-카메라-배정하기) |
| 컨베이어·SO-ARM·Dobot의 USB 카메라 연결하기 | [카메라 연동 가이드](guides/REALSENSE_INTEGRATION.md) |
| 터틀봇 라즈베리파이에서 영상 보내기 | [터틀봇 카메라 실행 가이드](guides/TURTLEBOT_CAMERA_GUIDE.md) |
| 실제 로봇 공정 연결하기 | [ROS Gateway 연동](../../README.md#실행-ros-gateway-연동) |

카메라를 연결한 뒤에는 [관리자 로봇 작업 상태](http://127.0.0.1:5173/admin#robots)에서 장비별 영상을 확인할 수 있습니다.

## 개발 문서

- [프런트엔드 실행과 브라우저 테스트](../../web/README.md)
- [백엔드 실행과 API 테스트](../../backend/README.md)
- [백엔드와 로봇 사이의 API 명세](../../backend/docs/API_SPEC.md)

## 이전 MVP 기록

- [초기 MVP 사용 설명서](archive/ORIGINAL_MVP_README.md)와 [초기 검증 결과](archive/TEST_RESULTS.md)
- [웹·백엔드 통합 검증 기록](archive/UPDATE_TEST_RESULTS.md)
- [Windows 시연 준비 및 검증 기록](archive/WINDOWS_VERIFICATION.md)
- [초기 웹 화면 캡처](archive/screenshots/)
