"""ROS 없이 돌아가는 테스트: python3 -m pytest src/store_robots/test -q"""
import os
import threading
import time

import pytest
import yaml

from store_robots.drivers import make_dobot_driver, make_so101_driver
from store_robots.gateway_core import (CommandError, GatewayCore, LocalDriverExecutor,
                                       SimExecutor)
from store_robots.motion import (Cancelled, StepFailed, dobot_unload_steps, run_steps,
                                 so101_pick_steps)

CFG = os.path.join(os.path.dirname(__file__), '..', 'config')


def load(name):
    with open(os.path.join(CFG, name), encoding='utf-8') as f:
        return yaml.safe_load(f)


def fast_so101():
    return make_so101_driver('mock', speed=5000.0, logger=lambda m: None)


def fast_dobot():
    return make_dobot_driver('mock', speed_mm_s=50000.0, logger=lambda m: None)


# ---------------------------------------------------------------- motion
def test_so101_pick_reaches_tray_and_releases():
    d, cfg = fast_so101(), load('so101_poses.yaml')
    stages = []
    run_steps(so101_pick_steps(d, cfg['poses']), lambda: False, lambda s, p: stages.append(s))
    assert stages[0] == 'home' and stages[-1] == 'done'
    assert 'grasp' in stages and stages.index('grasp') < stages.index('release')
    assert d.read_joints()['shoulder_pan'] == pytest.approx(cfg['poses']['home']['shoulder_pan'])
    assert d.read_joints()['gripper'] == pytest.approx(cfg['gripper_open'])


def test_so101_missing_pose_fails_with_reason():
    poses = dict(load('so101_poses.yaml')['poses'])
    del poses['box']
    with pytest.raises(StepFailed, match='"box"'):
        so101_pick_steps(fast_so101(), poses)


def test_force_fail_stage():
    d = fast_so101()
    steps = so101_pick_steps(d, load('so101_poses.yaml')['poses'], fail_at='grasp')
    with pytest.raises(StepFailed, match='grasp'):
        run_steps(steps, lambda: False)


def test_dobot_unload_cancel_midway_keeps_tool_on():
    d = make_dobot_driver('mock', speed_mm_s=200.0, logger=lambda m: None)
    cfg = load('dobot_poses.yaml')
    stop = threading.Event()
    d.cancel_check = stop.is_set
    seen = []

    def fb(stage, _p):
        seen.append(stage)
        if stage == 'approach_conveyor':
            threading.Timer(0.1, stop.set).start()

    with pytest.raises(Cancelled):
        run_steps(dobot_unload_steps(d, cfg['poses']), stop.is_set, fb)
    assert d.tool_on is True            # 들고 있던 상품을 정지 중에 떨어뜨리지 않음
    assert 'grip_off' not in seen


# ---------------------------------------------------------------- gateway
class FakeReporter:
    def __init__(self):
        self.events, self.cv = [], threading.Condition()

    def send(self, e):
        with self.cv:
            self.events.append(e)
            self.cv.notify_all()

    def wait(self, n, timeout=5.0):
        end = time.time() + timeout
        with self.cv:
            while len(self.events) < n and time.time() < end:
                self.cv.wait(0.05)
        return self.events


def cmd(task_id, robot, command, params, cid=None):
    return {'task_id': task_id, 'command_id': cid or f'cmd-{task_id}', 'order_id': 1,
            'order_item_id': 1, 'unit_index': 1, 'robot': robot, 'command': command, 'params': params}


def make_core(delay=0.05):
    rep = FakeReporter()
    so, db = load('so101_poses.yaml'), load('dobot_poses.yaml')
    ex = {'turtlebot3': SimExecutor(delay), 'conveyor': SimExecutor(delay),
          'so101': LocalDriverExecutor('so101', fast_so101(), so['poses']),
          'dobot': LocalDriverExecutor('dobot', fast_dobot(), db['poses'])}
    return GatewayCore('tok', ex, rep, log=lambda m: None), rep


def test_auth():
    core, _ = make_core()
    assert core.authorized('Bearer tok')
    assert not core.authorized('Bearer nope') and not core.authorized(None)


def test_pick_completes_and_duplicate_is_not_rerun():
    core, rep = make_core()
    c = cmd(2, 'so101', 'pick', {'product_id': 1, 'marker_id': 10, 'pickup_position': {'slot': 'left'}})
    assert core.submit(c) == (202, {'accepted': True})
    assert core.submit(c) == (202, {'accepted': True, 'duplicate': True})
    ev = rep.wait(1)
    time.sleep(0.2)
    assert len(rep.events) == 1
    assert ev[0] == {'task_id': 2, 'command_id': 'cmd-2', 'order_id': 1, 'robot': 'so101',
                     'status': 'COMPLETED', 'result': {}}


def test_inspect_reports_detected_marker():
    core, rep = make_core()
    core.submit(cmd(5, 'conveyor', 'inspect', {'expected_marker_id': 11}))
    assert rep.wait(1)[0]['result'] == {'detected_marker_id': 11}


def test_pick_failure_reason_reaches_back():
    core, rep = make_core()
    core.executors['so101'].fail_next = 'grasp'
    core.submit(cmd(2, 'so101', 'pick', {'pickup_position': {'slot': 'left'}}))
    e = rep.wait(1)[0]
    assert e['status'] == 'FAILED' and 'grasp' in e['error']


def test_stop_reports_stopped():
    core, rep = make_core(delay=5.0)
    c = cmd(1, 'turtlebot3', 'navigate_shelf', {'x': 1, 'y': 0, 'yaw': 0})
    core.submit(c)
    assert core.stop(c)[0] == 202
    assert rep.wait(1)[0]['status'] == 'STOPPED'
    assert core.stop(c)[0] == 409          # 이미 끝난 명령


def test_bad_commands():
    core, _ = make_core()
    with pytest.raises(CommandError):
        core.submit({'robot': 'so101'})
    with pytest.raises(CommandError):
        core.submit(cmd(9, 'robot_x', 'pick', {}))
    with pytest.raises(CommandError):
        core.submit(cmd(9, 'dobot', 'pick', {}))


def test_dobot_force_fail_stops_above_block():
    """force_fail_once=descend_tray 면 블록 위(tray_pre)까지만 가고 내려가지 않는다 (공중 확인용)."""
    from store_robots.motion import StepFailed, dobot_unload_steps, run_steps

    class Rec:
        def __init__(self):
            self.moves, self.tool = [], []

        def move_to(self, *p):
            self.moves.append(p)

        def set_tool(self, on):
            self.tool.append(on)

    poses = {'home': [150, 0, 100, 0], 'conveyor_pre': [0, -120, 80, 0], 'conveyor': [0, -120, 6, 0]}
    d = Rec()
    steps = dobot_unload_steps(d, poses, fail_at='descend_tray', locate=lambda: (240.0, -30.0, -2.0),
                               approach_dz=60.0, press_dz=2.0)
    try:
        run_steps(steps, lambda: False)
        raise AssertionError('멈추지 않음')
    except StepFailed:
        pass
    assert d.moves[-1][:3] == (240.0, -30.0, 58.0) and d.tool == []
