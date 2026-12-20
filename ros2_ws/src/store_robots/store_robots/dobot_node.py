"""Dobot unload 액션 서버: /dobot/unload (store_interfaces/action/UnloadItem)

    ros2 run store_robots dobot_node                                   # mock
    ros2 run store_robots dobot_node --ros-args -p driver:=ros         # 교육장 magician ROS2 스택 사용 (권장)
    ros2 run store_robots dobot_node --ros-args -p driver:=pydobot -p port:=/dev/ttyACM0   # 예비
"""
import rclpy
from rclpy.executors import MultiThreadedExecutor

from store_interfaces.action import UnloadItem
from store_robots.action_server_base import RobotActionServer
from store_robots.drivers import make_dobot_driver
from store_robots.motion import StepFailed, dobot_unload_steps


class DobotNode(RobotActionServer):
    action_type = UnloadItem
    action_name = 'dobot/unload'
    default_poses_file = 'dobot_poses.yaml'

    def __init__(self):
        super().__init__('dobot_node')

    def make_driver(self, kind, port, cfg):
        kw = dict(logger=lambda m: self.get_logger().info(m),
                  end_effector=cfg.get('end_effector', 'suction'))
        if kind == 'ros':
            from store_robots.drivers.dobot_ros_driver import DobotRosDriver
            return DobotRosDriver(self, logger=kw['logger'])
        if kind == 'pydobot':
            kw.update(port=port or '/dev/ttyACM0')
        return make_dobot_driver(kind, **kw)

    def build_steps(self, goal, fail_at):
        self.get_logger().info(
            f'unload order={goal.order_id} product={goal.product_id} {goal.source} -> {goal.destination}')
        if goal.source != 'turtlebot_tray' or goal.destination != 'conveyor':
            raise StepFailed(f'지원하지 않는 하역 경로: {goal.source} -> {goal.destination}')
        return dobot_unload_steps(self.driver, self.cfg['poses'], fail_at)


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
