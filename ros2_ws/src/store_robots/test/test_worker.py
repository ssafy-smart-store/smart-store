"""so101_worker / ArUco 테스트 (ROS·팔 없이). python3 -m pytest test -q"""
import os
import sys
import threading
import time

import cv2
import numpy as np
import pytest

from store_robots import aruco_slot
from store_robots.drivers.so101_worker_client import So101WorkerClient
from store_robots.motion import Cancelled, StepFailed
from store_robots.so101_worker import So101Worker, build_rollout_cmd, load_config, serve

CFG = os.path.join(os.path.dirname(__file__), '..', 'config', 'so101_worker.yaml')


def shelf_image(markers, w=640, h=480):
    """흰 배경에 (marker_id, x비율) 마커를 그린 가짜 기둥 카메라 영상."""
    img = np.full((h, w, 3), 255, np.uint8)
    d = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    for mid, xr in markers:
        m = cv2.aruco.generateImageMarker(d, mid, 80)
        x0, y0 = int(xr * w) - 40, h // 2 - 40
        img[y0:y0 + 80, x0:x0 + 80] = cv2.cvtColor(m, cv2.COLOR_GRAY2BGR)
    return img


def test_aruco_left_right():
    img = shelf_image([(10, 0.25), (11, 0.75)])
    cfg = {'slots': aruco_slot.DEFAULT_SLOTS, 'min_hits': 3}
    assert aruco_slot.find_slot([img] * 5, 10, cfg)[0] == 'left'
    assert aruco_slot.find_slot([img] * 5, 11, cfg)[0] == 'right'
    slot, found = aruco_slot.find_slot([img] * 5, 99, cfg)
    assert slot is None and set(found) == {10, 11}


def test_aruco_swapped_boxes_follow_marker():
    # 박스 위치를 바꿔 놓으면 마커 위치를 따라간다
    img = shelf_image([(11, 0.25), (10, 0.75)])
    assert aruco_slot.find_slot([img] * 5, 11, {'min_hits': 3})[0] == 'left'


def test_rollout_cmd_uses_side_policy():
    cfg = load_config(CFG)
    cmd = build_rollout_cmd(cfg, 'right')
    assert '--strategy.type=base' in cmd and '--robot.type=so101_follower' in cmd
    assert any(c.startswith('--policy.path=') and 'act_right' in c for c in cmd)
    assert '--task=pick the right box and place it on the tray' in cmd


@pytest.fixture
def worker(tmp_path):
    cfg = load_config(CFG)
    img = tmp_path / 'shelf.png'
    cv2.imwrite(str(img), shelf_image([(10, 0.25), (11, 0.75)]))
    cfg['aruco'].update(enabled=True, image=str(img))
    cfg['act']['command_override'] = [sys.executable, '-c', 'import time; time.sleep(1.0)']
    cfg['mock_speed'] = 5000.0
    w = So101Worker(cfg, mock=True, log=lambda m: None)
    srv = serve(w, '127.0.0.1', 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield w, f'http://127.0.0.1:{srv.server_address[1]}'
    srv.shutdown()


def test_act_pick_flow(worker):
    _, url = worker
    stages = []
    st = So101WorkerClient(url, logger=lambda m: None, poll=0.05).pick('c1', 11, 'B', stages.append)
    assert st['state'] == 'SUCCEEDED' and st['slot'] == 'right'
    assert 'act_right' in stages and stages[-1] == 'done'


def test_missing_marker_fails_with_reason(worker):
    _, url = worker
    with pytest.raises(StepFailed, match='마커 42 미검출'):
        So101WorkerClient(url, logger=lambda m: None, poll=0.05).pick('c2', 42, 'A')


def test_cancel_during_act(worker):
    w, url = worker
    w.cfg['act']['command_override'] = [sys.executable, '-c', 'import time; time.sleep(30)']
    cli = So101WorkerClient(url, logger=lambda m: None, poll=0.05)
    stop = threading.Event()
    cli.cancel_check = stop.is_set

    def on_stage(s):
        if s.startswith('act_'):
            threading.Timer(0.3, stop.set).start()

    t0 = time.time()
    with pytest.raises(Cancelled):
        cli.pick('c3', 10, 'A', on_stage)
    assert time.time() - t0 < 10          # 30초짜리 rollout을 기다리지 않고 끊음
    assert w.job.proc.poll() is not None  # rollout 프로세스가 실제로 종료됨


def test_busy_rejects_second_pick(worker):
    w, url = worker
    w.cfg['act']['command_override'] = [sys.executable, '-c', 'import time; time.sleep(2)']
    a = So101WorkerClient(url, logger=lambda m: None, poll=0.05)
    t = threading.Thread(target=lambda: a.pick('c4', 10, 'A'), daemon=True)
    t.start()
    time.sleep(0.3)
    with pytest.raises(StepFailed, match='사용 중'):
        So101WorkerClient(url, logger=lambda m: None).pick('c5', 11, 'B')
    t.join(10)


def test_teach_mode_fallback(worker):
    w, url = worker
    w.cfg['pick_mode'] = 'teach'
    stages = []
    st = So101WorkerClient(url, logger=lambda m: None, poll=0.05).pick('c6', 10, 'A', stages.append)
    assert st['state'] == 'SUCCEEDED' and 'teach_pick' in stages
    assert w.driver.read_joints()['gripper'] == pytest.approx(w.cfg['pose_cfg']['gripper_open'])
