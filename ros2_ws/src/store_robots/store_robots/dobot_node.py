"""Dobot unload 액션 서버: /dobot/unload (store_interfaces/action/UnloadItem)

    ros2 run store_robots dobot_node                                   # mock
    ros2 run store_robots dobot_node --ros-args -p driver:=ros         # 교육장 magician ROS2 스택 사용 (권장)
    ros2 run store_robots dobot_node --ros-args -p driver:=pydobot   # 예비 (포트: port 파라미터 또는 $DOBOT_PORT)

카메라로 블록 위치 찾기 (tray 고정 자세 대신):
    ros2 run store_robots dobot_node --ros-args -p driver:=ros -p use_vision:=true
    (realsense align_depth 실행 + dobot_calib 으로 캘리브레이션 파일이 있어야 함)
"""
import os

# numpy(OpenBLAS)가 작은 행렬 연산마다 코어 전부를 깨워 바쁘게 돌린다 (평면 RANSAC이 초당 1500번 →
# 2026-12-23 CPU 1600%, 카메라 컬러가 8fps로 떨어져 블록 검출 실패). numpy import 전에 1스레드로 고정.
for _v in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_v, '1')

import rclpy
import yaml
from ament_index_python.packages import get_package_share_directory
from rclpy.executors import MultiThreadedExecutor

from store_interfaces.action import UnloadItem
from store_robots.action_server_base import RobotActionServer
from store_robots.drivers import make_dobot_driver
from store_robots.motion import StepFailed, dobot_unload_steps


def load_dobot_cfg(path=''):
    if not path:
        path = os.path.join(get_package_share_directory('store_robots'), 'config', 'dobot_poses.yaml')
    with open(path, encoding='utf-8') as f:
        return yaml.safe_load(f), path


class DobotNode(RobotActionServer):
    action_type = UnloadItem
    action_name = 'dobot/unload'
    default_poses_file = 'dobot_poses.yaml'

    def __init__(self):
        super().__init__('dobot_node')
        self.declare_parameter('use_vision', False)
        self.declare_parameter('camera_ns', '/dobot/camera')
        self.locator = None
        if self.get_parameter('use_vision').value:
            from store_robots.block_locator import BlockLocator
            self.locator = BlockLocator(self, self.cfg['vision'], self.get_parameter('camera_ns').value)
            path, rms = self.locator.load_calib()
            self.get_logger().info(f'vision on: calib={path} (rms {rms} mm)')

    def make_driver(self, kind, port, cfg):
        kw = dict(logger=lambda m: self.get_logger().info(m),
                  end_effector=cfg.get('end_effector', 'suction'))
        if kind == 'ros':
            from store_robots.drivers.dobot_ros_driver import DobotRosDriver
            return DobotRosDriver(self, logger=kw['logger'])
        if kind == 'pydobot':
            kw.update(port=port or None)       # 비어 있으면 $DOBOT_PORT
        return make_dobot_driver(kind, **kw)

    def _locate(self):
        from store_robots.block_locator import BlockNotFound
        try:
            p = self.locator.robot_point()
        except BlockNotFound as e:
            raise StepFailed(str(e))
        self.get_logger().info('block -> dobot target (flange) (%.1f, %.1f, %.1f) mm' % tuple(p))
        return p

    def build_steps(self, goal, fail_at):
        self.get_logger().info(
            f'unload order={goal.order_id} product={goal.product_id} {goal.source} -> {goal.destination}')
        if goal.source != 'turtlebot_tray' or goal.destination != 'conveyor':
            raise StepFailed(f'지원하지 않는 하역 경로: {goal.source} -> {goal.destination}')
        if self.locator is None:
            return dobot_unload_steps(self.driver, self.cfg['poses'], fail_at)
        v = self.cfg['vision']
        return dobot_unload_steps(self.driver, self.cfg['poses'], fail_at, locate=self._locate,
                                  approach_dz=v.get('approach_dz', 40.0),
                                  press_dz=v.get('press_dz', 2.0), bounds=v.get('bounds'))


def main(args=None):
    rclpy.init(args=args)
    node = DobotNode()
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
