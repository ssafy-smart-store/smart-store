# Smart Store — 이기종 로봇 협업 스토어 (SSAFY 팀 프로젝트)

웹 주문 → SO-101이 박스를 집어 TurtleBot3에 적재 → TurtleBot3 운반 →
Dobot 하역 → 컨베이어 ArUco 검수·분류 → TurtleBot3 복귀

## 실행 환경 선택

| 확인할 기능 | 시작 문서 |
|---|---|
| 장비 없이 고객 주문과 관리자 화면 확인 | [기본 웹·백엔드 실행](docs/web-mvp/README.md) |
| 가상 장비 4대, RoboDK 출고, 온도옷장 연동 | [통합 시뮬레이션](robot_closet/README.md) · [시연 순서](robot_closet/DEMO.md) |
| Raspberry Pi 카메라, ArUco 검수, 관리자 콘솔 | [컨베이어 서비스](robot_closet/conveyor_edge/README.md) · [Pi 준비](robot_closet/conveyor_pi/README.md) |
| TurtleBot3 라이다 필터와 저장 위치 이동 | [Nav2 구성 및 시험](docs/turtlebot/NAV2.md) |

기본 웹과 RoboDK 연동판은 각각 자체 서버와 화면을 사용한다. 로봇 출고 시뮬레이션은 `robot_closet`에서 시작한다. `robot_persistent`와 `robot_weather`는 각각 작업 복구와 날씨 추천을 구현한 이전 버전이다.

RoboDK 전체 공정과 실물 장비는 별도로 시험했다. 한 주문으로 두 환경을 동시에 구동하는 기능은 검증하지 않았다.

## 구성

| 폴더 | 내용 | 담당 |
|---|---|---|
| `web/` | 고객·관리자 화면 (Vue + Vite) | |
| `backend/` | 주문·공정 FSM (Node + Express + SQLite). **`backend/docs/API_SPEC.md`가 Back↔로봇 계약 정본** | |
| `ros2_ws/src/store_interfaces` | 액션 정의 (`PickItem`, `UnloadItem`) — 공통 | |
| `ros2_ws/src/store_robots` | SO-101·Dobot 액션 서버, Back HTTP Gateway, SO-101 worker(LeRobot) | 부건 |
| [`ros2_ws/src/store_turtlebot`](ros2_ws/src/store_turtlebot/README.md) | TurtleBot3 라이다 필터와 Nav2 이동 | |
| [`robot_closet/conveyor_edge`](robot_closet/conveyor_edge/README.md) | Raspberry Pi 독립 제어와 관리자 웹 | |
| [`robot_closet`](robot_closet/README.md) | RoboDK 주문 처리, 공정 복구, 온도옷장 연동 | |
| `act/` | ACT 녹화·학습·rollout 스크립트 (데이터·모델은 올리지 않음) | 부건 |
| `robodk/` | RoboDK 스테이션과 시나리오 스크립트 | 부건 |
| [`docs/web-mvp/`](docs/web-mvp/README.md) | 웹·백엔드 실행 순서, 카메라 연결, 검증 기록 | |

컨베이어의 Pi 제어 서비스는 ROS 2 게이트웨이와 별도로 실행한다.

## 웹·Back 실행 (MOCK, ROS 없이)

### Node.js 24 확인 (Ubuntu / macOS)

이 프로젝트는 Node.js 24를 사용한다. 백엔드와 프런트엔드를 서로 다른 터미널에서 실행하면, **두 터미널에서 각각** `node -v`를 실행하고 `v24.`로 시작하는지 확인한다. 한 터미널에서 바꾼 버전은 이미 열려 있는 다른 터미널에 적용되지 않는다.

`nvm`을 사용한다면 각 터미널을 저장소 루트에서 열고 실행한다. `nvm install`은 이 프로젝트의 Node.js 버전을 처음 설치할 때만 필요하다.

```bash
# 최초 설치 시에만 nvm install
nvm use
node -v
```

이 Ubuntu 실습 PC에서는 테스트에 사용한 Node.js 24가 `/tmp`에 남아 있는 동안 아래 명령으로도 현재 터미널의 버전을 바꿀 수 있다. 새 터미널에서는 다시 실행한다.

```bash
export PATH=/tmp/smart-store-node24/bin:$PATH
node -v  # v24.14.0
```

`node -v`가 `v12.22.9`처럼 오래된 버전을 표시하면, 백엔드의 `bad option: --env-file-if-exists=.env`, 설치 중 `EBADENGINE`, Vite 실행 중 `SyntaxError: Unexpected token '.'`가 발생할 수 있다. 위 방법으로 버전을 바꾼 뒤, 이전 버전으로 의존성을 설치했다면 해당 폴더에서 `npm ci`부터 다시 실행한다.

### 백엔드와 프런트엔드 실행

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

### Windows PowerShell에서 실행

[Windows 시연 가이드](docs/web-mvp/guides/WINDOWS_DEMO.md)에서 PowerShell과 Git Bash 실행 명령, 주문 확인 방법을 볼 수 있다.

## 실행 (ROS Gateway 연동)

백엔드와 프런트엔드용 터미널에서 각각 Node.js 24가 선택되어 있는지 확인한다. [Node.js 버전 확인 방법](#nodejs-24-확인-ubuntu--macos)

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

관제 PC에서는 스크립트 하나로 띄운다. 터미널 창 하나에 서비스별 탭(백엔드·웹·Dobot 스택·SO-101 worker·우리 노드·카메라·homing)이 열린다.

```bash
scripts/control_pc.sh up        # HOMING=0: homing 생략 · ROBOTS=mock: 팔 없이 가상 동작
scripts/control_pc.sh status    # 무엇이 떠 있는지
scripts/control_pc.sh down      # 전부 종료
```

수동으로 띄울 때:

```bash
# A. SO-101 worker (conda)
conda activate lerobot && cd ros2_ws/src/store_robots && python -m store_robots.so101_worker
# B. Dobot 스택 (교육장 magician_ros2_control_system_ws)
export MAGICIAN_TOOL=suction_cup && source ~/magician_ros2_control_system_ws/install/setup.bash
ros2 launch dobot_bringup dobot_magician_control_system.launch.py
ros2 service call /dobot_homing_service dobot_msgs/srv/ExecuteHomingProcedure   # 전원 켤 때마다
# C. 우리 노드 (B와 같은 setup.bash 도 source)
ros2 launch store_robots store_robots.launch.py token:=dev-token so101_driver:=worker dobot_driver:=ros dobot_vision:=true
# dobot_vision:=true 이면 Dobot용 RealSense(시리얼 242322073707)도 같이 뜬다 → 토픽 /dobot/camera/...
```

## 협업 규칙

처음이면 [CONTRIBUTING.md](CONTRIBUTING.md)부터 읽는다 (clone → 브랜치 → PR 순서, 막혔을 때 해결법).

- `main`은 항상 실행되는 상태 유지. 작업은 `feat/<이름>` 브랜치에서 하고 하루 한 번 이상 PR로 합친다.
- **`backend/docs/API_SPEC.md`와 `ros2_ws/src/store_interfaces`를 바꾸는 PR은 영향받는 담당자가 확인 후 합친다.**
- 비밀값은 `.env`(커밋 금지), 예시는 `.env.example`에만.
- ACT 데이터셋·체크포인트는 Hugging Face Hub 비공개 저장소로 공유한다 (GitHub에는 용량 때문에 올리지 않음).

## 테스트

```bash
# 로봇 코드: ROS 없이 동작 (lerobot 환경 또는 시스템 python3)
conda activate lerobot
(cd ros2_ws/src/store_robots && python -m pytest -p no:anyio test -q)

# Back
(cd backend && npm test)
```
