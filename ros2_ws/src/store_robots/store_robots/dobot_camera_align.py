"""Dobot 카메라를 캘리브레이션할 때 자리로 되돌리는 정렬 창.

캘리브레이션(dobot_calib)은 카메라와 Dobot이 그대로일 때만 맞는다. 카메라가 밀리면
기준 사진(캘리브레이션 때 찍은 화면)과 지금 화면을 겹쳐 보여 주고, 얼마나 어긋났는지 숫자로 알려 준다.

    source /opt/ros/humble/setup.bash
    python3 -m store_robots.dobot_camera_align            # 기준: ~/.ros/store_robots/dobot_camera_reference.png
    python3 -m store_robots.dobot_camera_align --save     # 지금 화면을 새 기준으로 저장 (캘리브레이션 직후에)

창: 왼쪽 = 반반 겹친 화면, 오른쪽 = 지금 화면 위에 기준 사진의 윤곽선(빨강).
어긋남은 Dobot·컨베이어처럼 움직이지 않는 부분(--fixed-roi)으로 잰다. q 로 종료.
"""
import argparse
import os
import threading

import cv2
import numpy as np
import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image

REF = os.path.expanduser('~/.ros/store_robots/dobot_camera_reference.png')


def to_bgr(msg):
    ch = 1 if msg.encoding == 'mono8' else 3
    img = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.step)[:, :msg.width * ch]
    img = img.reshape(msg.height, msg.width, ch)
    return cv2.cvtColor(img, cv2.COLOR_RGB2BGR) if msg.encoding == 'rgb8' else img.copy()


def measure_shift(ref, cur, roi):
    """기준 대비 지금 화면의 이동 (dx, dy 픽셀, 회전 도). 특징점 매칭 + 부분 아핀."""
    x0, y0, x1, y1 = roi
    orb = cv2.ORB_create(1500)
    g1 = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY)
    g2 = cv2.cvtColor(cur, cv2.COLOR_BGR2GRAY)
    mask = np.zeros_like(g1)
    mask[y0:y1, x0:x1] = 255
    k1, d1 = orb.detectAndCompute(g1, mask)
    k2, d2 = orb.detectAndCompute(g2, None)
    if d1 is None or d2 is None:
        return None
    matches = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d1, d2)
    if len(matches) < 12:
        return None
    p1 = np.float32([k1[m.queryIdx].pt for m in matches])
    p2 = np.float32([k2[m.trainIdx].pt for m in matches])
    M, inl = cv2.estimateAffinePartial2D(p1, p2, method=cv2.RANSAC, ransacReprojThreshold=3.0)
    if M is None or inl.sum() < 10:
        return None
    # 고정 영역 가운데 점이 어디로 갔는지로 이동량을 본다
    c = np.array([(x0 + x1) / 2, (y0 + y1) / 2, 1.0])
    moved = M @ c
    rot = np.degrees(np.arctan2(M[1, 0], M[0, 0]))
    return moved[0] - c[0], moved[1] - c[1], rot, int(inl.sum())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--topic', default='/dobot/camera/color/image_raw')
    ap.add_argument('--reference', default=REF)
    ap.add_argument('--save', action='store_true', help='지금 화면을 기준 사진으로 저장하고 종료')
    ap.add_argument('--fixed-roi', type=int, nargs=4, default=[0, 0, 300, 480],
                    help='기준 사진에서 안 움직이는 부분 [x0 y0 x1 y1] (기본: 왼쪽 Dobot·컨베이어)')
    a = ap.parse_args()

    rclpy.init()
    node = rclpy.create_node('dobot_camera_align')
    latest = {}
    node.create_subscription(Image, a.topic, lambda m: latest.__setitem__('img', m), qos_profile_sensor_data)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    spin = threading.Thread(target=executor.spin, daemon=True)
    spin.start()

    def close():
        # 스핀 스레드를 먼저 멈춰야 종료 때 'terminate called' 로 죽지 않는다
        cv2.destroyAllWindows()
        executor.shutdown()
        spin.join(2)
        node.destroy_node()
        rclpy.try_shutdown()

    if a.save:
        while rclpy.ok() and 'img' not in latest:
            cv2.waitKey(100)
        os.makedirs(os.path.dirname(a.reference), exist_ok=True)
        cv2.imwrite(a.reference, to_bgr(latest['img']))
        print('기준 사진 저장:', a.reference)
        close()
        return

    ref = cv2.imread(a.reference)
    if ref is None:
        raise SystemExit(f'기준 사진이 없습니다: {a.reference}')
    edges = cv2.Canny(cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY), 60, 160)
    cv2.namedWindow('dobot camera align', cv2.WINDOW_NORMAL)
    frame_no, shift = 0, None
    while rclpy.ok():
        msg = latest.get('img')
        if msg is None:
            if cv2.waitKey(100) & 0xFF == ord('q'):
                break
            continue
        cur = to_bgr(msg)
        if cur.shape != ref.shape:
            cur = cv2.resize(cur, (ref.shape[1], ref.shape[0]))
        if frame_no % 5 == 0:
            shift = measure_shift(ref, cur, a.fixed_roi)
        frame_no += 1
        blend = cv2.addWeighted(ref, 0.5, cur, 0.5, 0)
        outline = cur.copy()
        outline[edges > 0] = (0, 0, 255)
        if shift is None:
            color = (0, 0, 255)
            ascii_text = 'shift: ? (too different)'
        else:
            dx, dy, rot, n = shift
            ok = abs(dx) < 3 and abs(dy) < 3 and abs(rot) < 0.5
            color = (0, 200, 0) if ok else (0, 0, 255)
            ascii_text = f'dx={dx:+.1f}px dy={dy:+.1f}px rot={rot:+.2f}deg {"OK" if ok else ""}'
        for img in (blend, outline):
            cv2.putText(img, ascii_text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 4)
            cv2.putText(img, ascii_text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
        cv2.putText(blend, 'blend (reference + now)', (10, 465), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        cv2.putText(outline, 'now + reference edges (red)', (10, 465), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    (255, 255, 255), 2)
        cv2.imshow('dobot camera align', np.hstack([blend, outline]))
        key = cv2.waitKey(30) & 0xFF
        if key == ord('q') or cv2.getWindowProperty('dobot camera align', cv2.WND_PROP_VISIBLE) < 1:
            break
    close()


if __name__ == '__main__':
    main()
