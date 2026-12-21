#!/usr/bin/env bash
# 텔레옵 시작 전에 리더와 팔로워 자세가 비슷한지 실시간으로 본다 (읽기만 함, 모터를 움직이지 않음).
# 텔레옵을 시작하면 팔로워가 리더 자세로 한 번에 이동하므로, 차이가 크면 팔로워가 튄다.
#   bash act/pose_diff.sh      → 리더를 손으로 움직여 모든 관절이 OK가 되면 Ctrl+C 후 텔레옵 시작
# 숫자 = 텔레옵과 같은 기준(LeRobot use_degrees): 몸 관절은 범위 중앙에서의 각도(°), 집게는 0~100%.
# 캘리브레이션 파일은 읽기만 한다.
set -euo pipefail
cd "$(dirname "$0")"
source ./env.sh

python - "$LEADER" "$FOLLOWER" "$LEADER_ID" "$FOLLOWER_ID" <<'EOF'
import json, os, sys, time
from lerobot.motors import Motor, MotorNormMode
from lerobot.motors.feetech import FeetechMotorsBus

NAMES = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]
CAL = os.path.expanduser("~/.cache/huggingface/lerobot/calibration/")
OK = 5.0   # 이 차이(° / 집게는 %) 안이면 OK


def open_arm(port, cal_file):
    cal = json.load(open(CAL + cal_file))
    bus = FeetechMotorsBus(port, {n: Motor(i + 1, "sts3215", MotorNormMode.RANGE_M100_100)
                                  for i, n in enumerate(NAMES)})
    bus.connect(handshake=False)
    return bus, cal


def read(bus, cal):
    out = {}
    for i, n in enumerate(NAMES):
        raw, res, _ = bus.packet_handler.read2ByteTxRx(bus.port_handler, i + 1, 56)  # Present_Position
        lo, hi = cal[n]["range_min"], cal[n]["range_max"]
        if res != 0:
            out[n] = None
        elif n == "gripper":                       # RANGE_0_100
            out[n] = (raw - lo) / (hi - lo) * 100
        else:                                       # DEGREES: (val - mid) * 360 / 4095
            out[n] = (raw - (lo + hi) / 2) * 360 / 4095
    return out


leader, lcal = open_arm(sys.argv[1], f"teleoperators/so_leader/{sys.argv[3]}.json")
follower, fcal = open_arm(sys.argv[2], f"robots/so_follower/{sys.argv[4]}.json")
try:
    while True:
        L, F = read(leader, lcal), read(follower, fcal)
        lines = [f"{'관절':14s} {'리더':>7s} {'팔로워':>7s} {'차이':>7s}"]
        all_ok = True
        for n in NAMES:
            l, f = L[n], F[n]
            if l is None or f is None:
                lines.append(f"{n:14s}  읽기 실패 (전원·케이블 확인)")
                all_ok = False
                continue
            d = l - f
            ok = abs(d) <= OK
            all_ok &= ok
            lines.append(f"{n:14s} {l:7.1f} {f:7.1f} {d:+7.1f}  {'OK' if ok else '<-- 맞추기'}")
        lines.append("")
        lines.append("모두 OK → Ctrl+C 누르고 텔레옵 시작" if all_ok else f"차이가 ±{OK:.0f} 안에 들어오도록 리더를 천천히 움직이세요 (Ctrl+C 종료)")
        print("\033[2J\033[H" + "\n".join(lines), flush=True)
        time.sleep(0.2)
except KeyboardInterrupt:
    pass
finally:
    leader.port_handler.closePort()
    follower.port_handler.closePort()
EOF
