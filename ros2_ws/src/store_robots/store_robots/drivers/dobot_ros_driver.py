"""Dobot 드라이버: 교육장에서 쓰던 magician_ros2_control_system 스택을 그대로 호출한다.

먼저 다른 터미널에서 (Vision기반 피킹 1강과 같은 방법)
    export MAGICIAN_TOOL=suction_cup
    source ~/magician_ros2_control_system_ws/install/setup.bash
    ros2 launch dobot_bringup dobot_magician_control_system.launch.py
그다음 dobot_node를 driver:=ros 로 실행 (같은 터미널에서 위 setup.bash도 source 해야 dobot_msgs가 보임).

    이동: 액션 /PTP_action (dobot_msgs/action/PointToPoint), motion_type=1 (MOVJ_XYZ), [x, y, z, r] mm/deg
    흡착: 서비스 /dobot_suction_cup_service (dobot_msgs/srv/SuctionCupControl)
"""
import time

from rclpy.action import ActionClient
from rclpy.callback_groups import ReentrantCallbackGroup

from store_robots.motion import Cancelled, StepFailed


class DobotRosDriver:
    MOVJ_XYZ = 1

    def __init__(self, node, motion_type=1, server_wait=5.0, logger=print, **_):
        try:
            from dobot_msgs.action import PointToPoint
            from dobot_msgs.srv import SuctionCupControl
        except ImportError as e:
            raise RuntimeError('dobot_msgs가 없습니다. ~/magician_ros2_control_system_ws/install/setup.bash 를 '
                               'source 한 터미널에서 실행하세요') from e
        self.PointToPoint, self.SuctionCupControl = PointToPoint, SuctionCupControl
        self.node = node
        self.motion_type = motion_type
        self.server_wait = server_wait
        self.log = logger
        cg = ReentrantCallbackGroup()
        self.ptp = ActionClient(node, PointToPoint, 'PTP_action', callback_group=cg)
        self.suction = node.create_client(SuctionCupControl, 'dobot_suction_cup_service', callback_group=cg)
        self.cancel_check = lambda: False
        self.last_pose = None

    @staticmethod
    def _wait(fut, timeout, what):
        end = time.time() + timeout
        while not fut.done():
            if time.time() > end:
                raise StepFailed(f'Dobot {what} 응답 없음 ({timeout:.0f}s)')
            time.sleep(0.02)
        return fut.result()

    def connect(self):
        if not self.ptp.wait_for_server(timeout_sec=self.server_wait):
            raise RuntimeError('PTP_action 서버가 없습니다 (dobot_magician_control_system.launch.py 실행 확인)')
        if not self.suction.wait_for_service(timeout_sec=self.server_wait):
            raise RuntimeError('dobot_suction_cup_service가 없습니다 (MAGICIAN_TOOL=suction_cup 확인)')
        self.log('[dobot:ros] PTP_action, dobot_suction_cup_service 연결됨')

    def disconnect(self):
        pass

    def read_pose(self):
        return self.last_pose

    def move_to(self, x, y, z, r=0.0):
        if self.cancel_check():
            raise Cancelled('move_to')
        goal = self.PointToPoint.Goal()
        goal.motion_type = self.motion_type
        goal.target_pose = [float(x), float(y), float(z), float(r)]
        gh = self._wait(self.ptp.send_goal_async(goal), 5.0, 'PTP goal')
        if not gh.accepted:
            raise StepFailed(f'Dobot PTP goal 거부 {goal.target_pose} (도달 불가 위치일 수 있음)')
        res_fut = gh.get_result_async()
        cancel_sent = False
        end = time.time() + 30.0
        while not res_fut.done():
            if self.cancel_check() and not cancel_sent:
                gh.cancel_goal_async()     # PTP_server는 cancel을 받으면 팔을 멈춘다
                cancel_sent = True
            if time.time() > end:
                raise StepFailed('Dobot PTP 이동 시간 초과')
            time.sleep(0.02)
        res = res_fut.result()
        if cancel_sent:
            raise Cancelled('move_to')
        if res.status != 4:  # GoalStatus.STATUS_SUCCEEDED
            raise StepFailed(f'Dobot PTP 실패 (status={res.status}) 목표 {goal.target_pose}')
        self.last_pose = tuple(res.result.achieved_pose)

    def set_tool(self, on):
        req = self.SuctionCupControl.Request()
        req.enable_suction = bool(on)
        resp = self._wait(self.suction.call_async(req), 5.0, '흡착 서비스')
        if not resp.success:
            raise StepFailed(f'흡착 {"켜기" if on else "끄기"} 실패: {resp.message}')
