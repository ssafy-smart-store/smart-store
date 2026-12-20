"""SO-101 / Dobot 액션 서버 공통 부분.

- 한 번에 goal 하나만 받는다 (로봇이 하나뿐이므로 실행 중이면 새 goal은 reject).
- cancel 요청이 오면 드라이버 이동 도중 또는 다음 단계 시작 전에 멈추고 canceled로 끝낸다.
- 파라미터 force_fail_once에 stage 이름을 넣으면 다음 goal 한 번만 그 단계에서 실패한다 (발표 시연용).
    ros2 param set /so101_node force_fail_once grasp
    ros2 param set /dobot_node force_fail_once grip_on
"""
import os
import threading

import yaml
from ament_index_python.packages import get_package_share_directory
from rclpy.action import ActionServer, CancelResponse, GoalResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.node import Node
from rclpy.parameter import Parameter

from store_robots.motion import Cancelled, StepFailed, run_steps


class RobotActionServer(Node):
    action_type = None
    action_name = ''
    default_poses_file = ''

    def __init__(self, node_name):
        super().__init__(node_name)
        self.declare_parameter('driver', 'mock')
        self.declare_parameter('port', '')
        self.declare_parameter('poses_file', '')
        self.declare_parameter('force_fail_once', '')

        self._lock = threading.Lock()
        self._busy = False

        self.cfg = self._load_poses()
        self.driver = self.make_driver(self.get_parameter('driver').value,
                                       self.get_parameter('port').value, self.cfg)
        self.driver.connect()

        self._server = ActionServer(
            self, self.action_type, self.action_name,
            execute_callback=self._execute,
            goal_callback=self._on_goal,
            cancel_callback=lambda _gh: CancelResponse.ACCEPT,
            callback_group=ReentrantCallbackGroup())
        self.get_logger().info(
            f'{self.action_name} ready (driver={self.get_parameter("driver").value}, '
            f'poses={self._poses_path})')

    # ---- 하위 클래스가 구현 ----
    def make_driver(self, kind, port, cfg):
        raise NotImplementedError

    def build_steps(self, goal, fail_at):
        raise NotImplementedError

    # ---- 공통 ----
    def _load_poses(self):
        path = self.get_parameter('poses_file').value
        if not path:
            path = os.path.join(get_package_share_directory('store_robots'), 'config',
                                self.default_poses_file)
        self._poses_path = path
        with open(path, encoding='utf-8') as f:
            return yaml.safe_load(f)

    def _on_goal(self, goal):
        with self._lock:
            if self._busy:
                self.get_logger().warn('busy -> goal rejected')
                return GoalResponse.REJECT
            self._busy = True
        return GoalResponse.ACCEPT

    def _execute(self, gh):
        goal = gh.request
        result = self.action_type.Result()
        fail_at = self.get_parameter('force_fail_once').value or None
        if fail_at:
            self.set_parameters([Parameter('force_fail_once', value='')])

        fb = self.action_type.Feedback()

        def on_feedback(stage, progress):
            fb.stage, fb.progress = stage, float(progress)
            gh.publish_feedback(fb)
            self.get_logger().info(f'[{goal.command_id[:8]}] {stage} ({progress:.0%})')

        cancelled = lambda: gh.is_cancel_requested  # noqa: E731
        self.driver.cancel_check = cancelled
        try:
            run_steps(self.build_steps(goal, fail_at), cancelled, on_feedback)
        except Cancelled as e:
            gh.canceled()
            result.success, result.message = False, f'정지됨 ({e})'
            self.get_logger().warn(result.message)
            return result
        except StepFailed as e:
            gh.abort()
            result.success, result.message = False, str(e)
            self.get_logger().error(result.message)
            return result
        except Exception as e:  # 드라이버 통신 오류 등
            gh.abort()
            result.success, result.message = False, f'{type(e).__name__}: {e}'
            self.get_logger().error(result.message)
            return result
        finally:
            self.driver.cancel_check = lambda: False
            with self._lock:
                self._busy = False

        gh.succeed()
        result.success, result.message = True, 'ok'
        return result

    def destroy_node(self):
        try:
            self.driver.disconnect()
        finally:
            super().destroy_node()
