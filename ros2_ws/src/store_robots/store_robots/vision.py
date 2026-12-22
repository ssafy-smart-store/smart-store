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


# ---------------------------------------------------------------- 뎁스(높이) 기반 검출
def depth_to_points(depth_mm, fx, fy, cx, cy, u0=0, v0=0):
    """뎁스 이미지 전체를 카메라 3D 점(mm)으로. (H, W, 3), 깊이 0인 픽셀은 z=0."""
    h, w = depth_mm.shape
    u = np.arange(w, dtype=np.float32) + u0
    v = np.arange(h, dtype=np.float32) + v0
    uu, vv = np.meshgrid(u, v)
    z = depth_mm.astype(np.float32)
    return np.dstack([(uu - cx) / fx * z, (vv - cy) / fy * z, z])


def fit_plane_ransac(pts, iters=150, tol=4.0, seed=0):
    """가장 많은 점이 올라가는 평면 n·p + d = 0 (|n|=1). 카메라(원점) 쪽이 + 가 되도록 d > 0.

    반환 (n, d, 인라이어 비율) 또는 None
    """
    pts = np.asarray(pts, np.float32)
    if len(pts) < 50:
        return None
    rng = np.random.default_rng(seed)
    best, best_cnt = None, 0
    for _ in range(iters):
        a, b, c = pts[rng.choice(len(pts), 3, replace=False)]
        n = np.cross(b - a, c - a)
        norm = np.linalg.norm(n)
        if norm < 1e-6:
            continue
        n = n / norm
        d = -n @ a
        cnt = int((np.abs(pts @ n + d) < tol).sum())
        if cnt > best_cnt:
            best, best_cnt = (n, d), cnt
    if best is None:
        return None
    # 인라이어로 최소제곱 다듬기
    n, d = best
    inl = pts[np.abs(pts @ n + d) < tol]
    centroid = inl.mean(0)
    _, _, vt = np.linalg.svd(inl - centroid, full_matrices=False)
    n = vt[2]
    d = -n @ centroid
    if d < 0:
        n, d = -n, -d
    return n, float(d), len(inl) / len(pts)


def find_object_by_height(depth_mm, K, roi=None, min_height=10.0, max_height=150.0,
                          plane_tol=4.0, top_band=6.0, min_area=150, min_plane_ratio=0.3):
    """평면(상판)보다 튀어나온 가장 큰 물체의 윗면 중심을 찾는다. 색과 무관.

    K: (fx, fy, cx, cy). roi: [x0, y0, x1, y1] 픽셀.
    반환 (dict(u, v, point(카메라 mm), height, blob, contour, top), None) 또는 (None, 이유 문자열)
    """
    H, W = depth_mm.shape
    x0, y0, x1, y1 = roi if roi is not None else (0, 0, W, H)
    crop = depth_mm[y0:y1, x0:x1]
    P = depth_to_points(crop, *K, u0=x0, v0=y0)
    valid = crop > 0
    sample = P[valid][::4]
    plane = fit_plane_ransac(sample, tol=plane_tol)
    if plane is None or plane[2] < min_plane_ratio:
        return None, 'no plane (plate not found)'
    n, d, _ = plane
    height = P @ n + d                       # 평면에서 카메라 쪽으로의 높이(mm)
    mask = (valid & (height > min_height) & (height < max_height)).astype(np.uint8) * 255
    k = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    ch, cw = crop.shape
    cand = []
    for c in contours:
        bx, by, bw, bh = cv2.boundingRect(c)
        if bx <= 0 or by <= 0 or bx + bw >= cw or by + bh >= ch:
            continue                         # 영역 가장자리에 걸친 것(Dobot 판, 바닥 등)은 제외
        if cv2.contourArea(c) >= min_area:
            cand.append(c)
    if not cand:
        return None, 'no object above plate'
    c = max(cand, key=cv2.contourArea)
    blob = np.zeros_like(mask)
    cv2.drawContours(blob, [c], -1, 255, cv2.FILLED)
    sel = (blob > 0) & valid
    hb = height[sel]
    top_h = float(np.percentile(hb, 95))
    top = sel & (height > top_h - top_band)
    if top.sum() < 10:
        return None, 'no depth on object top'
    point = np.median(P[top], axis=0)
    vs, us = np.nonzero(top)
    full_blob = np.zeros((H, W), np.uint8)
    full_blob[y0:y1, x0:x1] = blob
    full_top = np.zeros((H, W), np.uint8)
    full_top[y0:y1, x0:x1] = top.astype(np.uint8) * 255
    return {'u': float(us.mean() + x0), 'v': float(vs.mean() + y0), 'point': point,
            'height': top_h, 'blob': full_blob, 'contour': c + np.array([x0, y0]), 'top': full_top}, None
