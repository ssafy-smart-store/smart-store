"""SO-101 실물 작업 프로세스 (ROS 없음, conda env "lerobot"에서 실행).

왜 따로 도는가: ROS2 Humble은 Python 3.10, LeRobot 0.6.0 env는 Python 3.12라서
rclpy 노드 안에서 LeRobot을 import할 수 없다. 그래서 so101_node(ROS)는 이 프로세스에 HTTP로 일을 넘긴다.

pick 한 번 (pick_mode: act, 기본)
    1. 기둥(front) 카메라로 ArUco 검출 -> 주문 마커가 왼쪽/오른쪽 중 어디 있는지 판단
    2. 그쪽 ACT 정책으로 lerobot-rollout 실행 (대기 자세 -> 집기 -> 트레이에 놓기 -> 대기 자세)
       정책은 녹화 때처럼 대기 자세에서 시작해 대기 자세로 끝나므로 teach 이동이 필요 없다.
pick_mode: teach 이면 2번 대신 so101_poses.yaml의 고정 자세로 집는다 (ACT가 안 될 때 예비).

실행
    conda activate lerobot
    cd <repo>/ros2_ws/src/store_robots
    python -m store_robots.so101_worker                    # 설정: config/so101_worker.yaml
    python -m store_robots.so101_worker --mock             # 팔·카메라 없이 흐름만

HTTP (127.0.0.1:8100)
    POST /pick   {"command_id", "marker_id", "slot"}  -> 202 / 409(사용 중)
    GET  /status                                      -> {"command_id", "state", "stage", "message", "slot"}
    POST /cancel {"command_id"}                       -> 202
"""
import argparse
import json
import os
import signal
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yaml

from store_robots import aruco_slot
from store_robots.drivers.so101_driver import make_so101_driver
from store_robots.motion import Cancelled, StepFailed, run_steps, so101_pick_steps


def load_config(path):
    with open(path, encoding='utf-8') as f:
        cfg = yaml.safe_load(f)
    poses_path = cfg.get('poses_file', 'so101_poses.yaml')
    if not os.path.isabs(poses_path):
        poses_path = os.path.join(os.path.dirname(os.path.abspath(path)), poses_path)
    with open(poses_path, encoding='utf-8') as f:
        cfg['pose_cfg'] = yaml.safe_load(f)
    return cfg


def build_rollout_cmd(cfg, side):
    r, a = cfg['robot'], cfg['act']
    if a.get('command_override'):               # 테스트용 가짜 명령
        return list(a['command_override'])
    policy = a['policies'].get(side)
    if not policy:
        raise StepFailed(f'{side} 정책 경로가 설정에 없습니다 (act.policies.{side})')
    return [
        a.get('rollout_bin', 'lerobot-rollout'),
        '--strategy.type=base',
        '--robot.type=so101_follower',
        f'--robot.port={r["port"]}',
        f'--robot.id={r["id"]}',
        f'--robot.cameras={a["cameras"]}',
        f'--policy.path={os.path.expanduser(policy)}',
        f'--task={a["tasks"].get(side, "pick")}',
        f'--duration={a.get("duration", 20)}',
    ] + list(a.get('extra_args', []))


class Job:
    def __init__(self, req):
        self.command_id = str(req.get('command_id', ''))
        self.marker_id = int(req.get('marker_id', -1))
        self.back_slot = req.get('slot')
        self.state, self.stage, self.message, self.slot = 'RUNNING', 'start', '', None
        self.cancel = threading.Event()
        self.proc = None

    def view(self):
        return {'command_id': self.command_id, 'state': self.state, 'stage': self.stage,
                'message': self.message, 'slot': self.slot}


class So101Worker:
    def __init__(self, cfg, mock=False, log=print):
        self.cfg, self.mock, self.log = cfg, mock, log
        self.driver = None          # teach 모드에서만 팔에 직접 연결
        self.job = None
        self.lock = threading.Lock()

    # ---- 요청 처리 ----
    def start(self, req):
        with self.lock:
            if self.job and self.job.state == 'RUNNING':
                if self.job.command_id == str(req.get('command_id')):
                    return 202, {'accepted': True, 'duplicate': True}
                return 409, {'accepted': False, 'error': f'사용 중 ({self.job.command_id[:8]})'}
            self.job = Job(req)
        threading.Thread(target=self._run, args=(self.job,), daemon=True).start()
        return 202, {'accepted': True}

    def status(self):
        return 200, (self.job.view() if self.job else {'state': 'IDLE'})

    def cancel(self, req):
        job = self.job
        if not job or job.command_id != str(req.get('command_id')):
            return 404, {'accepted': False, 'error': '해당 작업 없음'}
        job.cancel.set()
        if job.proc and job.proc.poll() is None:
            os.killpg(job.proc.pid, signal.SIGINT)   # lerobot-rollout을 Ctrl+C처럼 종료
        return 202, {'accepted': True}

    # ---- 단계 ----
    def _stage(self, job, name):
        if job.cancel.is_set():
            raise Cancelled(name)
        job.stage = name
        self.log(f'[{job.command_id[:8]}] {name}')

    def _find_side(self, job):
        ac = self.cfg.get('aruco', {})
        if not ac.get('enabled', True):
            return job.back_slot
        src = ac.get('image') if self.mock and ac.get('image') else ac.get('camera', 0)
        if isinstance(src, str) and os.path.isfile(src):
            import cv2
            frames = [cv2.imread(src)] * int(ac.get('frames', 10))
        else:
            frames = aruco_slot.grab_frames(src, int(ac.get('frames', 10)))
        side, found = aruco_slot.find_slot(frames, job.marker_id, ac)
        if side is None:
            seen = ', '.join(f'{i}@{x:.2f}' for i, (x, _) in sorted(found.items())) or '없음'
            raise StepFailed(f'주문 마커 {job.marker_id} 미검출 (보인 마커: {seen})')
        return side

    def _run_act(self, job, side):
        cmd = build_rollout_cmd(self.cfg, side)
        self.log('rollout: ' + ' '.join(cmd))
        timeout = float(self.cfg['act'].get('duration', 20)) + 60
        job.proc = subprocess.Popen(cmd, start_new_session=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        tail = []

        def read():
            for line in job.proc.stdout:
                tail.append(line.rstrip())
                del tail[:-20]
        threading.Thread(target=read, daemon=True).start()
        start = time.time()
        while job.proc.poll() is None:
            if time.time() - start > timeout:
                os.killpg(job.proc.pid, signal.SIGINT)
                job.proc.wait(10)
                raise StepFailed('ACT 실행 시간 초과')
            time.sleep(0.1)
        if job.cancel.is_set():
            raise Cancelled('act')
        if job.proc.returncode != 0:
            raise StepFailed(f'lerobot-rollout 종료코드 {job.proc.returncode}: ' + ' | '.join(tail[-3:]))

    def _run_teach(self, job, side):
        pc = self.cfg['pose_cfg']
        if self.driver is None:
            kw = dict(gripper_open=float(pc.get('gripper_open', 60.0)),
                      gripper_closed=float(pc.get('gripper_closed', 5.0)), logger=self.log)
            if self.mock:
                self.driver = make_so101_driver('mock', speed=float(self.cfg.get('mock_speed', 80.0)), **kw)
            else:
                kw.update(port=self.cfg['robot']['port'], robot_id=self.cfg['robot']['id'])
                self.driver = make_so101_driver('lerobot', **kw)
        self.driver.cancel_check = job.cancel.is_set
        self.driver.connect()
        try:
            run_steps(so101_pick_steps(self.driver, pc['poses'], side), job.cancel.is_set)
        finally:
            self.driver.cancel_check = lambda: False
            self.driver.disconnect()   # 끊어 두어야 다음에 rollout이 포트를 쓸 수 있다

    def _run(self, job):
        try:
            self._stage(job, 'aruco')
            job.slot = self._find_side(job)
            if self.cfg.get('pick_mode', 'act') == 'teach':
                self._stage(job, 'teach_pick')
                self._run_teach(job, job.slot)
            else:
                self._stage(job, f'act_{job.slot}')
                self._run_act(job, job.slot)
            job.state, job.stage = 'SUCCEEDED', 'done'
        except Cancelled as e:
            job.state, job.message = 'CANCELED', f'정지됨 ({e})'
        except StepFailed as e:
            job.state, job.message = 'FAILED', str(e)
        except Exception as e:  # noqa: BLE001
            job.state, job.message = 'FAILED', f'{type(e).__name__}: {e}'
        self.log(f'[{job.command_id[:8]}] {job.state} {job.message}')


def serve(worker, host, port):
    class H(BaseHTTPRequestHandler):
        def _reply(self, code, body):
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('content-type', 'application/json; charset=utf-8')
            self.send_header('content-length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path.startswith('/status'):
                return self._reply(*worker.status())
            if self.path == '/health':
                return self._reply(200, {'ok': True, 'mock': worker.mock,
                                         'pick_mode': worker.cfg.get('pick_mode', 'act')})
            self._reply(404, {'error': 'not found'})

        def do_POST(self):
            try:
                n = int(self.headers.get('content-length') or 0)
                req = json.loads(self.rfile.read(n) or b'{}')
            except json.JSONDecodeError:
                return self._reply(400, {'error': 'JSON 형식 오류'})
            if self.path == '/pick':
                return self._reply(*worker.start(req))
            if self.path == '/cancel':
                return self._reply(*worker.cancel(req))
            self._reply(404, {'error': 'not found'})

        def log_message(self, *a):
            pass

    return ThreadingHTTPServer((host, port), H)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', default=os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'config', 'so101_worker.yaml'))
    ap.add_argument('--mock', action='store_true', help='팔 없이 실행 (설정의 mock 섹션 값 사용)')
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8100)
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    if a.mock and cfg.get('mock'):
        for k, v in cfg['mock'].items():          # mock 섹션 값으로 덮어쓰기
            if isinstance(v, dict):
                cfg.setdefault(k, {}).update(v)
            else:
                cfg[k] = v
    w = So101Worker(cfg, mock=a.mock)
    srv = serve(w, a.host, a.port)
    print(f'so101_worker on http://{a.host}:{a.port} (mock={a.mock}, pick_mode={cfg.get("pick_mode", "act")})')
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
