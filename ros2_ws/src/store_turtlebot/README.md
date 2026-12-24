# store_turtlebot — TurtleBot3 (Nav2) 운반  ·  담당: (미정)

[Nav2 자율주행 테스트](../../../docs/turtlebot/NAV2.md) · [작업 기록](../../../docs/WORK_LOG.md)

## 로봇 외곽 라이다 필터

`scan_pillar_filter`는 `/scan`을 받아 로봇 외곽 안에 있는 빔 끝점의 거리와 반사 강도를
`.nan`으로 바꿔 `/scan_filtered`로 발행한다. 배열 길이, 빔 순서, 타임스탬프는 그대로
유지된다. 외곽 밖의 거리 값은 유지되며, 기둥이 가린 방향의 뒤쪽 거리는 복원할 수 없다.

### 로봇 외곽 설정

1. 라이다 중심을 원점으로 삼아 기둥을 포함하는 본체·상판의 실제 외곽을 잰다.
   `base_scan`에서 앞은 `+x`, 왼쪽은 `+y`다.
2. [scan_filter.yaml](config/scan_filter.yaml)의 `footprint`에 볼록 다각형의 꼭짓점을
   외곽을 따라 `[x1, y1, x2, y2, ...]` 순서로 적는다. 각 값은 미터 단위의 소수로 적고
   첫 꼭짓점을 끝에 반복하지 않는다. 실제 외곽 치수를 사용한다.

현재 설정은 라이다가 중앙에 있는 30 × 30cm 정사각형이다. 각 변까지는 15cm,
모서리까지는 약 21.2cm이며 경계 위의 점도 제외한다.
기존 `pillar_masks`의 `[x, y, radius, ...]` 설정도 쓸 수 있다. 외곽 방식만 사용하려면
`pillar_masks: []`로 둔다. 두 목록이 비어 있으면 원본 스캔을 그대로 전달한다.

### Nav2와 함께 실행

ROS 2 Humble에서 로봇의 센서와 TF가 실행 중인 상태로 `ros2_ws`에서 실행한다.
`map`에는 주행할 공간의 지도 YAML 경로를 지정한다.

```bash
source ~/turtlebot3_ws/install/setup.bash
colcon build --packages-select store_turtlebot
source install/local_setup.bash
ros2 launch store_turtlebot navigation.launch.py map:="$HOME/Toolbox_map.yaml"
```

이 명령이 필터와 Nav2를 시작하고 Humble 기본 RViz2 창을 연다.
창 없이 실행하려면 명령 끝에 `use_rviz:=false`를 붙인다. 필터만 원본 `/scan`을 읽고 RViz2와 Nav2의 AMCL,
로컬·글로벌 코스트맵은 `/scan_filtered`를 구독한다. 기본 주행 설정은
`turtlebot3_navigation2/param/humble`에서 `TURTLEBOT3_MODEL`에 맞게 선택하며
환경 변수의 기본값은 `waffle_pi`다. 별도 Nav2 설정은 `params_file:=/경로/설정.yaml`로
지정한다. 리매핑 대상은 `/scan`이다. 필터가 종료되면 함께 실행한 Nav2도 종료된다.

Toolbox 지도에서 측정한 `home`과 `destination`은
[navigation_poses.yaml](config/navigation_poses.yaml)에 있다.
`ros2 run store_turtlebot navigate_to_saved_pose home --dry-run`으로 목표를 확인할 수 있다.
실제 이동은 [저장 좌표 주행 절차](../../../docs/turtlebot/NAV2.md#6-저장-좌표로-이동)를 따른다.

### 필터만 실행하고 확인

`ros2_ws`에서 빌드하고 필터를 실행한다. 설치된 설정 파일 대신 아래처럼 원본 설정
파일을 넘기면, 외곽 좌표를 수정한 뒤 노드만 재시작해서 적용할 수 있다.

```bash
colcon build --packages-select store_turtlebot
source install/setup.bash
ros2 run store_turtlebot scan_pillar_filter --ros-args \
  --params-file src/store_turtlebot/config/scan_filter.yaml
```

로봇을 정지시킨 상태에서 RViz의 **Fixed Frame**을 `base_scan`으로 두고 `/scan`과
`/scan_filtered`를 비교한다. 외곽 안의 기둥 점이 사라지는지, 가까운 주변 물체가
외곽 밖에서 계속 보이는지 확인한다. 원본 토픽 이름이 다르면
실행 인자로 `-r scan:=/실제_토픽`을 추가한다. 센서 프레임 이름이 다르면 설정 파일의
`scan_frame`과 좌표의 기준을 함께 맞춘다. 활성화된 마스크와 프레임 이름이 일치하지
않으면 필터는 경고를 남기고 원본 스캔을 전달한다.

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
