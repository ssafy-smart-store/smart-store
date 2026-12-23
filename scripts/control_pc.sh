#!/usr/bin/env bash
# 관제 PC 한 번에 띄우기/내리기.  터미널 창 하나에 서비스별 탭을 연다.
#
#   scripts/control_pc.sh up            # 실물: 백엔드·웹·Dobot 스택(+homing)·SO-101 worker·우리 노드·카메라
#   ROBOTS=mock scripts/control_pc.sh up  # 로봇 없이: SO-101·Dobot 가상 동작 (팔이 안 움직임)
#   HOMING=0 scripts/control_pc.sh up   # Dobot homing 생략 (전원을 끄지 않고 다시 띄울 때)
#   scripts/control_pc.sh status        # 무엇이 떠 있는지
#   scripts/control_pc.sh down          # 전부 Ctrl+C, 안 꺼진 것은 강제 종료
#
# 미리 필요한 것 (이 PC에서 한 번): backend/.env 의 ROBOT_MODE=REAL·GATEWAY_TOKEN,
# backend/camera/.env.json, act/env.sh 의 포트·카메라, ros2_ws colcon build.
# 터틀봇·컨베이어는 담당 팀원 노드가 생길 때까지 Gateway가 완료로 대신 보고한다.
set -o pipefail  # -u 는 ROS setup.bash 와 충돌

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SELF="$REPO/scripts/control_pc.sh"
MAGICIAN_WS="${MAGICIAN_WS:-$HOME/magician_ros2_control_system_ws}"
ROBOTS="${ROBOTS:-real}"
HOMING="${HOMING:-1}"

env_value() {  # backend/.env 에서 값 읽기
  sed -n "s/^$1=//p" "$REPO/backend/.env" 2>/dev/null | tail -1
}

ros_env() {
  conda deactivate 2>/dev/null || true
  source /opt/ros/humble/setup.bash
  export MAGICIAN_TOOL=suction_cup
  [[ -f "$MAGICIAN_WS/install/setup.bash" ]] && source "$MAGICIAN_WS/install/setup.bash"
  source "$REPO/ros2_ws/install/setup.bash"
  # DOBOT_PORT 등 (카메라 경고가 나오면 act/env.sh 의 FRONT_CAM 확인)
  source "$REPO/act/env.sh"
}

wait_for_service() {
  echo "[$1] 기다리는 중: ros2 service $2"
  until ros2 service list 2>/dev/null | grep -qx "$2"; do sleep 1; done
}

run() {  # 탭 하나에서 실행되는 서비스
  case "$1" in
    back)
      cd "$REPO/backend" && exec npm start ;;
    web)
      cd "$REPO/web" && exec npm run dev ;;
    dobot)
      ros_env && exec ros2 launch dobot_bringup dobot_magician_control_system.launch.py ;;
    homing)
      ros_env && wait_for_service homing /dobot_homing_service
      echo "[homing] Dobot 팔이 움직입니다. LED가 초록색이 되면 끝."
      ros2 service call /dobot_homing_service dobot_msgs/srv/ExecuteHomingProcedure ;;
    worker)
      source "$HOME/miniforge3/etc/profile.d/conda.sh" && conda activate lerobot
      cd "$REPO/ros2_ws/src/store_robots" && exec python -m store_robots.so101_worker ;;
    robots)
      ros_env
      local token; token="$(env_value GATEWAY_TOKEN)"
      if [[ "$ROBOTS" == mock ]]; then
        exec ros2 launch store_robots store_robots.launch.py token:="$token"
      fi
      wait_for_service robots /dobot_homing_service
      until curl -sf -m 2 http://127.0.0.1:8100/health >/dev/null; do
        echo "[robots] SO-101 worker 기다리는 중"; sleep 2
      done
      exec ros2 launch store_robots store_robots.launch.py token:="$token" \
        so101_driver:=worker dobot_driver:=ros dobot_vision:=true ;;
    camera)
      ros_env && cd "$REPO" && exec /usr/bin/python3 backend/camera/realsense_stream.py ;;
    *)
      echo "모르는 서비스: $1" >&2; return 1 ;;
  esac
}

check_config() {
  local ok=0
  [[ "$(env_value ROBOT_MODE)" == REAL ]] || { echo "backend/.env: ROBOT_MODE=REAL 이 아닙니다 (지금은 Gateway로 명령이 안 감)"; ok=1; }
  [[ -n "$(env_value GATEWAY_TOKEN)" ]] || { echo "backend/.env: GATEWAY_TOKEN 이 비어 있습니다"; ok=1; }
  [[ -f "$REPO/backend/camera/.env.json" ]] || echo "backend/camera/.env.json 없음: 카메라 카드가 비어 있게 됩니다"
  [[ -f "$REPO/ros2_ws/install/setup.bash" ]] || { echo "ros2_ws 를 먼저 colcon build 하세요"; ok=1; }
  if ss -ltn | grep -qE ':(3000|5173|8000|8001|8100) '; then
    echo "이미 떠 있는 서비스가 있습니다. scripts/control_pc.sh status 로 확인하고 down 후 다시 실행하세요."; ok=1
  fi
  return $ok
}

up() {
  check_config || exit 1
  local tabs=(back web camera robots)
  if [[ "$ROBOTS" != mock ]]; then
    tabs=(back web dobot worker robots camera)
    [[ "$HOMING" == 1 ]] && tabs+=(homing)
  fi
  local args=() first=1 t
  for t in "${tabs[@]}"; do
    if (( first )); then args+=(--window); first=0; else args+=(--tab); fi
    # 프로그램이 끝나도 탭을 남겨 두어 마지막 로그를 볼 수 있게 한다
    args+=(--title="$t" -e "bash -ic 'ROBOTS=$ROBOTS $SELF run $t; echo; echo \"[$t] 종료됨\"; exec bash'")
  done
  gnome-terminal "${args[@]}" 2>/dev/null
  echo "탭: ${tabs[*]}  (ROBOTS=$ROBOTS)"
  echo "관리자 화면: http://127.0.0.1:5173/admin#robots   상태 확인: $SELF status"
}

# 프로세스 이름 패턴 (앞 글자를 []로 감싸 이 스크립트 자신과는 안 겹치게)
PATTERNS=(
  "[s]tore_robots.launch.py" "[l]ib/store_robots/" "[r]ealsense2_camera_node"
  "[s]tore_robots.so101_worker" "[r]ealsense_stream.py"
  "[d]obot_magician_control_system.launch.py" "[m]agician_ros2_control_system_ws/install"
  "[n]ode --env-file-if-exists=.env src/server.js" "[s]mart-store/web/node_modules/.bin/vite"
)

down() {
  local p
  for p in "${PATTERNS[@]}"; do pkill -INT -f "$p"; done
  for _ in $(seq 10); do
    sleep 1
    pgrep -f "$(IFS='|'; echo "${PATTERNS[*]}")" >/dev/null || break
  done
  # ros2 launch 아래 dobot_node가 Ctrl+C에 안 꺼지는 경우가 있었다
  if pgrep -af "$(IFS='|'; echo "${PATTERNS[*]}")"; then
    echo "위 프로세스를 강제 종료합니다"
    for p in "${PATTERNS[@]}"; do pkill -9 -f "$p"; done
  fi
  echo "모두 종료됨 (탭은 직접 닫으세요)"
}

status() {
  local name url
  for name_url in "백엔드|http://127.0.0.1:3000/api/health" "웹|http://127.0.0.1:5173/" \
                  "Gateway|http://127.0.0.1:8000/health" "SO-101 worker|http://127.0.0.1:8100/health"; do
    name="${name_url%%|*}"; url="${name_url#*|}"
    if body="$(curl -sf -m 2 "$url")"; then [[ "$body" == "{"* ]] || body=""; echo "✅ $name  ${body:0:90}"; else echo "❌ $name"; fi
  done
  for cam in so101 dobot turtlebot3; do
    body="$(curl -sf -m 2 "http://127.0.0.1:3000/api/admin/camera/$cam/status")" || body=""
    if [[ "$body" == *'"connected":true'* ]]; then echo "✅ 카메라 $cam"
    elif [[ "$body" == *'"busy":true'* ]]; then echo "⏳ 카메라 $cam (작업 중)"
    else echo "❌ 카메라 $cam"; fi
  done
  pgrep -f "[d]obot_magician_control_system.launch.py" >/dev/null && echo "✅ Dobot 스택" || echo "❌ Dobot 스택"
}

case "${1:-}" in
  up) up ;;
  down) down ;;
  status) status ;;
  run) shift; run "$@" ;;
  *) sed -n '2,12p' "$SELF" ;;
esac
