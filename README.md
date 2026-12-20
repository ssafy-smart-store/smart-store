# Smart Store — 이기종 로봇 협업 스토어 (SSAFY 팀 프로젝트)

웹 주문 → SO-101이 ArUco로 주문 박스를 찾아 ACT로 집어 TurtleBot3에 적재 → TurtleBot3 운반 →
Dobot 하역 → 컨베이어 ArUco 검수·분류 → TurtleBot3 복귀

## 구성

| 폴더 | 내용 | 담당 |
|---|---|---|
| `web/` | 고객·관리자 화면 (Vue + Vite) | |
| `backend/` | 주문·공정 FSM (Node + Express + SQLite). **`backend/docs/API_SPEC.md`가 Back↔로봇 계약 정본** | |
| `ros2_ws/src/store_interfaces` | 액션 정의 (`PickItem`, `UnloadItem`) — 공통 | |
| `ros2_ws/src/store_robots` | SO-101·Dobot 액션 서버, Back HTTP Gateway, SO-101 worker(LeRobot) | 부건 |
| `ros2_ws/src/store_turtlebot` | TurtleBot3 Nav2 이동 (자리만 있음) | 미정 |
| `ros2_ws/src/store_conveyor` | 컨베이어 ArUco 검수·분류 (자리만 있음) | 미정 |
| `act/` | ACT 녹화·학습·rollout 스크립트 (데이터·모델은 올리지 않음) | 부건 |
| `robodk/` | RoboDK 스테이션과 시나리오 스크립트 | 부건 |
| `docs/web-mvp/` | 웹·Back MVP 원본 README, 검증 결과, 화면 캡처 | |

TurtleBot3·컨베이어는 위 폴더에 패키지를 만들면 된다 (할 일은 각 폴더 README). 그 전까지는 Gateway가 일정 시간 뒤 완료로 대신 보고한다.

## 웹·Back 실행 (MOCK, ROS 없이)

Node.js 24를 사용한다. 저장소 루트에서 `nvm use` 후 두 터미널에서 실행한다.
기존 `.env`가 있으면 보존하고, MOCK 실행 시 `backend/.env`의 `ROBOT_MODE=MOCK`을 확인한다.

```bash
# 터미널 1
cd backend
npm ci
# 최초 실행 시에만: cp .env.example .env
npm start

# 터미널 2
cd web
npm ci
# 최초 실행 시에만: cp .env.example .env
npm run dev
```

고객: http://127.0.0.1:5173/ · 관리자: http://127.0.0.1:5173/admin
두 화면은 하나의 Vite 서버를 사용한다. 자세한 메뉴와 테스트 방법은 `web/README.md`를 참고한다.
기본 실행에서는 개발용 장애 주입을 차단하며 기존 SQLite DB와 상품 초기 데이터는 유지한다.

## 실행 (ROS Gateway 연동)

```bash
# 터미널 1: Back (ROBOT_MODE=REAL 이어야 Gateway로 명령을 보냄)
cd backend && npm ci && cp .env.example .env    # .env 에서 ROBOT_MODE=REAL, GATEWAY_TOKEN=dev-token
npm start
# 터미널 2: Front
cd web && npm ci && cp .env.example .env && npm run dev
# 터미널 3: ROS (conda 끄고)
conda deactivate; source /opt/ros/humble/setup.bash
cd ros2_ws && colcon build && source install/setup.bash
ros2 launch store_robots store_robots.launch.py token:=dev-token
```
ROS 없이 Gateway만 확인: `cd ros2_ws/src/store_robots && GATEWAY_TOKEN=dev-token python3 -m store_robots.gateway_core --local-drivers`

## 실행 (교육장 실물)

```bash
# A. SO-101 worker (conda)
conda activate lerobot && cd ros2_ws/src/store_robots && python -m store_robots.so101_worker
# B. Dobot 스택 (교육장 magician_ros2_control_system_ws)
export MAGICIAN_TOOL=suction_cup && source ~/magician_ros2_control_system_ws/install/setup.bash
ros2 launch dobot_bringup dobot_magician_control_system.launch.py
ros2 service call /dobot_homing_service dobot_msgs/srv/ExecuteHomingProcedure   # 전원 켤 때마다
# C. 우리 노드 (B와 같은 setup.bash 도 source)
ros2 launch store_robots store_robots.launch.py token:=dev-token so101_driver:=worker dobot_driver:=ros
```

## 협업 규칙

처음이면 [CONTRIBUTING.md](CONTRIBUTING.md)부터 읽는다 (clone → 브랜치 → PR 순서, 막혔을 때 해결법).

- `main`은 항상 실행되는 상태 유지. 작업은 `feat/<이름>` 브랜치에서 하고 하루 한 번 이상 PR로 합친다.
- **`backend/docs/API_SPEC.md`와 `ros2_ws/src/store_interfaces`를 바꾸는 PR은 영향받는 담당자가 확인 후 합친다.**
- 비밀값은 `.env`(커밋 금지), 예시는 `.env.example`에만.
- ACT 데이터셋·체크포인트는 Hugging Face Hub 비공개 저장소로 공유한다 (GitHub에는 용량 때문에 올리지 않음).

## 테스트

```bash
# 로봇 코드: ROS 없이 동작. lerobot 환경에서 실행 (시스템 python3은 OpenCV가 낮아 cv2.aruco 없음 -> 7개 실패)
conda activate lerobot
(cd ros2_ws/src/store_robots && python -m pytest -p no:anyio test -q)

# Back
(cd backend && npm test)
```
