"""SO-101 pick 액션 서버: /so101/pick (store_interfaces/action/PickItem)

    ros2 run store_robots so101_node                                   # mock (팔 없이 teach 시퀀스 흉내)
    ros2 run store_robots so101_node --ros-args -p driver:=worker      # 실물: so101_worker에 위임

driver:=worker 일 때 실제 동작(ArUco 칸 찾기 -> 칸 위 이동 -> ACT -> 홈)은
conda env "lerobot"에서 도는 so101_worker가 한다 (Humble Python 3.10 / LeRobot Python 3.12 분리).
"""
import rclpy
from rclpy.executors import MultiThreadedExecutor

from store_interfaces.action import PickItem
from store_robots.action_server_base import RobotActionServer
from store_robots.drivers import make_so101_driver
from store_robots.drivers.so101_worker_client import So101WorkerClient
from store_robots.motion import StepFailed, so101_pick_steps


class So101Node(RobotActionServer):
    action_type = PickItem
    action_name = 'so101/pick'
    default_poses_file = 'so101_poses.yaml'

    def __init__(self):
        super().__init__('so101_node')

    def make_driver(self, kind, port, cfg):
        self.declare_parameter('worker_url', 'http://127.0.0.1:8100')
        log = lambda m: self.get_logger().info(m)  # noqa: E731
        if kind == 'worker':
            return So101WorkerClient(self.get_parameter('worker_url').value, logger=log)
        if kind != 'mock':
            raise ValueError('so101_node driver는 mock | worker (실물 LeRobot은 so101_worker에서 실행)')
        return make_so101_driver('mock', gripper_open=float(cfg.get('gripper_open', 60.0)),
                                 gripper_closed=float(cfg.get('gripper_closed', 5.0)), logger=log)

    def build_steps(self, goal, fail_at):
        self.get_logger().info(
            f'pick order={goal.order_id} product={goal.product_id} marker={goal.marker_id} slot={goal.slot}')
        if isinstance(self.driver, So101WorkerClient):
            if fail_at:
                raise StepFailed(f'SO-101 강제 실패 ({fail_at})')
            return [('worker_pick', lambda: self.driver.pick(
                goal.command_id, goal.marker_id, goal.slot,
                on_stage=lambda s: self.get_logger().info(f'  worker stage: {s}')))]
        return so101_pick_steps(self.driver, self.cfg['poses'], fail_at)   # slot은 쓰지 않음 (늘 같은 자리)


def main(args=None):
    rclpy.init(args=args)
    node = So101Node()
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
