"""Back(웹 서버) <-> 로봇 Gateway 핵심 로직. ROS 없이 동작한다 (표준 라이브러리만 사용).

Back 계약 (smart-store-backend/docs/API_SPEC.md 5장)
  Back -> Gateway  POST /robot/commands        -> 202 {"accepted": true}   (접수만, 성공 아님)
  Back -> Gateway  POST /robot/commands/stop   -> 202 {"accepted": true}   (취소 확인 후 STOPPED 보고)
  Gateway -> Back  POST /api/internal/robot-events  {task_id, command_id, order_id, robot, status, result, error}
  - 같은 command_id가 다시 오면 재실행하지 않는다 (멱등).
  - inspect 완료 결과에는 detected_marker_id(int 또는 null)가 있어야 한다.

로봇별 실행기(executor)를 갈아끼운다.
  - SimExecutor          : 일정 시간 뒤 완료 (TurtleBot3, 컨베이어 등 아직 없는 장비 대역)
  - LocalDriverExecutor  : ROS 없이 mock 드라이버로 SO-101/Dobot 시퀀스 실행 (테스트용)
  - RosActionExecutor    : gateway_node.py에 있음. ROS2 액션 서버로 전달

ROS 없이 단독 실행 (팀원이 Back REAL 모드를 시험할 때):
  GATEWAY_TOKEN=dev-token python3 -m store_robots.gateway_core --local-drivers
"""
import argparse
import hmac
import json
import os
import queue
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REQUIRED = ('task_id', 'command_id', 'order_id', 'robot', 'command', 'params')


class CommandError(Exception):
    """잘못된 명령 -> HTTP 400 (Back은 '명령 접수 실패'로 처리)."""

    status = 400


class ExecutorUnavailable(Exception):
    """장비 노드가 떠 있지 않음 -> HTTP 503."""

    status = 503


class Job:
    def __init__(self, cmd):
        self.cmd = cmd
        self.command_id = cmd['command_id']
        self.robot = cmd['robot']
        self.command = cmd['command']
        self.finished = False
        self.stop_requested = False
        self.cancel_event = threading.Event()
        self.handle = None   # 실행기별 상태 (예: ROS goal handle)


# --------------------------------------------------------------------------- executors
class SimExecutor:
    """delay초 뒤 완료. inspect는 기대 마커를 그대로 검출한 것으로 보고한다."""

    def __init__(self, delay=3.0, commands=None):
        self.delay = delay
        self.commands = commands   # None이면 모든 명령 허용

    def start(self, job, done):
        if self.commands is not None and job.command not in self.commands:
            raise CommandError(f'{job.robot}: 지원하지 않는 명령 {job.command}')

        def run():
            if job.cancel_event.wait(self.delay):
                done('STOPPED', {}, None)
                return
            result = {}
            if job.command == 'inspect':
                result = {'detected_marker_id': job.cmd['params'].get('expected_marker_id')}
            done('COMPLETED', result, None)

        threading.Thread(target=run, daemon=True).start()

    def cancel(self, job):
        job.cancel_event.set()


class LocalDriverExecutor:
    """ROS 없이 motion.py 시퀀스를 mock 드라이버로 실행 (액션 서버와 같은 코드 경로)."""

    def __init__(self, robot, driver, poses):
        self.robot, self.driver, self.poses = robot, driver, poses
        self.lock = threading.Lock()
        self.fail_next = None

    def start(self, job, done):
        from store_robots.motion import (Cancelled, StepFailed, dobot_unload_steps,
                                         run_steps, so101_pick_steps)
        p = job.cmd['params']
        fail_at, self.fail_next = self.fail_next, None
        if self.robot == 'so101' and job.command == 'pick':
            slot = (p.get('pickup_position') or {}).get('slot')
            if not slot:
                raise CommandError('pick: params.pickup_position.slot 없음')
            steps = so101_pick_steps(self.driver, self.poses, slot, fail_at)
        elif self.robot == 'dobot' and job.command == 'unload':
            steps = dobot_unload_steps(self.driver, self.poses, fail_at)
        else:
            raise CommandError(f'{self.robot}: 지원하지 않는 명령 {job.command}')
        if not self.lock.acquire(blocking=False):
            raise ExecutorUnavailable(f'{self.robot} 사용 중')

        def run():
            self.driver.cancel_check = job.cancel_event.is_set
            try:
                run_steps(steps, job.cancel_event.is_set)
                done('COMPLETED', {}, None)
            except Cancelled:
                done('STOPPED', {}, None)
            except StepFailed as e:
                done('FAILED', {}, str(e))
            except Exception as e:  # noqa: BLE001
                done('FAILED', {}, f'{type(e).__name__}: {e}')
            finally:
                self.driver.cancel_check = lambda: False
                self.lock.release()

        threading.Thread(target=run, daemon=True).start()

    def cancel(self, job):
        job.cancel_event.set()


# --------------------------------------------------------------------------- reporter
class EventReporter:
    """완료/실패/정지 이벤트를 Back에 POST. 연결 오류·5xx는 재시도, 4xx는 로그만 남김."""

    def __init__(self, back_url, token, log=print, retries=5):
        self.url = back_url.rstrip('/') + '/api/internal/robot-events'
        self.token = token
        self.log = log
        self.retries = retries
        self.q = queue.Queue()
        threading.Thread(target=self._loop, daemon=True).start()

    def send(self, event):
        self.q.put(event)

    def _loop(self):
        while True:
            event = self.q.get()
            body = json.dumps(event).encode()
            for attempt in range(1, self.retries + 1):
                req = urllib.request.Request(self.url, data=body, method='POST', headers={
                    'content-type': 'application/json', 'authorization': 'Bearer ' + self.token})
                try:
                    with urllib.request.urlopen(req, timeout=5) as r:
                        self.log(f'event -> Back {event["robot"]}/{event["status"]} task={event["task_id"]}: {r.status}')
                    break
                except urllib.error.HTTPError as e:
                    msg = e.read().decode(errors='replace')
                    self.log(f'event 거부됨 HTTP {e.code}: {msg}')
                    if e.code < 500:
                        break
                except OSError as e:
                    self.log(f'event 전송 실패 ({attempt}/{self.retries}): {e}')
                time.sleep(min(2 ** attempt, 10) * 0.5)


# --------------------------------------------------------------------------- core
class GatewayCore:
    def __init__(self, token, executors, reporter, log=print):
        if not token:
            raise ValueError('GATEWAY_TOKEN이 비어 있습니다 (Back .env의 GATEWAY_TOKEN과 같게)')
        self.token = token
        self.executors = executors          # robot 이름 -> executor
        self.reporter = reporter
        self.log = log
        self.jobs = {}                      # command_id -> Job
        self.lock = threading.Lock()

    def authorized(self, header):
        return hmac.compare_digest(('Bearer ' + self.token).encode(), (header or '').encode())

    @staticmethod
    def _validate(cmd):
        if not isinstance(cmd, dict) or any(k not in cmd for k in REQUIRED):
            raise CommandError(f'필수 필드 누락: {REQUIRED}')
        if not isinstance(cmd['params'], dict):
            raise CommandError('params는 객체여야 합니다')

    def submit(self, cmd):
        self._validate(cmd)
        with self.lock:
            if cmd['command_id'] in self.jobs:
                return 202, {'accepted': True, 'duplicate': True}
            ex = self.executors.get(cmd['robot'])
            if ex is None:
                raise CommandError(f'알 수 없는 robot: {cmd["robot"]}')
            job = Job(cmd)
            self.jobs[job.command_id] = job
        try:
            ex.start(job, lambda s, r, e: self._done(job, s, r, e))
        except Exception:
            with self.lock:
                self.jobs.pop(job.command_id, None)
            raise
        self.log(f'accepted {job.robot}/{job.command} task={cmd["task_id"]} cmd={job.command_id[:8]}')
        return 202, {'accepted': True}

    def stop(self, cmd):
        self._validate(cmd)
        job = self.jobs.get(cmd['command_id'])
        if job is None:
            return 404, {'accepted': False, 'error': '해당 command_id 없음'}
        if job.finished:
            return 409, {'accepted': False, 'error': '이미 종료된 명령'}
        job.stop_requested = True
        self.executors[job.robot].cancel(job)
        self.log(f'stop requested {job.robot}/{job.command} cmd={job.command_id[:8]}')
        return 202, {'accepted': True}

    def _done(self, job, status, result, error):
        with self.lock:
            if job.finished:
                return
            job.finished = True
        if job.stop_requested and status == 'COMPLETED':
            # Back은 정지 요청 중인 작업의 COMPLETED를 받지 않는다. 실제로는 끝났다는 사실을 그대로 알린다.
            status, error = 'FAILED', '정지 요청 전에 작업이 완료됨 (장비 상태 확인 필요)'
        event = {k: job.cmd[k] for k in ('task_id', 'command_id', 'order_id', 'robot')}
        event.update(status=status, result=result or {})
        if error:
            event['error'] = error
        self.reporter.send(event)


# --------------------------------------------------------------------------- HTTP
def make_http_server(core, host, port):
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code, body):
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('content-type', 'application/json; charset=utf-8')
            self.send_header('content-length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == '/health':
                return self._reply(200, {'ok': True, 'robots': sorted(core.executors)})
            self._reply(404, {'error': 'not found'})

        def do_POST(self):
            if not core.authorized(self.headers.get('authorization')):
                return self._reply(401, {'accepted': False, 'error': 'unauthorized'})
            try:
                n = int(self.headers.get('content-length') or 0)
                cmd = json.loads(self.rfile.read(n) or b'{}')
                if self.path == '/robot/commands':
                    return self._reply(*core.submit(cmd))
                if self.path == '/robot/commands/stop':
                    return self._reply(*core.stop(cmd))
                return self._reply(404, {'error': 'not found'})
            except (CommandError, ExecutorUnavailable) as e:
                return self._reply(e.status, {'accepted': False, 'error': str(e)})
            except json.JSONDecodeError:
                return self._reply(400, {'accepted': False, 'error': 'JSON 형식 오류'})

        def log_message(self, fmt, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)


# --------------------------------------------------------------------------- standalone
def main(argv=None):
    ap = argparse.ArgumentParser(description='ROS 없이 도는 Gateway (Back REAL 모드 시험용)')
    ap.add_argument('--back-url', default=os.environ.get('BACK_URL', 'http://127.0.0.1:3000'))
    ap.add_argument('--token', default=os.environ.get('GATEWAY_TOKEN', ''))
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8000)
    ap.add_argument('--sim-delay', type=float, default=2.0)
    ap.add_argument('--local-drivers', action='store_true',
                    help='so101/dobot을 mock 드라이버 시퀀스로 실행 (없으면 단순 지연)')
    a = ap.parse_args(argv)

    sim = SimExecutor(a.sim_delay)
    executors = {'turtlebot3': sim, 'conveyor': sim, 'so101': sim, 'dobot': sim}
    if a.local_drivers:
        import yaml
        from store_robots.drivers import make_dobot_driver, make_so101_driver
        cfg_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'config')
        with open(os.path.join(cfg_dir, 'so101_poses.yaml'), encoding='utf-8') as f:
            so_cfg = yaml.safe_load(f)
        with open(os.path.join(cfg_dir, 'dobot_poses.yaml'), encoding='utf-8') as f:
            db_cfg = yaml.safe_load(f)
        quiet = dict(logger=lambda m: None)
        executors['so101'] = LocalDriverExecutor('so101', make_so101_driver('mock', speed=400.0, **quiet), so_cfg['poses'])
        executors['dobot'] = LocalDriverExecutor('dobot', make_dobot_driver('mock', speed_mm_s=600.0, **quiet), db_cfg['poses'])

    core = GatewayCore(a.token, executors, EventReporter(a.back_url, a.token))
    srv = make_http_server(core, a.host, a.port)
    print(f'gateway on http://{a.host}:{a.port} -> Back {a.back_url}')
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
