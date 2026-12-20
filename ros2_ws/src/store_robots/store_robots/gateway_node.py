"""Back HTTP <-> ROS2 액션 Gateway 노드.

    ros2 run store_robots gateway_node --ros-args \
        -p token:=<Back .env의 GATEWAY_TOKEN> -p back_url:=http://127.0.0.1:3000

so101/pick   -> /so101/pick   (PickItem)
dobot/unload -> /dobot/unload (UnloadItem)
sim_robots에 적힌 로봇(기본: turtlebot3, conveyor)은 sim_delay초 뒤 완료로 대신 보고한다.
TurtleBot3·컨베이어 담당이 액션을 만들면 여기 executors에 RosActionExecutor를 추가하면 된다.
"""
import threading

import rclpy
from action_msgs.msg import GoalStatus
from rclpy.executors import MultiThreadedExecutor
from rclpy.action import ActionClient
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.node import Node

from store_interfaces.action import PickItem, UnloadItem
from store_robots.gateway_core import (CommandError, EventReporter, ExecutorUnavailable,
                                       GatewayCore, SimExecutor, make_http_server)


def _base_goal(goal, cmd):
    p = cmd['params']
    goal.command_id = str(cmd['command_id'])
    goal.order_id = int(cmd['order_id'])
    goal.product_id = int(p.get('product_id', 0))
    goal.marker_id = int(p.get('marker_id', -1))
    return goal


def pick_goal(cmd):
    slot = (cmd['params'].get('pickup_position') or {}).get('slot')
    if not slot:
        raise CommandError('pick: params.pickup_position.slot 없음')
    g = _base_goal(PickItem.Goal(), cmd)
    g.slot = str(slot)
    return g


def unload_goal(cmd):
    g = _base_goal(UnloadItem.Goal(), cmd)
    g.source = str(cmd['params'].get('source', 'turtlebot_tray'))
    g.destination = str(cmd['params'].get('destination', 'conveyor'))
    return g


class RosActionExecutor:
    """명령 하나 -> ROS2 액션 goal 하나. 결과 상태를 Back 이벤트 상태로 바꾼다."""

    def __init__(self, node, action_type, action_name, builders, server_wait=1.0):
        self.node = node
        self.name = action_name
        self.builders = builders          # command 이름 -> goal 생성 함수
        self.server_wait = server_wait
        self.client = ActionClient(node, action_type, action_name,
                                   callback_group=ReentrantCallbackGroup())
        self.lock = threading.Lock()

    def start(self, job, done):
        build = self.builders.get(job.command)
        if build is None:
            raise CommandError(f'{job.robot}: 지원하지 않는 명령 {job.command}')
        goal = build(job.cmd)
        if not self.client.wait_for_server(timeout_sec=self.server_wait):
            raise ExecutorUnavailable(f'{self.name} 액션 서버가 없습니다 (노드 실행 확인)')

        def on_goal(fut):
            gh = fut.result()
            if not gh.accepted:
                done('FAILED', {}, f'{self.name}: goal 거부 (로봇 사용 중)')
                return
            with self.lock:
                job.handle = gh
                stop_now = job.stop_requested
            if stop_now:
                gh.cancel_goal_async()
            gh.get_result_async().add_done_callback(on_result)

        def on_result(fut):
            res = fut.result()
            msg = getattr(res.result, 'message', '')
            if res.status == GoalStatus.STATUS_SUCCEEDED:
                done('COMPLETED', {}, None)
            elif res.status == GoalStatus.STATUS_CANCELED:
                done('STOPPED', {}, None)
            else:
                done('FAILED', {}, msg or f'{self.name} 실패 (status={res.status})')

        self.client.send_goal_async(goal).add_done_callback(on_goal)

    def cancel(self, job):
        with self.lock:
            gh = job.handle
        if gh is not None:
            gh.cancel_goal_async()
        # goal 응답 전이면 on_goal에서 stop_requested를 보고 취소한다.


class GatewayNode(Node):
    def __init__(self):
        super().__init__('store_gateway')
        self.declare_parameter('back_url', 'http://127.0.0.1:3000')
        self.declare_parameter('token', '')
        self.declare_parameter('host', '127.0.0.1')
        self.declare_parameter('port', 8000)
        self.declare_parameter('sim_robots', ['turtlebot3', 'conveyor'])
        self.declare_parameter('sim_delay', 3.0)

        g = lambda n: self.get_parameter(n).value  # noqa: E731
        log = lambda m: self.get_logger().info(m)  # noqa: E731

        sim = SimExecutor(float(g('sim_delay')))
        executors = {
            'so101': RosActionExecutor(self, PickItem, 'so101/pick', {'pick': pick_goal}),
            'dobot': RosActionExecutor(self, UnloadItem, 'dobot/unload', {'unload': unload_goal}),
        }
        for robot in g('sim_robots'):
            executors[robot] = sim

        self.core = GatewayCore(g('token'), executors, EventReporter(g('back_url'), g('token'), log), log)
        self.http = make_http_server(self.core, g('host'), int(g('port')))
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        log(f'gateway http://{g("host")}:{g("port")} -> Back {g("back_url")} '
            f'(ROS: so101, dobot / sim: {", ".join(g("sim_robots"))})')

    def destroy_node(self):
        self.http.shutdown()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = GatewayNode()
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
