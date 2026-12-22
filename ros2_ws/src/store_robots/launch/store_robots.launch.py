"""SO-101 + Dobot 액션 서버 + Gateway 한 번에 실행.

하드웨어 없음 (기본):
    ros2 launch store_robots store_robots.launch.py token:=dev-token
교육장 실물:
    # 터미널 A (conda env lerobot): python -m store_robots.so101_worker
    # 터미널 B: MAGICIAN_TOOL=suction_cup ros2 launch dobot_bringup dobot_magician_control_system.launch.py
    ros2 launch store_robots store_robots.launch.py token:=dev-token so101_driver:=worker dobot_driver:=ros
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration as LC
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def S(name):
    # 숫자처럼 생긴 토큰/포트 문자열이 int로 바뀌지 않게 문자열로 고정
    return ParameterValue(LC(name), value_type=str)


def generate_launch_description():
    args = [
        DeclareLaunchArgument('token', default_value=''),
        DeclareLaunchArgument('back_url', default_value='http://127.0.0.1:3000'),
        DeclareLaunchArgument('gateway_host', default_value='127.0.0.1'),
        DeclareLaunchArgument('so101_driver', default_value='mock', description='mock | worker'),
        DeclareLaunchArgument('so101_worker_url', default_value='http://127.0.0.1:8100'),
        DeclareLaunchArgument('dobot_driver', default_value='mock', description='mock | ros | pydobot'),
        DeclareLaunchArgument('dobot_port', default_value='',
                              description='pydobot 전용. 비우면 $DOBOT_PORT (act/env.sh)'),
        DeclareLaunchArgument('dobot_vision', default_value='false',
                              description='true: 블록 위치를 RealSense로 찾음 (dobot_calib 필요)'),
        DeclareLaunchArgument('sim_delay', default_value='3.0'),
    ]
    return LaunchDescription(args + [
        Node(package='store_robots', executable='so101_node', name='so101_node', output='screen',
             parameters=[{'driver': S('so101_driver'), 'worker_url': S('so101_worker_url')}]),
        Node(package='store_robots', executable='dobot_node', name='dobot_node', output='screen',
             parameters=[{'driver': S('dobot_driver'), 'port': S('dobot_port'),
                          'use_vision': ParameterValue(LC('dobot_vision'), value_type=bool)}]),
        Node(package='store_robots', executable='gateway_node', name='store_gateway', output='screen',
             parameters=[{'token': S('token'), 'back_url': S('back_url'),
                          'host': S('gateway_host'),
                          'sim_delay': ParameterValue(LC('sim_delay'), value_type=float)}]),
    ])
