"""SO-101 실물 작업 프로세스 (ROS 없음, conda env "lerobot"에서 실행).

왜 따로 도는가: ROS2 Humble은 Python 3.10, LeRobot 0.6.0 env는 Python 3.12라서
rclpy 노드 안에서 LeRobot을 import할 수 없다. 그래서 so101_node(ROS)는 이 프로세스에 HTTP로 일을 넘긴다.

pick 한 번 (pick_mode: act, 기본)
    ACT 정책 하나로 lerobot-rollout 실행: 대기 자세 -> 팔 앞쪽 박스 집기 -> 먼 쪽 트레이에 놓기 -> 대기 자세.
    어떤 상품 주문이든 동작은 같다. 무슨 상품인지는 컨베이어 웹캠이 ArUco로 확인해 분류한다.
pick_mode: teach 이면 ACT 대신 so101_poses.yaml의 고정 자세로 집는다 (ACT가 안 될 때 예비).

실행
    conda activate lerobot
    cd <repo>/ros2_ws/src/store_robots
    python -m store_robots.so101_worker                    # 설정: config/so101_worker.yaml
    python -m store_robots.so101_worker --mock             # 팔·카메라 없이 흐름만

HTTP (127.0.0.1:8100)
    POST /pick   {"command_id", "marker_id", "slot"}  -> 202 / 409(사용 중)   (marker_id·slot은 로그용)
    GET  /status                                      -> {"command_id", "state", "stage", "message"}
    POST /cancel {"command_id"}                       -> 202
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yaml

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


def camera_arg(a):
    """yaml에 cameras가 있으면 그대로, 없으면 act/env.sh 의 CAMS를 그대로 쓴다 (녹화 때와 항상 같게)."""
    if a.get('cameras'):
        return a['cameras']
    env_sh = os.path.expanduser(a.get('env_sh', '~/smart-store/act/env.sh'))
    if not os.path.exists(env_sh):
        raise StepFailed(f'카메라 설정이 없습니다: act.cameras 도 {env_sh} 도 없음')
    out = subprocess.run(['bash', '-c', 'source "$0" >/dev/null && printf %s "$CAMS"', env_sh],
                         capture_output=True, text=True, timeout=10)
    if 'index_or_path: ,' in out.stdout or not out.stdout:
        raise StepFailed(f'카메라를 찾지 못했습니다 (USB 연결 확인): {out.stderr.strip()}')
    return out.stdout


PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECK_DIR = os.path.expanduser('~/.ros/store_robots/pick_checks')


def load_check_cfg(cfg):
    """act.load_check (없으면 기본값으로 켬). enabled: false 면 예전처럼 lerobot-rollout만 실행."""
    lc = dict(cfg['act'].get('load_check') or {})
    return lc if lc.pop('enabled', True) else None


def build_rollout_cmd(cfg, check_files=None):
    """check_files=(result_json, debug_jpg) 를 주면 적재 확인 래퍼(so101_rollout)로 실행한다."""
    r, a = cfg['robot'], cfg['act']
    if a.get('command_override'):               # 테스트용 가짜 명령
        return list(a['command_override'])
    policy = a.get('policy')
    if not policy:
        raise StepFailed('정책 경로가 설정에 없습니다 (act.policy)')
    lc = load_check_cfg(cfg)
    if lc is not None and check_files:
        head = [sys.executable, '-m', 'store_robots.so101_rollout',
                f'--load-check={json.dumps(lc)}',
                f'--result-file={check_files[0]}', f'--debug-image={check_files[1]}']
    else:
        head = [a.get('rollout_bin', 'lerobot-rollout')]
    return head + [
        '--strategy.type=base',
        '--robot.type=so101_follower',
        f'--robot.port={r["port"]}',
        f'--robot.id={r["id"]}',
        f'--robot.cameras={camera_arg(a)}',
        f'--policy.path={os.path.expanduser(policy)}',
        f'--task={a.get("task", "pick the box and place it on the tray")}',
        f'--duration={a.get("duration", 20)}',
    ] + list(a.get('extra_args', []))


class Job:
    def __init__(self, req):
        self.command_id = str(req.get('command_id', ''))
        self.marker_id = int(req.get('marker_id', -1))
        self.state, self.stage, self.message = 'RUNNING', 'start', ''
        self.cancel = threading.Event()
        self.proc = None
        self.load_check = None

    def view(self):
        return {'command_id': self.command_id, 'state': self.state, 'stage': self.stage,
                'message': self.message, 'load_check': self.load_check}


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

    def _run_act(self, job):
        check_files = None
        if load_check_cfg(self.cfg) is not None and not self.cfg['act'].get('command_override'):
            os.makedirs(CHECK_DIR, exist_ok=True)
            stem = os.path.join(CHECK_DIR, time.strftime('%Y%m%d_%H%M%S') + '_' + job.command_id[:8])
            check_files = (stem + '.json', stem + '.jpg')
        cmd = build_rollout_cmd(self.cfg, check_files)
        self.log('rollout: ' + ' '.join(cmd))
        timeout = float(self.cfg['act'].get('duration', 20)) + 60
        # 웹 카메라 서비스(backend/camera)가 /status의 RUNNING을 보고 카메라를 놓을 시간을 준다
        if not self.mock and job.cancel.wait(float(self.cfg['act'].get('camera_release_wait', 1.5))):
            raise Cancelled('act')
        env = dict(os.environ, PYTHONPATH=PKG_ROOT + os.pathsep + os.environ.get('PYTHONPATH', ''))
        job.proc = subprocess.Popen(cmd, start_new_session=True, env=env,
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
        if check_files:
            self._check_loaded(job, *check_files)

    def _check_loaded(self, job, result_file, debug_image):
        """front 카메라로 본 적재 결과. 박스가 상판에 안 보이면 실패로 보고해 빈 터틀봇이 출발하지 않게 한다."""
        try:
            with open(result_file, encoding='utf-8') as f:
                r = json.load(f)
        except (OSError, ValueError):
            raise StepFailed('적재 확인 결과가 없습니다 (front 카메라 확인)')
        job.load_check = r
        self.log(f'[{job.command_id[:8]}] 적재 확인 {r} (사진 {debug_image})')
        if not r.get('loaded'):
            if not r.get('returned_home'):
                where = '팔이 대기 자세로 돌아오지 않은 채 끝남 (박스를 든 채일 수 있음)'
            elif not r.get('source_cleared'):
                where = '집기 자리에 박스가 그대로 있음'
            else:
                where = '박스를 집었지만 상판에 없음'
            raise StepFailed(f'터틀봇 상판에 박스가 보이지 않습니다 ({where}). 사진: {debug_image}')

    def _run_teach(self, job):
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
            run_steps(so101_pick_steps(self.driver, pc['poses']), job.cancel.is_set)
        finally:
            self.driver.cancel_check = lambda: False
            self.driver.disconnect()   # 끊어 두어야 다음에 rollout이 포트를 쓸 수 있다

    def _run(self, job):
        try:
            if self.cfg.get('pick_mode', 'act') == 'teach':
                self._stage(job, 'teach_pick')
                self._run_teach(job)
            else:
                self._stage(job, 'act')
                self._run_act(job)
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
