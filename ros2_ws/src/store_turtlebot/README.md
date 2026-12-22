# store_turtlebot — TurtleBot3 (Nav2) 운반  ·  담당: (미정)

## 상판 기둥 라이다 필터

`scan_pillar_filter`는 `/scan`을 받아 상판 기둥에 해당하는 반사를 제거한 뒤
`/scan_filtered`로 발행한다. 각 빔의 각도는 `θ = angle_min + i × angle_increment`이고,
끝점은 라이다 프레임에서 `(r × cos θ, r × sin θ)`이다. 끝점이 설정한 기둥 원 안에
있으면 해당 거리와 같은 인덱스의 반사 강도를 `.nan`으로 바꾼다. 배열 길이, 빔 순서,
타임스탬프는 그대로 유지된다. 기둥이 빔을 가린 방향에서는 뒤쪽 거리도 알 수 없다.

### 기둥 위치 설정

1. 로봇을 세운 상태에서 RViz의 **Fixed Frame**을 `base_scan`으로 설정하고,
   **LaserScan** 표시의 토픽을 `/scan`, Reliability를 **Best Effort**로 설정한다.
2. 라이다의 광학 중심을 원점으로 삼아 스캔 높이에서 기둥 네 개의 중심 `x, y`와 단면을
   각각 잰다. LaserScan 좌표에서 `+x`는 0°, `+y`는 90°다.
3. [scan_filter.yaml](config/scan_filter.yaml)의 `pillar_masks`에
   `[x1, y1, r1, x2, y2, r2, x3, y3, r3, x4, y4, r4]` 순서로 넣는다.
   단위는 모두 미터이며 `0`도 `0.0`처럼 소수로 적는다. 원형 기둥은 실제 반경,
   사각 기둥은 중심에서 모서리까지의 거리를 기준으로 삼고, 측정 오차만큼만 반경을 늘린다.
   장착물이 바뀌면 다시 측정한다.

설정 예시로 `pillar_masks: [0.15, -0.20, 0.025]`는 `x=0.15m`, `y=-0.20m`에
있는 기둥 하나를 반경 2.5cm로 가린다. 기본 설정은 빈 목록이라 모든 빔을 그대로 전달한다.

### 실행 및 확인

`ros2_ws`에서 빌드하고 필터를 실행한다. 설치된 설정 파일 대신 아래처럼 원본 설정
파일을 넘기면, 기둥 좌표를 수정한 뒤 노드만 재시작해서 적용할 수 있다.

```bash
colcon build --packages-select store_turtlebot
source install/setup.bash
ros2 run store_turtlebot scan_pillar_filter --ros-args \
  --params-file src/store_turtlebot/config/scan_filter.yaml
```

RViz에 `/scan_filtered`를 추가해 원본과 비교한다. 기둥 점만 사라지는지, 주변 물체를
가까이 놓았을 때 기둥 영역 밖의 점은 남는지 확인한다. 원본 토픽 이름이 다르면
실행 인자로 `-r scan:=/실제_토픽`을 추가한다. 센서 프레임 이름이 다르면 설정 파일의
`scan_frame`과 좌표의 기준을 함께 맞춘다. 활성화된 마스크와 프레임 이름이 일치하지
않으면 필터는 경고를 남기고 원본 스캔을 전달한다.

필터 결과를 주행에 쓰려면 Nav2 설정 파일에서 AMCL의 `scan_topic`과 로컬·글로벌
코스트맵의 라이다 관측 소스 `topic`을 각각 `/scan_filtered`로 설정한다.
AMCL의 `likelihood_field` 모델은 `.nan`을 건너뛴다. 아래는 기존 설정에서 바꿀
키이며, 관측 레이어와 소스 이름은 실제 Nav2 설정을 따른다.

```yaml
amcl:
  ros__parameters:
    scan_topic: /scan_filtered
local_costmap:
  local_costmap:
    ros__parameters:
      voxel_layer:
        scan:
          topic: /scan_filtered
global_costmap:
  global_costmap:
    ros__parameters:
      obstacle_layer:
        scan:
          topic: /scan_filtered
```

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
