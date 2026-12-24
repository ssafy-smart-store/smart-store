"""Run Nav2 with the robot's own lidar returns removed."""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, GroupAction, IncludeLaunchDescription, Shutdown
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import EnvironmentVariable, LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node, SetRemap
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    """Keep the raw scan available to the filter and remap only Nav2 consumers."""
    model = EnvironmentVariable('TURTLEBOT3_MODEL', default_value='waffle_pi')
    params = PathJoinSubstitution([
        FindPackageShare('turtlebot3_navigation2'), 'param', 'humble', [model, '.yaml']])
    filter_config = PathJoinSubstitution([
        FindPackageShare('store_turtlebot'), 'config', 'scan_filter.yaml'])
    bringup = PathJoinSubstitution([
        FindPackageShare('nav2_bringup'), 'launch', 'bringup_launch.py'])

    return LaunchDescription([
        DeclareLaunchArgument('map', description='Full path to the map YAML file'),
        DeclareLaunchArgument('params_file', default_value=params),
        DeclareLaunchArgument('use_sim_time', default_value='false'),
        Node(
            package='store_turtlebot', executable='scan_pillar_filter',
            parameters=[filter_config], output='screen',
            on_exit=Shutdown(reason='Scan filter stopped')),
        GroupAction([
            SetRemap(src='/scan', dst='/scan_filtered'),
            IncludeLaunchDescription(
                PythonLaunchDescriptionSource(bringup),
                launch_arguments={
                    'map': LaunchConfiguration('map'),
                    'params_file': LaunchConfiguration('params_file'),
                    'use_sim_time': LaunchConfiguration('use_sim_time'),
                    'use_composition': 'True',
                }.items()),
        ]),
    ])
