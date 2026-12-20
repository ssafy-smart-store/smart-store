"""SO-101 드라이버: mock(하드웨어 없음) / lerobot(실물).

노드는 make_so101_driver()로 받은 객체의 아래 메서드만 쓴다.
    connect(), disconnect()
    move_joints(target: dict)   # 관절 이름 -> 목표값, 도착할 때까지 블록
    open_gripper(), close_gripper()
    read_joints() -> dict
    cancel_check                # 노드가 넣어주는 callable, True면 이동 중단

관절 이름은 LeRobot SO-101 기준:
    shoulder_pan, shoulder_lift, elbow_flex, wrist_flex, wrist_roll, gripper
단위는 LeRobot 0.6.0 기본값(use_degrees=True) 그대로: 몸체 관절은 도(deg), gripper는 0~100.
자세값은 교육장에서 so101_teach로 실제 팔에서 읽어 so101_poses.yaml에 붙여넣는다.

주의: ROS2 Humble은 Python 3.10이고 LeRobot(conda env "lerobot")은 Python 3.12라서
LeRobotSO101Driver는 ROS 노드 안에서 import되지 않는다. 실물은 so101_worker(conda env)에서만 쓴다.
"""
import time

from store_robots.motion import Cancelled

JOINTS = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll', 'gripper']


class _Base:
    def __init__(self, gripper_open=60.0, gripper_closed=5.0, logger=print):
        self.gripper_open = gripper_open
        self.gripper_closed = gripper_closed
        self.log = logger
        self.cancel_check = lambda: False

    def open_gripper(self):
        self.move_joints({'gripper': self.gripper_open})

    def close_gripper(self):
        self.move_joints({'gripper': self.gripper_closed})


class MockSO101Driver(_Base):
    """하드웨어 없이 관절값만 보간해서 '움직인 척'한다. 이동 시간은 최대 관절 변화량에 비례."""

    def __init__(self, speed=80.0, tick=0.05, **kw):
        super().__init__(**kw)
        self.speed = speed          # 단위/초
        self.tick = tick
        self.joints = {j: 0.0 for j in JOINTS}

    def connect(self):
        self.log('[so101:mock] connected')

    def disconnect(self):
        self.log('[so101:mock] disconnected')

    def read_joints(self):
        return dict(self.joints)

    def move_joints(self, target):
        start = dict(self.joints)
        delta = max((abs(v - start.get(k, 0.0)) for k, v in target.items()), default=0.0)
        n = max(1, int(delta / self.speed / self.tick))
        for i in range(1, n + 1):
            if self.cancel_check():
                raise Cancelled('move_joints')
            t = i / n
            for k, v in target.items():
                self.joints[k] = start.get(k, 0.0) + (v - start.get(k, 0.0)) * t
            time.sleep(self.tick)


class LeRobotSO101Driver(_Base):
    """LeRobot의 SO101Follower로 실물 팔을 움직인다.

    SSAFY PC의 LeRobot 0.6.0 기준 경로(lerobot.robots.so_follower)를 쓴다.
    disable_torque_on_disconnect=False: 연결을 끊어도 토크를 유지해서 팔이 처지지 않게 한다
    (중간에 lerobot-rollout에 포트를 넘겨줄 때 필요).
    """

    def __init__(self, port='/dev/ttyACM1', robot_id='my_follower_arm', speed=40.0, tick=0.02, **kw):
        super().__init__(**kw)
        self.port = port
        self.robot_id = robot_id
        self.speed = speed
        self.tick = tick
        self.robot = None

    def connect(self):
        from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig
        cfg = SO101FollowerConfig(port=self.port, id=self.robot_id, disable_torque_on_disconnect=False)
        self.robot = SO101Follower(cfg)
        # 캘리브레이션 파일이 없으면 여기서 대화형 캘리브레이션을 요구한다 -> 교육장에서 한 번 미리 실행
        self.robot.connect()
        self.log(f'[so101:lerobot] connected {self.port} id={self.robot_id}')

    def disconnect(self):
        if self.robot is not None:
            self.robot.disconnect()
            self.robot = None

    def read_joints(self):
        obs = self.robot.get_observation()
        return {j: float(obs[f'{j}.pos']) for j in JOINTS if f'{j}.pos' in obs}

    def move_joints(self, target):
        # 한 번에 큰 목표를 보내면 서보가 최고속으로 튀므로 짧은 간격으로 보간해서 보낸다.
        start = self.read_joints()
        delta = max((abs(v - start[k]) for k, v in target.items()), default=0.0)
        n = max(1, int(delta / self.speed / self.tick))
        for i in range(1, n + 1):
            if self.cancel_check():
                raise Cancelled('move_joints')   # 마지막으로 보낸 자세에서 멈춘 채 유지
            t = i / n
            action = {f'{k}.pos': start[k] + (v - start[k]) * t for k, v in target.items()}
            self.robot.send_action(action)
            time.sleep(self.tick)
        time.sleep(0.3)   # 마지막 목표 도달 대기


def make_so101_driver(kind, **kw):
    if kind == 'mock':
        return MockSO101Driver(**{k: v for k, v in kw.items() if k in ('gripper_open', 'gripper_closed', 'logger', 'speed')})
    if kind == 'lerobot':
        return LeRobotSO101Driver(**kw)
    raise ValueError(f'unknown so101 driver: {kind!r} (mock | lerobot)')
