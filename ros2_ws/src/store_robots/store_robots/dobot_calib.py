"""카메라 -> Dobot 좌표 캘리브레이션 (블록을 여러 곳에 놓고 카메라 좌표와 로봇 좌표를 짝지음).

준비 (각각 다른 터미널):
    MAGICIAN_TOOL=suction_cup ros2 launch dobot_bringup dobot_magician_control_system.launch.py
    ros2 launch realsense2_camera rs_launch.py serial_no:=_242322073707 \
        camera_namespace:=dobot camera_name:=camera align_depth.enable:=true \
        rgb_camera.color_profile:=640x480x30 depth_module.depth_profile:=640x480x30
    ros2 run store_robots dobot_calib

점 하나마다:
  1) 블록을 터틀봇 상판 위 새 위치에 놓고, 팔은 카메라 시야 밖에 둔 채 Enter  -> 카메라 좌표 기록
  2) Dobot 잠금 버튼을 누른 채 석션컵 끝을 블록 윗면 가운데에 살짝 대고 Enter -> 로봇 좌표 기록
상판 네 귀퉁이 + 가운데처럼 넓게 퍼뜨려 5~6점 모은 뒤 q.
결과는 ~/.ros/store_robots/dobot_camera_calib.yaml (dobot_node가 읽음)
"""
import os

# numpy(OpenBLAS)가 작은 행렬 연산마다 코어 전부를 깨워 바쁘게 돌린다 (평면 RANSAC이 초당 1500번 →
# 2026-12-23 CPU 1600%, 카메라 컬러가 8fps로 떨어져 블록 검출 실패). numpy import 전에 1스레드로 고정.
for _v in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_v, '1')
import threading
import time

import numpy as np
import rclpy
import yaml
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from std_msgs.msg import Float64MultiArray

from store_robots import vision
from store_robots.block_locator import DEFAULT_CALIB, BlockLocator, BlockNotFound
from store_robots.dobot_node import load_dobot_cfg


class CalibNode(Node):
    def __init__(self):
        super().__init__('dobot_calib')
        self.declare_parameter('poses_file', '')
        self.declare_parameter('out', DEFAULT_CALIB)
        self.declare_parameter('camera_ns', '/dobot/camera')
        cfg, _ = load_dobot_cfg(self.get_parameter('poses_file').value)
        self.tool_offset = float(cfg['vision'].get('tool_offset_mm', 0.0))
        self.locator = BlockLocator(self, cfg['vision'], self.get_parameter('camera_ns').value)
        self.pose = None
        self.pose_time = 0.0
        self.create_subscription(Float64MultiArray, 'dobot_pose_raw', self._on_pose, 10)

    def _on_pose(self, msg):
        self.pose = [v * 1000.0 for v in msg.data[:3]]   # m -> mm
        self.pose_time = time.monotonic()

    def robot_pose(self):
        if self.pose is None or time.monotonic() - self.pose_time > 1.0:
            raise RuntimeError('dobot_pose_raw가 안 들어옵니다 (dobot_bringup 실행 확인)')
        return np.array(self.pose)


def solve_and_save(cam, rob, out, tool_offset):
    """rob: /dobot_pose_raw의 손목(플랜지) 좌표. 석션컵 끝 좌표로 바꿔서 맞춘다."""
    tip = [vision.flange_to_tip(r, tool_offset) for r in rob]
    R, t = vision.fit_rigid(cam, tip)
    res = vision.residuals_mm(R, t, cam, tip)
    rms = float(np.sqrt((res ** 2).mean()))
    print('\n점별 오차(mm):', ' '.join(f'{e:.1f}' for e in res))
    span = np.ptp(np.asarray(rob)[:, :2], axis=0)
    print(f'점 분포 범위: x {span[0]:.0f}mm, y {span[1]:.0f}mm')
    if span.min() < 60:
        print('  !! 점들이 좁게 몰려 있습니다. 이 범위 밖에서는 오차가 커지니 블록을 5~10cm씩 떨어뜨려 다시 하세요')
    print(f'RMS {rms:.1f} mm  (5mm 이하면 석션으로 충분, 크면 튀는 점을 빼고 다시)')
    out = os.path.expanduser(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    data = {
        'R': R.tolist(), 't': t.tolist(), 'rms_mm': round(rms, 2), 'tool_offset_mm': tool_offset,
        'note': 'R,t: 카메라(mm) -> 석션컵 끝(Dobot 베이스, mm). dobot_mm은 손목(플랜지) 원본 값',
        'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'points': [{'camera_mm': [round(v, 1) for v in c], 'dobot_mm': [round(v, 1) for v in r]}
                   for c, r in zip(np.asarray(cam).tolist(), np.asarray(rob).tolist())],
    }
    with open(out, 'w', encoding='utf-8') as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
    print(f'저장: {out}')


def main(args=None):
    rclpy.init(args=args)
    node = CalibNode()
    ex = MultiThreadedExecutor()
    ex.add_node(node)
    threading.Thread(target=ex.spin, daemon=True).start()

    cam, rob = [], []
    print(__doc__)
    try:
        while True:
            cmd = input(f'\n[{len(cam) + 1}번째 점] 블록 놓고 팔 치운 뒤 Enter (u=마지막 점 삭제, q=끝): ').strip()
            if cmd == 'q':
                break
            if cmd == 'u':
                if cam:
                    cam.pop(), rob.pop()
                    print(f'삭제. 현재 {len(cam)}점')
                continue
            try:
                c = node.locator.camera_point(n=10, timeout=4.0)
            except BlockNotFound as e:
                print(f'  실패: {e}')
                continue
            print('  카메라: %.1f %.1f %.1f mm' % tuple(c))
            input('  석션컵 끝을 블록 윗면 가운데에 대고 Enter: ')
            try:
                r = node.robot_pose()
            except RuntimeError as e:
                print(f'  실패: {e}')
                continue
            print('  Dobot : %.1f %.1f %.1f mm' % tuple(r))
            cam.append(c)
            rob.append(r)
            if len(cam) >= 3:
                try:
                    tip = [vision.flange_to_tip(r, node.tool_offset) for r in rob]
                    R, t = vision.fit_rigid(cam, tip)
                    res = vision.residuals_mm(R, t, cam, tip)
                    print('  지금까지 점별 오차(mm):', ' '.join(f'{e:.1f}' for e in res))
                except ValueError as e:
                    print(f'  ({e})')
        if len(cam) < 4:
            print('점이 4개 미만이라 저장하지 않습니다.')
        else:
            solve_and_save(cam, rob, node.get_parameter('out').value, node.tool_offset)
    except (KeyboardInterrupt, EOFError):
        print('\n취소')
    finally:
        ex.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
