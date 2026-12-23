"""so101_worker 테스트 (ROS·팔 없이). python -m pytest -p no:anyio test -q"""
import os
import sys
import threading
import time

import pytest

from store_robots.drivers.so101_worker_client import So101WorkerClient
from store_robots.motion import Cancelled, StepFailed
from store_robots.so101_worker import So101Worker, build_rollout_cmd, load_config, serve

CFG = os.path.join(os.path.dirname(__file__), '..', 'config', 'so101_worker.yaml')


def test_rollout_cmd_uses_single_policy():
    cfg = load_config(CFG)
    cfg['act']['cameras'] = '{ front: {type: opencv, index_or_path: /dev/x}}'   # 카메라 연결 여부와 무관하게
    cmd = build_rollout_cmd(cfg)
    assert '--strategy.type=base' in cmd and '--robot.type=so101_follower' in cmd
    assert f"--policy.path={os.path.expanduser(cfg['act']['policy'])}" in cmd
    assert all(a in cmd for a in cfg['act']['extra_args'])   # 예: Diffusion DDIM 옵션
    assert '--task=pick the box and place it on the tray' in cmd
    assert cmd[0] == cfg['act'].get('rollout_bin', 'lerobot-rollout')   # 적재 확인 파일을 안 주면 원래 명령


def test_rollout_cmd_with_load_check():
    cfg = load_config(CFG)
    cfg['act']['cameras'] = '{ front: {type: opencv, index_or_path: /dev/x}}'
    cmd = build_rollout_cmd(cfg, ('/tmp/r.json', '/tmp/d.jpg'))
    assert cmd[1:3] == ['-m', 'store_robots.so101_rollout']
    assert '--result-file=/tmp/r.json' in cmd and any(c.startswith('--load-check=') for c in cmd)
    cfg['act']['load_check'] = {'enabled': False}
    assert build_rollout_cmd(cfg, ('/tmp/r.json', '/tmp/d.jpg'))[0] == 'lerobot-rollout'


def test_rollout_cameras_come_from_act_env(tmp_path):
    """yaml에 cameras가 없으면 act/env.sh 의 CAMS(녹화 때 쓴 것)를 그대로 넘긴다."""
    env = tmp_path / 'env.sh'
    env.write_text('export CAMS="{ front: {type: opencv, index_or_path: /dev/a}, wrist: {type: opencv, index_or_path: /dev/b}}"\n')
    cfg = load_config(CFG)
    cfg['act'].pop('cameras', None)
    cfg['act']['env_sh'] = str(env)
    cmd = build_rollout_cmd(cfg)
    assert '--robot.cameras={ front: {type: opencv, index_or_path: /dev/a}, wrist: {type: opencv, index_or_path: /dev/b}}' in cmd
    env.write_text('export CAMS="{ front: {type: opencv, index_or_path: /dev/a, w: 1}, wrist: {type: opencv, index_or_path: , w: 1}}"\n')
    with pytest.raises(StepFailed, match='카메라'):
        build_rollout_cmd(cfg)


def test_task_matches_act_env():
    """녹화(act/env.sh TASK)와 실행(so101_worker.yaml act.task) 문장이 다르면 정책이 엉뚱하게 움직인다."""
    env = open(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'act', 'env.sh'),
               encoding='utf-8').read()
    assert f'TASK="{load_config(CFG)["act"]["task"]}"' in env


def test_missing_policy_fails_with_reason():
    cfg = load_config(CFG)
    cfg['act'].pop('policy')
    with pytest.raises(StepFailed, match='act.policy'):
        build_rollout_cmd(cfg)


@pytest.fixture
def worker():
    cfg = load_config(CFG)
    cfg['act']['command_override'] = [sys.executable, '-c', 'import time; time.sleep(1.0)']
    cfg['mock_speed'] = 5000.0
    w = So101Worker(cfg, mock=True, log=lambda m: None)
    srv = serve(w, '127.0.0.1', 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield w, f'http://127.0.0.1:{srv.server_address[1]}'
    srv.shutdown()


def test_act_pick_flow_same_for_any_product(worker):
    _, url = worker
    for i, (marker, slot) in enumerate(((10, 'A'), (12, 'C'))):   # 어떤 상품이든 같은 동작
        stages = []
        st = So101WorkerClient(url, logger=lambda m: None, poll=0.05).pick(f'c1{i}', marker, slot, stages.append)
        assert st['state'] == 'SUCCEEDED'
        assert stages[0] == 'act' and stages[-1] == 'done'


def test_rollout_failure_reported(worker):
    w, url = worker
    w.cfg['act']['command_override'] = [sys.executable, '-c', 'print("motor error"); raise SystemExit(3)']
    with pytest.raises(StepFailed, match='종료코드 3'):
        So101WorkerClient(url, logger=lambda m: None, poll=0.05).pick('c2', 10, 'A')


def test_cancel_during_act(worker):
    w, url = worker
    w.cfg['act']['command_override'] = [sys.executable, '-c', 'import time; time.sleep(30)']
    cli = So101WorkerClient(url, logger=lambda m: None, poll=0.05)
    stop = threading.Event()
    cli.cancel_check = stop.is_set

    def on_stage(s):
        if s == 'act':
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
