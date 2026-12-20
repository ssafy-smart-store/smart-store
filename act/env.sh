# 교육장 PC에서 한 번 수정해서 쓰는 공통 설정.  사용: source act/env.sh
# 포트·카메라 번호는 lerobot-find-port / lerobot-find-cameras 로 확인 (USB를 꽂는 순서에 따라 바뀜)

export FOLLOWER=/dev/ttyACM1          # SO-101 팔로워 (/dev/serial/by-id/... 경로 권장)
export LEADER=/dev/ttyACM0            # SO-101 리더
export FOLLOWER_ID=my_follower_arm    # 캘리브레이션 때 쓴 id
export LEADER_ID=my_leader_arm

# 이름(front, wrist)과 번호는 녹화·학습·rollout·so101_worker.yaml 에서 모두 같아야 한다
export CAMS="{ front: {type: opencv, index_or_path: 2, width: 640, height: 480, fps: 30}, wrist: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}}"

export DATA_PREFIX=ssafy_task         # 데이터셋 이름 앞부분 (뒤에 _날짜_시각이 자동으로 붙음)

task_of() {  # left | right -> 녹화·rollout 에 쓰는 문장
  echo "pick the $1 box and place it on the tray"
}
