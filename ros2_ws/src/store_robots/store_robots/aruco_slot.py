"""기둥(front) 카메라 영상에서 주문 마커가 왼쪽/오른쪽 중 어디 있는지 찾는다. ROS 불필요.

설정 (so101_worker.yaml 의 aruco 항목)
    dictionary: DICT_4X4_50
    frames: 10            # 이 프레임 수만큼 찍어서
    min_hits: 3           # 이 횟수 이상 보인 마커만 인정
    slots:                # 화면 가로 위치(0~1)로 칸을 나눈다. 카메라를 옮기면 다시 맞출 것
      left: [0.00, 0.50]
      right: [0.50, 1.00]

python3 -m store_robots.aruco_slot --camera 2   # 화면에 보이는 마커 ID와 칸을 출력 (칸 범위 맞출 때)
"""
import argparse

import cv2

DEFAULT_SLOTS = {'left': [0.0, 0.5], 'right': [0.5, 1.0]}


def _detector(dictionary):
    d = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, dictionary))
    if hasattr(cv2.aruco, 'ArucoDetector'):                 # OpenCV >= 4.7
        det = cv2.aruco.ArucoDetector(d, cv2.aruco.DetectorParameters())
        return lambda img: det.detectMarkers(img)
    params = cv2.aruco.DetectorParameters_create()
    return lambda img: cv2.aruco.detectMarkers(img, d, parameters=params)


def detect(frames, dictionary='DICT_4X4_50', min_hits=3):
    """여러 프레임에서 마커별 (평균 x 위치 0~1, 검출 횟수)를 돌려준다."""
    find = _detector(dictionary)
    seen = {}
    for img in frames:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        corners, ids, _ = find(gray)
        if ids is None:
            continue
        w = gray.shape[1]
        for c, i in zip(corners, ids.flatten()):
            cx = float(c[0][:, 0].mean()) / w
            xs = seen.setdefault(int(i), [])
            xs.append(cx)
    return {i: (sum(xs) / len(xs), len(xs)) for i, xs in seen.items() if len(xs) >= min_hits}


def slot_of(x, slots):
    for name, (lo, hi) in slots.items():
        if lo <= x < hi or (hi >= 1.0 and x >= lo):
            return name
    return None


def find_slot(frames, marker_id, cfg):
    """주문 marker_id가 있는 칸 이름. 못 찾으면 (None, 검출된 마커 목록)."""
    found = detect(frames, cfg.get('dictionary', 'DICT_4X4_50'), int(cfg.get('min_hits', 3)))
    if marker_id not in found:
        return None, found
    return slot_of(found[marker_id][0], cfg.get('slots', DEFAULT_SLOTS)), found


def grab_frames(camera, n=10, width=640, height=480):
    """카메라를 열어 n장 찍고 바로 닫는다 (뒤에 lerobot-rollout이 같은 카메라를 써야 하므로)."""
    cap = cv2.VideoCapture(camera)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    frames = []
    try:
        for _ in range(n + 5):                 # 처음 몇 장은 노출이 안정되지 않아 버린다
            ok, img = cap.read()
            if ok:
                frames.append(img)
    finally:
        cap.release()
    if len(frames) < 3:
        raise RuntimeError(f'카메라 {camera}에서 영상을 읽지 못했습니다')
    return frames[-n:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--camera', default='0', help='/dev/videoN 번호 또는 경로')
    ap.add_argument('--dictionary', default='DICT_4X4_50')
    a = ap.parse_args()
    cam = int(a.camera) if a.camera.isdigit() else a.camera
    found = detect(grab_frames(cam), a.dictionary, 3)
    if not found:
        print('마커가 안 보입니다')
    for i, (x, hits) in sorted(found.items()):
        print(f'marker {i}: x={x:.2f} hits={hits} -> slot {slot_of(x, DEFAULT_SLOTS)}')


if __name__ == '__main__':
    main()
