"""so101_node(ROS) -> so101_worker(conda/LeRobot) HTTP 클라이언트. 표준 라이브러리만 사용."""
import json
import time
import urllib.error
import urllib.request

from store_robots.motion import Cancelled, StepFailed


class So101WorkerClient:
    def __init__(self, url='http://127.0.0.1:8100', logger=print, poll=0.2):
        self.url = url.rstrip('/')
        self.log = logger
        self.poll = poll
        self.cancel_check = lambda: False

    def _req(self, method, path, body=None, timeout=5):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={'content-type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b'{}')

    def connect(self):
        try:
            code, body = self._req('GET', '/health')
            self.log(f'[so101:worker] {self.url} {body}')
        except OSError as e:
            self.log(f'[so101:worker] 아직 연결 안 됨 ({e}). conda env에서 so101_worker를 실행하세요')

    def disconnect(self):
        pass

    def pick(self, command_id, marker_id, slot, on_stage=lambda s: None):
        try:
            code, body = self._req('POST', '/pick',
                                   {'command_id': command_id, 'marker_id': marker_id, 'slot': slot})
        except OSError as e:
            raise StepFailed(f'so101_worker 연결 실패: {e}')
        if code >= 300:
            raise StepFailed(f'so101_worker 거부: {body.get("error", code)}')
        last, cancel_sent = None, False
        while True:
            if self.cancel_check() and not cancel_sent:
                self._req('POST', '/cancel', {'command_id': command_id})
                cancel_sent = True
            _, st = self._req('GET', '/status')
            if st.get('command_id') == command_id:
                if st['stage'] != last:
                    last = st['stage']
                    on_stage(last)
                if st['state'] == 'SUCCEEDED':
                    return st
                if st['state'] == 'CANCELED':
                    raise Cancelled(st.get('message', ''))
                if st['state'] == 'FAILED':
                    raise StepFailed(st.get('message', 'SO-101 작업 실패'))
            time.sleep(self.poll)
