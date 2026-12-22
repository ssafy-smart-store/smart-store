"""Dobot 드라이버: mock(하드웨어 없음) / pydobot(실물 Dobot Magician, USB 시리얼).

노드는 아래 메서드만 쓴다.
    connect(), disconnect()
    move_to(x, y, z, r)     # mm, deg (Dobot 베이스 좌표). 도착할 때까지 블록
    set_tool(on: bool)      # 흡착컵 또는 그리퍼 켜기/끄기
    read_pose() -> (x, y, z, r)
    cancel_check

pydobot의 move_to(wait=True)는 도착까지 블록하므로 정지 요청은 '현재 이동 한 구간이 끝난 뒤'에 반영된다.
"""
import math
import os
import time

from store_robots.motion import Cancelled


def default_port():
    """DOBOT_PORT 환경변수(act/env.sh, 보드 시리얼 by-id 경로). 없으면 /dev/ttyACM0.

    USB 허브에 SO-101 보드도 꽂혀 있으면 ttyACM0이 SO-101일 수 있으니 DOBOT_PORT를 쓸 것.
    """
    return os.environ.get('DOBOT_PORT') or '/dev/ttyACM0'


class MockDobotDriver:
    def __init__(self, speed_mm_s=120.0, tick=0.05, logger=print, **_):
        self.speed = speed_mm_s
        self.tick = tick
        self.log = logger
        self.pose = [200.0, 0.0, 50.0, 0.0]
        self.tool_on = False
        self.cancel_check = lambda: False

    def connect(self):
        self.log('[dobot:mock] connected')

    def disconnect(self):
        self.log('[dobot:mock] disconnected')

    def read_pose(self):
        return tuple(self.pose)

    def move_to(self, x, y, z, r=0.0):
        start = list(self.pose)
        dist = math.dist(start[:3], (x, y, z))
        n = max(1, int(dist / self.speed / self.tick))
        for i in range(1, n + 1):
            if self.cancel_check():
                raise Cancelled('move_to')
            t = i / n
            self.pose = [s + (e - s) * t for s, e in zip(start, (x, y, z, r))]
            time.sleep(self.tick)

    def set_tool(self, on):
        self.tool_on = bool(on)
        time.sleep(0.3)


class PyDobotDriver:
    """pip install pydobot. Dobot Magician 전용.

    포트는 DOBOT_PORT 환경변수 (default_port 참고). 권한 오류가 나면
    `sudo usermod -aG dialout $USER` 후 재로그인.
    RoboDK가 같은 포트(Dobot.py 드라이버)를 잡고 있으면 연결되지 않으니 RoboDK 연결은 끊고 쓸 것.
    """

    def __init__(self, port=None, end_effector='suction', logger=print, **_):
        self.port = port or default_port()
        self.end_effector = end_effector
        self.log = logger
        self.dev = None
        self.cancel_check = lambda: False

    def connect(self):
        from pydobot import Dobot
        self.dev = Dobot(port=self.port, verbose=False)
        self.log(f'[dobot:pydobot] connected {self.port} pose={self.read_pose()}')

    def disconnect(self):
        if self.dev is not None:
            try:
                self.set_tool(False)
            finally:
                self.dev.close()
                self.dev = None

    def read_pose(self):
        p = self.dev.pose()
        return tuple(p[:4])

    def move_to(self, x, y, z, r=0.0):
        if self.cancel_check():
            raise Cancelled('move_to')
        self.dev.move_to(x, y, z, r, wait=True)

    def set_tool(self, on):
        if self.end_effector == 'gripper':
            self.dev.grip(bool(on))
        else:
            self.dev.suck(bool(on))
        time.sleep(0.5)


def make_dobot_driver(kind, **kw):
    if kind == 'mock':
        return MockDobotDriver(**kw)
    if kind == 'pydobot':
        return PyDobotDriver(**kw)
    raise ValueError(f'unknown dobot driver: {kind!r} (mock | pydobot)')
