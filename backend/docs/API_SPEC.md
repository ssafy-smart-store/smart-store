# 스마트 스토어 MVP API 명세 v1

## 1. 기본 규약

- REST Base URL: `http://localhost:3000/api`
- JSON Content-Type: `application/json`
- WebSocket: `ws://localhost:3000/ws` (고객 주문별), `ws://localhost:3000/ws/admin` (관리자)
- 오류 응답: `{"error":"오류 메시지"}`
- 200 성공, 201 생성, 400 잘못된 요청, 401 인증 실패, 404 없음, 409 재고/상태 충돌
- 가격 단위: 원(KRW), 정수
- 날짜: UTC ISO 8601
- 고객 ID는 우선 Front에서 생성한 익명 게스트 ID를 사용한다.
- 장바구니는 Vue의 상태/로컬 저장소에서 처리한다. 장바구니 API는 MVP에서 사용하지 않는다.
- 현재 인증/결제/고객별 접근 통제는 하지 않는 로컬 개발용 서버이다. 고객 주문 ID 조회도 인증되지 않으므로 공개 배포하지 않는다.

## 2. 고객 API

| Method | Endpoint | 요청 | 성공 응답 |
|---|---|---|---|
| GET | /api/health | 없음 | 서버 상태, robot_mode |
| GET | /api/products | 없음 | {products: Product[]} |
| GET | /api/products/:id | 상품 ID | Product |
| POST | /api/orders | customer_id, items | {order_id, status, total_price, message} |
| GET | /api/orders/:id | 주문 ID | Order |

### 상품 조회

GET /api/products

```json
{
  "products": [
    {"id":1,"name":"상품 A","description":"임시 상품 A","price":3000,"stock":20},
    {"id":2,"name":"상품 B","description":"임시 상품 B","price":4500,"stock":20},
    {"id":3,"name":"상품 C","description":"임시 상품 C","price":6000,"stock":20}
  ]
}
```

개별 상품 응답은 배열 없이 상품 객체 1개.
가격/재고는 DB 값이며, 임시 상품은 나중에 실제 상품으로 교체한다.

### 주문 생성

POST /api/orders

```json
{
  "customer_id":"guest-001",
  "items":[
    {"product_id":1,"quantity":2},
    {"product_id":3,"quantity":1}
  ]
}
```

응답 201:

```json
{
  "order_id":1,
  "status":"PENDING",
  "total_price":12000,
  "message":"주문이 접수되었습니다."
}
```

- 같은 상품 ID는 수량을 합친다.
- 수량 합계 최대 20개, 상품 수량은 양의 정수.
- 상품 ID, 수량의 유효성과 재고를 검사한다. 재고 부족이면 409.
- 재고 예약, 주문/상세 저장 및 공정 생성은 하나의 트랜잭션.
- 앱은 주문 버튼 중복 클릭을 막아야 한다. 현재 POST 주문의 idempotency key는 미구현.

### 주문 상태 조회

GET /api/orders/1

```json
{
  "id":1,
  "customer_id":"guest-001",
  "status":"PROCESSING",
  "total_price":12000,
  "current_step":"pick",
  "error":null,
  "created_at":"2026-12-20T00:00:00.000Z",
  "updated_at":"2026-12-20T00:00:02.000Z",
  "items":[
    {"id":1,"product_id":1,"product_name":"상품 A","unit_price":3000,"quantity":2},
    {"id":2,"product_id":3,"product_name":"상품 C","unit_price":6000,"quantity":1}
  ],
  "progress":{"completed_units":0,"total_units":3,"completed_tasks":1,"total_tasks":21}
}
```

주문 상태:

| 상태 | 표시 문구 |
|---|---|
| PENDING | 작업 대기 |
| PROCESSING | 처리 중 |
| COMPLETED | 출고 및 대기 복귀 완료 |
| ERROR | 오류 |
| STOP_REQUESTED | 정지 요청 중 (REAL) |
| STOPPED | 작업 정지 |

current_step:

| 값 | 설명 |
|---|---|
| null | 아직 진행 중인 작업 없음 |
| navigate_shelf | TurtleBot3 진열대 이동 |
| pick | SO-101 상품 피킹 및 TurtleBot3 적재 |
| navigate_conveyor | TurtleBot3 컨베이어 이동 |
| unload | Dobot 하역 |
| inspect | 컨베이어 가동 및 ArUco 마커 식별 |
| sort | 분류 바구니 배출 |
| navigate_standby | TurtleBot3 대기 위치 복귀 |
| COMPLETED | 전체 공정 완료 |

고객은 progress.completed_units / progress.total_units 표시 가능.
정상 바구니 분류를 완료한 수량을 completed_units로 집계한다. 주문 완료는 모든 상품 작업과 대기 위치 복귀가 끝난 시점이다.

## 3. 관리자 API

| Method | Endpoint | 응답 / 설명 |
|---|---|---|
| GET | /api/admin/orders | {orders: Order[]} (최신순) |
| GET | /api/admin/orders/:id | Order + items.marker_id + tasks 배열 |
| GET | /api/admin/robots | {robots: Robot[]} |
| POST | /api/admin/orders/:id/retry | 오류/정지 주문 재처리 (MOCK만) |
| POST | /api/admin/orders/:id/stop | 대기/처리 중 주문 정지 요청 |

POST retry/stop 요청 body는 빈 객체 `{}`로 전달 가능. 응답은 수정된 관리자 Order.
대기열은 ERROR, STOPPED, STOP_REQUESTED 주문이 있으면 다음 작업을 진행하지 않는다.

### 관리자 주문 상세의 tasks 배열 (일부 예)

```json
{
  "id":3,
  "order_id":1,
  "order_item_id":1,
  "unit_index":1,
  "seq":3,
  "robot":"turtlebot3",
  "command":"navigate_conveyor",
  "params":{"x":2.0,"y":0.5,"yaw":0},
  "status":"RUNNING",
  "command_id":"실행 시 생성되는 UUID",
  "attempt":1,
  "result":null,
  "error":null,
  "updated_at":"2026-12-20T00:00:03.000Z"
}
```

task.status: PENDING / RUNNING / COMPLETED / FAILED / STOP_REQUESTED / STOPPED
task 결과는 마지막 시도 기준으로 제공하며, attempt는 총 시도 횟수이다.
실패 이력의 영구 감사 로그는 이번 MVP 범위가 아니다.

### 로봇 상태

GET /api/admin/robots

```json
{
  "robots":[
    {"robot":"turtlebot3","status":"RUNNING","order_id":1,"task_id":1,"command":"navigate_shelf","mode":"MOCK","connection_status":"SIMULATED"},
    {"robot":"so101","status":"IDLE","order_id":null,"task_id":null,"command":null,"mode":"MOCK","connection_status":"SIMULATED"},
    {"robot":"dobot","status":"IDLE","order_id":null,"task_id":null,"command":null,"mode":"MOCK","connection_status":"SIMULATED"},
    {"robot":"conveyor","status":"IDLE","order_id":null,"task_id":null,"command":null,"mode":"MOCK","connection_status":"SIMULATED"}
  ]
}
```

status는 Back이 관리하는 작업 상태이다. IDLE은 실행 중으로 기록된 작업이 없다는 의미이며 실제 모터 정지 또는 온라인 상태를 보장하지 않는다.
REAL의 connection_status는 실제 연결 상태 검증을 아직 구현하지 않았으므로 UNVERIFIED이다.

## 4. 실시간 WebSocket

고객: `ws://localhost:3000/ws?order_id=1`
관리자: `ws://localhost:3000/ws/admin`

서버 → Front 이벤트:

```json
{"type":"ORDER_UPDATED","data":{"id":1,"status":"PROCESSING","current_step":"pick"}}
```

실제 data에는 주문 상태 조회와 동일한 전체 주문 객체가 들어간다.
관리자 연결은 tasks 배열과 다음 이벤트도 받는다.

```json
{"type":"ROBOTS_UPDATED","data":[{"robot":"turtlebot3","status":"RUNNING","order_id":1}]}
```

Front는 최초 페이지 로드 시 REST로 상태를 가져오고, WebSocket 이벤트로 갱신한다. 연결이 끊겼다면 재연결 후 REST로 최신 값을 조회한다. 시간 부족 시 1~2초 REST polling으로도 구현 가능하다.

## 5. Back ↔ Python ROS2 Gateway (로봇 팀 연동 계약)

Back은 하나의 공정을 완료한 후 다음 장비에 명령을 보내는 FSM을 담당한다.
Python Gateway는 추후 별도 구현하며 ROS2 Action/Service/Topic을 실제 장비에 연결한다.

### Back → Gateway 명령 접수

POST {GATEWAY_URL}/robot/commands

Header: Authorization: Bearer {GATEWAY_TOKEN}

```json
{
  "task_id":1,
  "command_id":"실행마다 생성되는 UUID",
  "order_id":1,
  "order_item_id":1,
  "unit_index":1,
  "robot":"turtlebot3",
  "command":"navigate_shelf",
  "params":{"x":1.0,"y":0.5,"yaw":0}
}
```

Gateway는 즉시 HTTP 202 (또는 다른 2xx)로 명령 접수 여부 반환:

```json
{"accepted":true}
```

accepted는 실제 작업 성공이 아니라 접수 여부다. 완료/실패는 별도 이벤트 요청으로 보고한다. 동일 command_id는 중복 명령을 재실행하지 않도록 Gateway 측에서 멱등 처리해야 한다.

### 작업 명령 목록

| robot | command | params | ROS2 연동 |
|---|---|---|---|
| turtlebot3 | navigate_shelf | x, y, yaw | Nav2 Action |
| so101 | pick | product_id, marker_id, pickup_position | Action |
| turtlebot3 | navigate_conveyor | x, y, yaw | Nav2 Action |
| dobot | unload | product_id, marker_id, source, destination | Action |
| conveyor | inspect | product_id, marker_id, expected_marker_id | 가동 Service + 검출 Topic |
| conveyor | sort | product_id, marker_id, matched, detected_marker_id, destination | 분류 Service + 완료 확인 |
| turtlebot3 | navigate_standby | x, y, yaw | Nav2 Action |

좌표 단위는 x/y 미터, yaw 라디안으로 정한다. 실제 좌표는 Nav2 지도에서 확정 필요.
inspect 단계에서는 컨베이어가 마커를 검출하고 판정 및 분류 명령을 받을 때까지 분류 위치 전에 정지하는 등 장비 로직을 마련한다. Back에서 마커 ID를 비교하고 sort를 호출할 때까지 임의 배출하지 않는다.
sort.destination: left_output (정상), right_error (오류).
분류 Service가 단순 접수만 반환한다면 Gateway에서 배출 완료 확인 후 이벤트 전송.

### Gateway → Back 작업 결과

POST /api/internal/robot-events (REAL 전용)

Header: Authorization: Bearer {GATEWAY_TOKEN}

```json
{
  "task_id":1,
  "command_id":"수신한 UUID",
  "order_id":1,
  "robot":"turtlebot3",
  "status":"COMPLETED",
  "result":{}
}
```

ArUco 검출 작업 완료 시에는 result에 검출 ID를 기재:

```json
{"detected_marker_id":10}
```

검출 불가이면 null. Back은 DB 기준의 기대 ID와 비교한다. 컨베이어는 Back이 지시한 분류 위치로 상품을 실제 배출한 뒤 작업 완료를 보고하도록 한다.

작업 실패:

```json
{
  "task_id":1,
  "command_id":"수신한 UUID",
  "order_id":1,
  "robot":"turtlebot3",
  "status":"FAILED",
  "error":"작업 실패 사유",
  "result":{}
}
```

완료 이벤트는 현재 task_id, command_id, order_id 및 robot이 일치해야 한다. 같은 작업 완료를 재전송하면 중복 응답 처리하며 다음 작업을 두 번 실행하지 않는다.
Gateway 인증 토큰은 Front에 노출하지 않는다.

### 작업 정지

Back → Gateway POST /robot/commands/stop (현재 작업 명령 JSON을 전달, 202 accepted 응답 필요).
Gateway는 실제 작업이 취소됐음을 확인한 경우에만 동일 식별자로 status=STOPPED 이벤트를 보고한다.
정지 요청 접수는 물리 장비 정지를 보장하지 않는다. 전송 실패, 시간 초과인 경우 Back은 ERROR로 유지하며 자동 재시도하지 않는다.
실물 장비의 안전한 정지, 중간 공정 복구, timeout, heartbeat는 Gateway/장비 팀과 추가 확정 및 검증해야 한다.

## 6. MOCK 오류 시연

MOCK 모드에서만 동작:

POST /api/dev/mock/fault

```json
{"command":"inspect","type":"MISMATCH"}
```

다음 inspect 작업에서 가상의 잘못된 마커를 한 번 검출 → 오류 바구니 배출 → ERROR.
관리자의 retry 요청으로 해당 상품 단위를 처음부터 다시 가상 처리한다.
다른 명령의 실패 시연은 예를 들어 `{"command":"pick","type":"FAIL"}`을 사용한다.

## 7. 확정 사항과 후속 작업

- 임시 상품 A/B/C 및 마커 ID 10/11/12 (실제 태그에 맞게 교체)
- 주문별 순차 처리, 상품 1개당 하나의 작업 흐름, 대기 복귀까지 포함
- 특정 상품 도메인, 이미지/가격/실제 진열 좌표는 미확정
- 상품 재고는 접수 가능 수량을 의미하며 실물 재고 회계/폐기 이력은 미구현
- 가상 모드의 재시도는 지원하나 REAL 재시도는 안전 복구 정책 확정 전 금지
- Python Gateway 및 ROS2 인터페이스 메시지 타입은 실제 장비 팀과 다음 단계에서 구현
- 고객/관리자 인증, 주문 결제, 실제 배포 보안, 실시간 장비 온라인 상태는 미구현
