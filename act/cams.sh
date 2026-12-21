#!/usr/bin/env bash
# 카메라 두 대(front, wrist)를 나란히 실시간으로 본다. 위치·초점 맞출 때 사용. q 또는 ESC로 종료.
#   bash act/cams.sh
# 녹화·텔레옵과 동시에 켜 두면 안 된다 (같은 카메라를 두 프로그램이 못 연다).
set -euo pipefail
cd "$(dirname "$0")"

python - <<'EOF'
import re, subprocess
import cv2
import numpy as np


def find():   # env.sh를 매번 다시 읽어서, wrist를 다른 포트로 옮겨 꽂아도 따라간다
    out = subprocess.run(['bash', '-c', 'source ./env.sh && printf %s "$CAMS"'],
                         capture_output=True, text=True).stdout
    return dict(re.findall(r'(\w+): \{type: opencv, index_or_path: ([^,]*),', out))


def open_cam(src):
    c = cv2.VideoCapture(src, cv2.CAP_V4L2)
    c.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))   # 압축 전송 (대역폭 부족 방지)
    c.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    c.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    c.set(cv2.CAP_PROP_FPS, 30)
    return c


srcs = find()
caps = {n: open_cam(s) if s else None for n, s in srcs.items()}

while True:
    tiles = []
    for name in list(caps):
        c = caps[name]
        ok, f = c.read() if c is not None else (False, None)
        if not ok:   # 끊겼으면 경로를 다시 찾아서 새로 연다
            if c is not None:
                c.release()
            src = find().get(name)
            caps[name] = open_cam(src) if src else None
            f = np.zeros((480, 640, 3), np.uint8)
            cv2.putText(f, 'NO SIGNAL (USB?)', (150, 250), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 255), 3)
        f = cv2.resize(f, (640, 480))
        cv2.putText(f, name, (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 255, 0), 2)
        tiles.append(f)
    cv2.imshow('cameras (q: quit)', np.hstack(tiles))
    if cv2.waitKey(1) & 0xFF in (ord('q'), 27):
        break
for c in caps.values():
    if c is not None:
        c.release()
cv2.destroyAllWindows()
EOF
