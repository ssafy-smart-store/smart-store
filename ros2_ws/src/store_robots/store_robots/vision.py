"""ROS와 무관한 비전 계산: 블록 검출, 픽셀+깊이 -> 카메라 3D, 카메라 -> Dobot 좌표 변환.

단위
    카메라 3D 점: mm (카메라 optical frame: X 오른쪽, Y 아래, Z 앞)
    Dobot 좌표: mm (Dobot 베이스 좌표, PTP target_pose와 같음)
"""
import cv2
import numpy as np


def find_block(bgr, hsv_lo, hsv_hi, min_area=150, roi=None):
    """색 마스크로 가장 큰 덩어리를 찾는다.

    roi: [x0, y0, x1, y1] 픽셀. 주어지면 이 영역 밖은 무시 (터틀봇 상판만 보게).
    반환: (u, v, mask, contour) 또는 None
    """
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array(hsv_lo, np.uint8), np.array(hsv_hi, np.uint8))
    if roi is not None:
        x0, y0, x1, y1 = roi
        keep = np.zeros_like(mask)
        keep[y0:y1, x0:x1] = 255
        mask = cv2.bitwise_and(mask, keep)
    k = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    c = max(contours, key=cv2.contourArea)
    if cv2.contourArea(c) < min_area:
        return None
    m = cv2.moments(c)
    u, v = m['m10'] / m['m00'], m['m01'] / m['m00']
    blob = np.zeros_like(mask)
    cv2.drawContours(blob, [c], -1, 255, cv2.FILLED)
    return u, v, blob, c


def block_depth_mm(depth_mm, blob_mask):
    """블록 영역 깊이의 중앙값(mm). 가장자리는 깊이가 튀므로 안쪽만 쓴다. 유효값 없으면 None."""
    inner = cv2.erode(blob_mask, np.ones((7, 7), np.uint8))
    if not inner.any():
        inner = blob_mask
    d = depth_mm[inner > 0]
    d = d[d > 0]
    if d.size < 10:
        return None
    return float(np.median(d))


def deproject(u, v, z_mm, fx, fy, cx, cy):
    """핀홀 역투영 (rs2_deproject_pixel_to_point와 같은 계산, 왜곡 무시)."""
    return np.array([(u - cx) / fx * z_mm, (v - cy) / fy * z_mm, z_mm])


def fit_rigid(cam_pts, robot_pts):
    """robot = R @ cam + t 를 최소제곱으로 푼다 (Kabsch/SVD, 회전+이동만).

    점 3개 이상, 한 직선 위에 있으면 안 된다. 반환 (R 3x3, t 3)
    """
    A = np.asarray(cam_pts, float)
    B = np.asarray(robot_pts, float)
    if A.shape != B.shape or A.shape[0] < 3:
        raise ValueError('대응점이 3개 이상 필요합니다')
    ca, cb = A.mean(0), B.mean(0)
    H = (A - ca).T @ (B - cb)
    U, S, Vt = np.linalg.svd(H)
    if S[1] < 1e-6 * max(S[0], 1e-9):
        raise ValueError('점들이 한 직선 위에 있습니다. 서로 떨어진 위치에 블록을 놓으세요')
    D = np.diag([1.0, 1.0, np.sign(np.linalg.det(Vt.T @ U.T))])
    R = Vt.T @ D @ U.T
    t = cb - R @ ca
    return R, t


def apply_rigid(R, t, p):
    return np.asarray(R) @ np.asarray(p, float) + np.asarray(t)


def residuals_mm(R, t, cam_pts, robot_pts):
    """점별 오차(mm) 배열."""
    pred = (np.asarray(R) @ np.asarray(cam_pts, float).T).T + np.asarray(t)
    return np.linalg.norm(pred - np.asarray(robot_pts, float), axis=1)



# Dobot 스택(dobot_bringup)은 시작할 때 툴 오프셋을 0으로 둔다(set_tool_null).
# 그래서 /dobot_pose_raw 와 PTP 좌표는 석션컵 끝이 아니라 손목(플랜지) 위치다.
# 석션컵 끝은 손목에서 수평 반지름 방향(팔이 향한 방향)으로 tool_offset 만큼 나가 있다.
def flange_to_tip(p, offset_mm):
    x, y, z = (float(v) for v in p[:3])
    r = np.hypot(x, y)
    return np.array([x + offset_mm * x / r, y + offset_mm * y / r, z])


def tip_to_flange(p, offset_mm):
    x, y, z = (float(v) for v in p[:3])
    r = np.hypot(x, y)
    if r <= offset_mm:
        raise ValueError(f'목표가 베이스에 너무 가깝습니다 (반지름 {r:.0f}mm <= 툴 오프셋 {offset_mm}mm)')
    return np.array([x - offset_mm * x / r, y - offset_mm * y / r, z])
