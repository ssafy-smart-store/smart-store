"""Run Nav2 with the robot's own lidar returns removed."""

from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument, GroupAction, IncludeLaunchDescription, Shutdown)
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import EnvironmentVariable, LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node, SetRemap
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    """Share the filtered scan between Nav2 and the optional RViz window."""
    model = EnvironmentVariable('TURTLEBOT3_MODEL', default_value='waffle_pi')
    params = PathJoinSubstitution([
        FindPackageShare('turtlebot3_navigation2'), 'param', 'humble', [model, '.yaml']])
    filter_config = PathJoinSubstitution([
        FindPackageShare('store_turtlebot'), 'config', 'scan_filter.yaml'])
    bringup = PathJoinSubstitution([
        FindPackageShare('nav2_bringup'), 'launch', 'bringup_launch.py'])
    rviz_config = PathJoinSubstitution([
        FindPackageShare('nav2_bringup'), 'rviz', 'nav2_default_view.rviz'])
    use_sim_time = LaunchConfiguration('use_sim_time')

    return LaunchDescription([
        DeclareLaunchArgument('map', description='Full path to the map YAML file'),
        DeclareLaunchArgument('params_file', default_value=params),
        DeclareLaunchArgument('use_sim_time', default_value='false'),
        DeclareLaunchArgument('use_rviz', default_value='true',
                              description='Open the Humble Nav2 RViz view'),
        Node(
            package='store_turtlebot', executable='scan_pillar_filter',
            parameters=[filter_config], output='screen',
            on_exit=Shutdown(reason='Scan filter stopped')),
        GroupAction([
            SetRemap(src='/scan', dst='/scan_filtered'),
            Node(
                condition=IfCondition(LaunchConfiguration('use_rviz')),
                package='rviz2', executable='rviz2',
                arguments=['-d', rviz_config],
                parameters=[{'use_sim_time': use_sim_time}], output='screen'),
            IncludeLaunchDescription(
                PythonLaunchDescriptionSource(bringup),
                launch_arguments={
                    'map': LaunchConfiguration('map'),
                    'params_file': LaunchConfiguration('params_file'),
                    'use_sim_time': use_sim_time,
                    'use_composition': 'True',
                }.items()),
        ]),
    ])
