# store_conveyor — 컨베이어 ArUco 검수·분류  ·  담당: (미정)

> 아직 비어 있는 자리. 패키지를 만들면 이 README를 실제 내용으로 바꾼다.
> `package.xml`이 생기기 전까지 colcon은 이 폴더를 무시하므로 빌드에 영향 없음.

## 맡을 명령 (정본: `backend/docs/API_SPEC.md` "작업 명령 목록")

| command | params | 하는 일 | 완료 시 result |
|---|---|---|---|
| `inspect` | product_id, marker_id, expected_marker_id | 벨트 가동 → ArUco 검출 → **분류 위치 전에 정지** | `{"detected_marker_id": 10}` (못 찾으면 `null`) |
| `sort` | product_id, marker_id, matched, detected_marker_id, destination | `left_output`(정상) / `right_error`(오류)로 배출 | `{}` — 실제 배출 끝난 뒤 보고 |

일치 판정은 Back이 한다. 컨베이어는 `sort`를 받기 전에 임의로 배출하지 않는다.

## 할 일

1. 하드웨어 제어 방식 결정 (Service/Topic/Action) → 필요하면 `store_interfaces`에 정의 추가
   (`store_interfaces` 변경 PR은 다른 담당자 확인 필수)
2. Gateway 연결: `store_robots/store_robots/gateway_node.py`의 `executors`에 `'conveyor'` 실행기를 추가하고
   launch 인자 `sim_robots`에서 `conveyor`를 뺀다 → 그 전까지는 Gateway가 완료로 대신 보고함
