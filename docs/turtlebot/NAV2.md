# TurtleBot3 기둥 필터와 Nav2 자율주행 테스트

[작업 기록](../WORK_LOG.md) · [필터 설정 및 원리](../../ros2_ws/src/store_turtlebot/README.md)

ROS 2 Humble과 실제 로봇 기준이다. 현재 PC 설정은 도메인 34, Waffle Pi이며 LD08 드라이버에 맞춰 LDS-02를 사용한다. 실제 모델과 센서가 다르면 환경 변수를 변경한다. 주행 전에 `~/Toolbox_map.yaml`과 같은 폴더의 `Toolbox_map.pgm`이 현재 공간의 지도인지 확인한다.

## 1. 로봇 터미널에서 센서와 구동부 실행

전체 bringup이 이미 실행 중이면 건너뛴다. 별도로 실행한 라이다 드라이버가 있으면 해당 터미널에서 Ctrl+C로 종료해 중복 실행을 피한다.

```bash
source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID=34
export TURTLEBOT3_MODEL=waffle_pi
export LDS_MODEL=LDS-02
ros2 launch turtlebot3_bringup robot.launch.py
```

## 지도 생성 후 홈과 목적지 확인

로봇 bringup을 유지하고 기존 Nav2와 필터를 종료한다. 위치만 확인할 때는 아래 두 터미널을 사용한다. 2단계의 주행용 launch와 동시에 실행하지 않는다.

PC 터미널 1에서 기본 지도 서버와 AMCL을 실행한다.

```bash
source /opt/ros/humble/setup.bash
source ~/turtlebot3_ws/install/setup.bash
export ROS_DOMAIN_ID=34
ros2 launch nav2_bringup localization_launch.py map:="$HOME/Toolbox_map.yaml" \
  params_file:="$(ros2 pkg prefix --share turtlebot3_navigation2)/param/humble/waffle_pi.yaml" use_sim_time:=false
```

PC 터미널 2에서 원본 /scan을 보는 RViz를 연다.

```bash
source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID=34
rviz2 -d "$(ros2 pkg prefix --share nav2_bringup)/rviz/nav2_default_view.rviz"
```

1. 지도가 보이고 AMCL이 초기 위치를 요청하면 **2D Pose Estimate**로 실제 로봇 중심을 찍고 전방으로 드래그한다. 라이다와 벽이 맞는지 확인한다.
2. 지도에서 지정한 점은 **Publish Point**와 별도 터미널의 `ros2 topic echo /clicked_point`로 확인한다. map 좌표계의 x, y이며 방향 정보는 없다.
3. 실제 로봇 위치를 기록하려면 같은 도메인에서 `ros2 topic echo /amcl_pose --qos-durability transient_local`로 추정 위치와 자세를 확인한다. 각 지점에서 새 추정치인지 시각과 라이다 정합을 확인한다. 초기 위치를 목적지에 임의로 찍으면 실제 위치 추정이 틀어진다.
4. 주행 절차로 넘어가기 전에 위치 확인용 RViz와 localization launch를 종료한다.

## 라이다 필터 없이 기본 Nav2와 RViz로 시작

필터를 켰던 PC의 launch를 Ctrl+C로 종료한다. 로봇의 bringup은 계속 실행한다.
PC 터미널 1에서 원본 `/scan`을 사용하는 Nav2를 실행한다.

```bash
source /opt/ros/humble/setup.bash
source ~/turtlebot3_ws/install/setup.bash
export ROS_DOMAIN_ID=34
ros2 launch nav2_bringup bringup_launch.py map:="$HOME/Toolbox_map.yaml" \
  params_file:="$(ros2 pkg prefix --share turtlebot3_navigation2)/param/humble/waffle_pi.yaml" \
  use_sim_time:=false use_composition:=True
```

PC 터미널 2에서 RViz를 연다. 위 launch는 Nav2만 실행한다.

```bash
source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID=34
rviz2 -d "$(ros2 pkg prefix --share nav2_bringup)/rviz/nav2_default_view.rviz"
```

지도가 보이면 RViz의 **2D Pose Estimate**로 실제 로봇의 위치와 전방 방향을 지정한다.
AMCL의 초기 위치 요청이 계속되면 이 단계와 라이다 정합을 확인한다.

## 2. PC에서 필터, Nav2, RViz2 함께 실행

기존 PC의 Nav2와 RViz2를 종료하고 로봇 bringup을 유지한다. 패키지를 처음 설치하거나 수정했다면 아래 작업공간에서 빌드한다.

```bash
cd ~/smart-store/ros2_ws
source /opt/ros/humble/setup.bash
source ~/turtlebot3_ws/install/setup.bash
colcon build --packages-select store_turtlebot
```

```bash
source /opt/ros/humble/setup.bash
source ~/turtlebot3_ws/install/setup.bash
source ~/smart-store/ros2_ws/install/local_setup.bash
export ROS_DOMAIN_ID=34
export TURTLEBOT3_MODEL=waffle_pi
ros2 launch store_turtlebot navigation.launch.py map:="$HOME/Toolbox_map.yaml"
```

위 명령은 Humble의 Waffle Pi 기본 설정 파일을 그대로 사용한다. 장애물 팽창 반경은 글로벌 0.55 m, 로컬 1.00 m이며 로봇 반경은 0.22 m, 비용 감소 계수는 3.0이다.

센서 연결을 별도로 진단할 때는 같은 환경에서
`python3 ~/smart-store/ros2_ws/src/store_turtlebot/scripts/check_navigation.py`를 실행한다.
20초 동안 원본 라이다와 오도메트리, `odom → base_link`, `odom → base_scan`의 갱신을 검사한다.

## 3. RViz2 지도 확인

기본 설정은 Humble의 Nav2 화면을 자동으로 연다. 필터가 원본 `/scan`을 읽고 RViz2, AMCL과 두 코스트맵은 `/scan_filtered`를 구독한다. 화면이 필요 없는 경우에만 launch 명령 끝에 `use_rviz:=false`를 붙인다.

지도가 보이고 AMCL이 초기 위치를 요청하면 **2D Pose Estimate**로 실제 위치와 전방 방향을 지정한다. 지도 없이 격자만 보이면 Map 표시 상태와 `/map` 수신을 확인한다.

## 4. PC 터미널 2에서 연결 확인

```bash
source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID=34
ros2 topic list
ros2 topic info /scan_filtered -v
ros2 topic echo /odom --once
ros2 run tf2_ros tf2_echo odom base_footprint
```

- `/scan`, `/scan_filtered`, `/odom`, `/tf`, `/tf_static`이 보여야 한다.
- 필터 출력의 발행자가 `scan_pillar_filter`이고 구독자에 `amcl`과 `local_costmap`이 포함되는지 확인한다. `global_costmap` 구독은 초기 위치 설정과 활성화 후 다시 확인한다.
- 오도메트리 메시지와 좌표 변환이 수신되는지 확인한다. 마지막 명령은 Ctrl+C로 종료한다. 값이 오지 않으면 목표를 보내기 전에 로봇 bringup과 양쪽 도메인 설정을 확인한다.

### odom 대기가 계속될 때

`Invalid frame ID "odom"`은 해당 코스트맵에서 TF를 받지 못했다는 뜻이다. `/odom` 토픽이 목록에 있는 것만으로는 충분하지 않다. PC에서 다음 명령으로 실제 변환과 컨트롤러 상태를 확인한다.

```bash
timeout 10s ros2 run tf2_ros tf2_echo odom base_link
ros2 lifecycle get /controller_server
```

실측에서 `Server controller_server connected with bond`가 시작 약 36초 뒤에 나온 경우와 약 117초 뒤에 나온 경우가 있었다. 1분 경과만으로 실패로 판단하지 말고 최신 로그에서 대기 대상이 `odom`에서 `map`으로 바뀌었는지 확인한다. 이후 `base_link to map` 대기와 `Please set the initial pose`가 보이면 RViz에서 아래 5단계의 초기 위치를 지정한다. 초기 위치를 지정하기 전에는 전체 Nav2 활성화를 기다릴 필요가 없다.

컨트롤러가 활성화되지 않았거나 TF가 계속 끊기면 목표를 보내지 않는다. 종료 직후의 `context is invalid`보다 Ctrl+C 이전의 첫 오류를 확인한다. 움직이는 로봇의 `odom` 변환을 고정 TF로 대체하지 않는다.

## 5. RViz에서 위치 지정과 단거리 주행

1. **2D Pose Estimate**로 지도에서 로봇의 실제 위치를 누르고 전방으로 드래그한다.
2. `lifecycle_manager_navigation`의 `Managed nodes are active`를 확인하고 필터 구독을 다시 검사한다. 라이다 점이 지도 벽과 맞는지 확인한다. 로컬·글로벌 코스트맵에서 기둥 위치에 장애물이 남지 않고 주변 장애물은 표시되는지 확인한다.
3. 경로를 비우고 즉시 정지할 수 있도록 준비한다. **Nav2 Goal**로 0.5~1 m 앞의 빈 공간을 누르고 도착 방향으로 드래그한다. 목표를 보내면 로봇이 움직일 수 있다.
4. 경로 생성, 출발, 목표 도착과 정지를 확인한다. 이상 동작 시 즉시 정지한다. [작업 기록](../WORK_LOG.md)에 지도, 목표 거리, 도착 여부와 오류를 남긴다.

## 6. 저장 좌표로 이동

`~/home_pos.txt`에서 읽은 홈 위치와 `~/dest_pos.txt`를 기준으로 보정한 목적지 위치, 지정한 도착 방향을
[navigation_poses.yaml](../../ros2_ws/src/store_turtlebot/config/navigation_poses.yaml)에 저장했다.
좌표는 `~/Toolbox_map.yaml`의 `map` 프레임 기준이다.

| 목표 이름 | x (m) | y (m) | yaw (rad) |
| --- | ---: | ---: | ---: |
| `home` | 0.078137 | 1.643548 | -1.728000 |
| `destination` | 0.105000 | -0.114638 | 3.141593 |

이 PC의 Humble 기본 RViz 화면(TopDownOrtho, Angle -1.5708)에서 홈은 오른쪽(`map` −Y)에서 아래로 약 9도,
목적지는 아래쪽(`map` −X)을 향한다. 화면을 회전하면 표시 방향이 달라진다.

목적지의 x를 약 0.238 m 늘려 정적 지도상 점유·미확인 셀까지의 최소 거리를 약 0.137 m에서
0.375 m로 확보했다. 현재 Waffle Pi 코스트맵의 로봇 반경은 0.22 m다. 실기 주행 전에는
RViz 코스트맵에서 현재 장애물과 정차 공간을 확인한다. 최종 정차 위치와 방향에는 Nav2의 목표
허용 오차가 적용된다.

2단계에서 패키지를 빌드하고 같은 지도 YAML로 Nav2를 실행한다. 별도 PC 터미널에서 다음
명령으로 두 목표를 확인한다. `--dry-run`은 목표 좌표만 출력한다.

```bash
cd ~/smart-store/ros2_ws
source /opt/ros/humble/setup.bash
source ~/turtlebot3_ws/install/setup.bash
source install/local_setup.bash
export ROS_DOMAIN_ID=34
ros2 run store_turtlebot navigate_to_saved_pose destination --dry-run
ros2 run store_turtlebot navigate_to_saved_pose home --dry-run
```

실제 로봇 위치를 5단계처럼 RViz에서 초기화하고 Nav2 활성화와 코스트맵을 확인한 뒤,
이동할 지점에 해당하는 명령을 한 번에 하나씩 실행한다. Ctrl+C는 진행 중인 목표의 취소를
요청한다.

```bash
ros2 run store_turtlebot navigate_to_saved_pose destination
```

```bash
ros2 run store_turtlebot navigate_to_saved_pose home
```

좌표를 수정한 뒤 기본값으로 쓰려면 패키지를 다시 빌드한다. 수정한 YAML을 바로 확인하려면
명령에 `--poses-file 경로`를 붙인다.
