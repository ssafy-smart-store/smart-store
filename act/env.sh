# 교육장 PC에서 한 번 수정해서 쓰는 공통 설정.  사용: source act/env.sh
# 포트·카메라 번호는 lerobot-find-port / lerobot-find-cameras 로 확인 (USB를 꽂는 순서에 따라 바뀜)

export FOLLOWER=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B14032287-if00   # SO-101 팔로워 (12V, 보드 시리얼로 고정)
export LEADER=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B14030818-if00     # SO-101 리더
export FOLLOWER_ID=my_follower_arm    # 캘리브레이션 때 쓴 id
export LEADER_ID=my_leader_arm

# Dobot Magician (magician 스택의 dobot_handle.py가 DOBOT_PORT를 읽음, 없으면 /dev/ttyACM0)
export DOBOT_PORT=/dev/serial/by-id/usb-1a86_USB_Single_Serial_565A010663-if00

# 카메라 두 대가 같은 모델·같은 시리얼이라 이름으로 구분이 안 된다.
# front는 지금 꽂힌 포트(허브, usb-0:3.4.2.4.3)에 계속 꽂아 두고 그 위치로 고정, wrist는 "front가 아닌 나머지 카메라"로 자동으로 찾는다.
# (wrist를 다른 포트로 옮겨도 그대로 동작. front 포트를 바꾸면 ls -l /dev/v4l/by-path 보고 아래 한 줄만 고친다)
export FRONT_CAM=/dev/v4l/by-path/pci-0000:00:14.0-usb-0:3.4.2.4.3:1.0-video-index0
# RealSense(Dobot용)도 video-index0을 만들므로 Innomaker 카메라만 고른다
export WRIST_CAM=""
for _p in /dev/v4l/by-path/*-video-index0; do
  [[ "$_p" == "$FRONT_CAM" ]] && continue
  grep -q Innomaker "/sys/class/video4linux/$(basename "$(readlink -f "$_p")")/name" 2>/dev/null && { WRIST_CAM=$_p; break; }
done
unset _p
[[ -e "$FRONT_CAM" ]] || echo "[env.sh] front 카메라가 안 보입니다: $FRONT_CAM" >&2
[[ -n "$WRIST_CAM" ]] || echo "[env.sh] wrist 카메라가 안 보입니다 (ls -l /dev/v4l/by-path)" >&2
# fourcc: MJPG = 압축 전송. 두 카메라가 같은 USB 2.0 허브를 나눠 쓰므로 압축 안 하면(YUYV) 대역폭이 모자라 한쪽이 끊긴다
# 이름(front, wrist)은 녹화·학습·rollout·so101_worker.yaml 에서 모두 같아야 한다
export CAMS="{ front: {type: opencv, index_or_path: $FRONT_CAM, width: 640, height: 480, fps: 30, fourcc: MJPG}, wrist: {type: opencv, index_or_path: $WRIST_CAM, width: 640, height: 480, fps: 30, fourcc: MJPG}}"

export DATA_PREFIX=ssafy_task         # 데이터셋 이름 앞부분 (뒤에 _날짜_시각이 자동으로 붙음)

# 녹화·학습·rollout·so101_worker.yaml(act.task) 에서 모두 같은 문장이어야 한다
export TASK="pick the box and place it on the tray"
