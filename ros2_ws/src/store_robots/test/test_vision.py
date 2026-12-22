"""비전 계산 + 카메라 기반 unload 시퀀스 테스트 (ROS/카메라 없이)."""
import os

import cv2
import numpy as np
import pytest
import yaml

from store_robots import vision
from store_robots.drivers import make_dobot_driver
from store_robots.motion import StepFailed, dobot_unload_steps, run_steps

CFG = os.path.join(os.path.dirname(__file__), '..', 'config', 'dobot_poses.yaml')


def load():
    with open(CFG, encoding='utf-8') as f:
        return yaml.safe_load(f)


def rot(axis, deg):
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    return {'x': np.array([[1, 0, 0], [0, c, -s], [0, s, c]]),
            'z': np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])}[axis]


def test_fit_rigid_recovers_transform_from_coplanar_points():
    # 카메라가 아래를 보고(x축 180도) 옆으로 돌아간 자세, 점은 모두 같은 높이(터틀봇 상판)
    R_true = rot('z', -90) @ rot('x', 180)
    t_true = np.array([250.0, -180.0, 420.0])
    rob = np.array([[180, -250, -30], [300, -250, -30], [300, -120, -30],
                    [180, -120, -30], [240, -185, -30]], float)
    cam = (R_true.T @ (rob - t_true).T).T
    R, t = vision.fit_rigid(cam, rob)
    assert np.allclose(R, R_true, atol=1e-6) and np.allclose(t, t_true, atol=1e-6)
    assert vision.residuals_mm(R, t, cam, rob).max() < 1e-6


def test_fit_rigid_with_noise_stays_close():
    rng = np.random.default_rng(0)
    R_true, t_true = rot('z', 30) @ rot('x', 150), np.array([100.0, 50.0, 300.0])
    rob = rng.uniform([150, -250, -40], [300, -100, -20], (6, 3))
    cam = (R_true.T @ (rob - t_true).T).T + rng.normal(0, 1.0, (6, 3))
    R, t = vision.fit_rigid(cam, rob)
    assert vision.residuals_mm(R, t, cam, rob).max() < 4.0


def test_fit_rigid_rejects_collinear():
    pts = np.array([[0, 0, 0], [10, 0, 0], [20, 0, 0], [30, 0, 0]], float)
    with pytest.raises(ValueError):
        vision.fit_rigid(pts, pts + 5)


def test_find_block_and_depth_on_synthetic_frame():
    v = load()['vision']
    bgr = np.zeros((480, 640, 3), np.uint8)
    bgr[:] = (30, 30, 30)                                 # 검은 상판
    cv2.rectangle(bgr, (300, 200), (340, 240), (0, 120, 255), -1)   # 주황 블록 (BGR)
    depth = np.full((480, 640), 450, np.uint16)
    depth[200:241, 300:341] = 420
    depth[220, 320] = 0                                   # 깊이 구멍은 무시돼야 함
    u, vv, blob, _ = vision.find_block(bgr, v['hsv_lo'], v['hsv_hi'], v['min_area'])
    assert u == pytest.approx(320, abs=1) and vv == pytest.approx(220, abs=1)
    assert vision.block_depth_mm(depth, blob) == pytest.approx(420)
    p = vision.deproject(u, vv, 420, 600, 600, 320, 240)
    assert p == pytest.approx([0, -14, 420], abs=1)


def test_find_block_respects_roi():
    v = load()['vision']
    bgr = np.zeros((480, 640, 3), np.uint8)
    cv2.rectangle(bgr, (20, 20), (80, 80), (0, 120, 255), -1)       # ROI 밖 큰 주황
    cv2.rectangle(bgr, (300, 200), (330, 230), (0, 120, 255), -1)   # ROI 안 블록
    u, vv, _, _ = vision.find_block(bgr, v['hsv_lo'], v['hsv_hi'], 100, roi=[200, 150, 500, 400])
    assert u == pytest.approx(315, abs=1)


def fast_dobot():
    return make_dobot_driver('mock', speed_mm_s=50000.0, logger=lambda m: None)


def test_unload_uses_located_block():
    cfg = load()
    d = fast_dobot()
    moves = []
    orig = d.move_to
    d.move_to = lambda *p: (moves.append(p), orig(*p))
    poses = {k: v for k, v in cfg['poses'].items() if not k.startswith('tray')}
    steps = dobot_unload_steps(d, poses, locate=lambda: (200.0, -150.0, -30.0),
                               approach_dz=40, press_dz=2, bounds=cfg['vision']['bounds'])
    stages = []
    run_steps(steps, lambda: False, lambda s, p: stages.append(s))
    assert stages.index('home') < stages.index('detect_block') < stages.index('approach_tray')
    assert moves[1][:3] == (200.0, -150.0, 10.0)       # tray_pre
    assert moves[2][:3] == (200.0, -150.0, -32.0)      # tray


def test_unload_refuses_out_of_reach_detection():
    cfg = load()
    d = fast_dobot()
    steps = dobot_unload_steps(d, cfg['poses'], locate=lambda: (400.0, 0.0, 0.0),
                               bounds=cfg['vision']['bounds'])
    stages = []
    with pytest.raises(StepFailed, match='작업 범위 밖'):
        run_steps(steps, lambda: False, lambda s, p: stages.append(s))
    assert 'approach_tray' not in stages


def test_tool_offset_roundtrip_and_radial():
    p = np.array([200.0, -150.0, -20.0])
    tip = vision.flange_to_tip(p, 59.7)
    assert np.hypot(*tip[:2]) == pytest.approx(250.0 + 59.7)
    assert np.arctan2(tip[1], tip[0]) == pytest.approx(np.arctan2(p[1], p[0]))
    assert vision.tip_to_flange(tip, 59.7) == pytest.approx(p)
    with pytest.raises(ValueError):
        vision.tip_to_flange([40.0, 0.0, 0.0], 59.7)


def test_calibration_with_tool_offset_is_rigid():
    # 실제 상황: 석션컵 끝이 블록에 닿았을 때 기록되는 건 손목(플랜지) 좌표
    R_true, t_true = rot('z', -90) @ rot('x', 160), np.array([150.0, -250.0, 440.0])
    tips = np.array([[140, -50, -24], [145, -100, -24], [260, -100, -23],
                     [235, 0, -24], [140, 5, -24], [190, -40, -24]], float)
    cam = (R_true.T @ (tips - t_true).T).T
    flange = np.array([vision.tip_to_flange(t, 59.7) for t in tips])
    R0, t0 = vision.fit_rigid(cam, flange)                    # 오프셋 무시하면 안 맞음
    assert vision.residuals_mm(R0, t0, cam, flange).max() > 5
    tip_meas = [vision.flange_to_tip(f, 59.7) for f in flange]
    R, t = vision.fit_rigid(cam, tip_meas)
    assert vision.residuals_mm(R, t, cam, tip_meas).max() < 1e-6
    # 런타임: 카메라 점 -> 끝 -> 플랜지 명령이 원래 플랜지와 같아야 함
    cmd = vision.tip_to_flange(vision.apply_rigid(R, t, cam[2]), 59.7)
    assert cmd == pytest.approx(flange[2], abs=1e-6)
