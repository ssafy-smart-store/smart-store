# store_turtlebot — TurtleBot3 (Nav2) 운반  ·  담당: (미정)

> 아직 비어 있는 자리. 패키지를 만들면 이 README를 실제 내용으로 바꾼다.
> `package.xml`이 생기기 전까지 colcon은 이 폴더를 무시하므로 빌드에 영향 없음.

## 맡을 명령 (정본: `backend/docs/API_SPEC.md` "작업 명령 목록")

| command | params | 하는 일 |
|---|---|---|
| `navigate_shelf` | x, y, yaw | 진열대(SO-101) 앞으로 이동 |
| `navigate_conveyor` | x, y, yaw | 컨베이어(Dobot) 앞으로 이동 |
| `navigate_standby` | x, y, yaw | 대기 위치 복귀 |

좌표: x/y 미터, yaw 라디안 (Nav2 `map` 프레임). 실제 좌표는 지도를 만든 뒤
`backend/src/db.js`(conveyorPose, standbyPose)와 상품별 `shelf_pose`에 반영한다.

## 할 일

1. Nav2로 지도 작성 → 세 지점 좌표 확정
2. 이동 수단 결정: Nav2 `NavigateToPose`를 그대로 쓰거나, 필요하면 `store_interfaces`에 액션 추가
   (`store_interfaces` 변경 PR은 다른 담당자 확인 필수)
3. Gateway 연결: `store_robots/store_robots/gateway_node.py`의 `executors`에
   `'turtlebot3': RosActionExecutor(...)`를 추가하고 launch 인자 `sim_robots`에서 `turtlebot3`를 뺀다
   → 그 전까지는 Gateway가 `sim_delay`초 뒤 완료로 대신 보고함
