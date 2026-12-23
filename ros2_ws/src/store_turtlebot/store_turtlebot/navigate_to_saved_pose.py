"""Send one saved map pose to the active Nav2 action server."""

import argparse
import math
from pathlib import Path
import sys

from action_msgs.msg import GoalStatus
from ament_index_python.packages import get_package_share_path
from nav2_msgs.action import NavigateToPose
import rclpy
from rclpy.action import ActionClient
from rclpy.signals import SignalHandlerOptions
from rclpy.utilities import remove_ros_args
import yaml


def load_pose(path, name):
    """Read one planar pose in meters and radians."""
    try:
        poses = yaml.safe_load(path.read_text(encoding='utf-8'))
        pose = poses[name]
        coordinates = tuple(pose[key] for key in ('x', 'y', 'yaw'))
        if any(type(value) not in (int, float) for value in coordinates):
            raise ValueError('x, y, yaw must be numbers')
        if not all(math.isfinite(value) for value in coordinates):
            raise ValueError('x, y, yaw must be finite')
    except (KeyError, TypeError, ValueError, OverflowError,
            yaml.YAMLError) as error:
        raise ValueError(f'{path}: invalid {name} pose ({error})') from error
    return coordinates


def wait_for_action(node, future):
    """Return the action response while allowing Python to handle Ctrl+C."""
    while not future.done():
        rclpy.spin_once(node, timeout_sec=0.2)
    return future.result()


def navigate(node, coordinates):
    """Wait for Nav2, send the goal, and report its result."""
    client = ActionClient(node, NavigateToPose, 'navigate_to_pose')
    if not client.wait_for_server(timeout_sec=10.0):
        node.get_logger().error('Nav2 unavailable. Check Nav2 and AMCL.')
        return 1

    x, y, yaw = coordinates
    goal = NavigateToPose.Goal()
    goal.pose.header.frame_id = 'map'
    goal.pose.header.stamp = node.get_clock().now().to_msg()
    goal.pose.pose.position.x = float(x)
    goal.pose.pose.position.y = float(y)
    goal.pose.pose.orientation.z = math.sin(yaw / 2)
    goal.pose.pose.orientation.w = math.cos(yaw / 2)

    goal_response = client.send_goal_async(goal)
    try:
        handle = wait_for_action(node, goal_response)
        if not handle.accepted:
            node.get_logger().error('Nav2 rejected the goal.')
            return 1

        node.get_logger().info('Goal accepted. Press Ctrl+C to cancel.')
        result = wait_for_action(node, handle.get_result_async())
        status = result.status
        if status == GoalStatus.STATUS_SUCCEEDED:
            node.get_logger().info('Goal reached.')
            return 0
        if status == GoalStatus.STATUS_CANCELED:
            node.get_logger().warning('Goal canceled.')
        else:
            node.get_logger().error(f'Navigation failed (status {status}).')
        return 1
    except KeyboardInterrupt:
        rclpy.spin_until_future_complete(node, goal_response, timeout_sec=3.0)
        if not goal_response.done():
            node.get_logger().warning('No goal response. Check the robot.')
            return 130
        handle = goal_response.result()
        if not handle.accepted:
            return 130
        cancel = handle.cancel_goal_async()
        rclpy.spin_until_future_complete(node, cancel, timeout_sec=3.0)
        if cancel.done() and cancel.result().goals_canceling:
            node.get_logger().info('Nav2 accepted the cancellation request.')
        else:
            node.get_logger().warning('Cancel unconfirmed. Check the robot.')
        return 130


def main():
    """Load a saved goal and optionally print it without starting ROS."""
    ros_args = sys.argv
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', choices=('home', 'destination'))
    parser.add_argument('--poses-file', type=Path, help='Custom pose YAML')
    parser.add_argument('--dry-run', action='store_true', help='Preview goal')
    args = parser.parse_args(remove_ros_args(ros_args)[1:])
    path = args.poses_file
    if path is None:
        share = get_package_share_path('store_turtlebot')
        path = share / 'config' / 'navigation_poses.yaml'
    try:
        coordinates = load_pose(path.expanduser(), args.target)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    x, y, yaw = coordinates
    print(f'{args.target} (map) x={x:.6f}, y={y:.6f}, yaw={yaw:.6f} rad',
          flush=True)
    if args.dry_run:
        return 0

    rclpy.init(args=ros_args, signal_handler_options=SignalHandlerOptions.NO)
    node = rclpy.create_node('navigate_to_saved_pose')
    try:
        return navigate(node, coordinates)
    except KeyboardInterrupt:
        return 130
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
