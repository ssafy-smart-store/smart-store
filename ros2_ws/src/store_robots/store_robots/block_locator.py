"""RealSense 토픽을 구독해 블록의 카메라 3D 좌표를 구하고, 캘리브레이션으로 Dobot 좌표로 바꾼다.

카메라는 depth를 color에 정렬해서 띄워야 한다:
    ros2 launch realsense2_camera rs_launch.py serial_no:=_242322073707 \
        camera_namespace:=dobot camera_name:=camera align_depth.enable:=true \
        rgb_camera.color_profile:=640x480x30 depth_module.depth_profile:=640x480x30

검출 방식 (dobot_poses.yaml vision.detector):
    depth: 상판 평면보다 튀어나온 물체 (색 무관, 기본)
    color: HSV 색 범위
rqt_image_view에서 /dobot/block_debug 를 보면 검출 윤곽과 중심이 그려져 있다.
"""
import os
import threading
import time
from collections import deque

import numpy as np
import yaml
from rclpy.callback_groups import ReentrantCallbackGroup

from store_robots import vision

DEFAULT_CALIB = '~/.ros/store_robots/dobot_camera_calib.yaml'


class BlockNotFound(Exception):
    pass


class BlockLocator:
    def __init__(self, node, vcfg, camera_ns='/dobot/camera'):
        import message_filters
        from cv_bridge import CvBridge
        from sensor_msgs.msg import CameraInfo, Image

        self.node = node
        self.cfg = vcfg
        self.bridge = CvBridge()
        self._lock = threading.Lock()
        self._hist = deque(maxlen=30)          # (수신 시각, 카메라 점 mm 또는 None)
        self._K = None
        self._last_proc = 0.0
        self.R = self.t = None
        self.tool_offset = 0.0

        cg = ReentrantCallbackGroup()
        node.create_subscription(CameraInfo, f'{camera_ns}/aligned_depth_to_color/camera_info',
                                 self._on_info, 10, callback_group=cg)
        color = message_filters.Subscriber(node, Image, f'{camera_ns}/color/image_raw',
                                           callback_group=cg)
        depth = message_filters.Subscriber(node, Image,
                                           f'{camera_ns}/aligned_depth_to_color/image_raw',
                                           callback_group=cg)
        self._sync = message_filters.ApproximateTimeSynchronizer([color, depth], 10, 0.05)
        self._sync.registerCallback(self._on_frames)
        self.debug_pub = node.create_publisher(Image, '/dobot/block_debug', 1)

    # ---------------------------------------------------------------- 캘리브레이션
    def load_calib(self, path=None):
        path = os.path.expanduser(path or self.cfg.get('calib_file') or DEFAULT_CALIB)
        if not os.path.exists(path):
            raise FileNotFoundError(f'캘리브레이션 파일 없음: {path} (ros2 run store_robots dobot_calib 먼저)')
        with open(path, encoding='utf-8') as f:
            c = yaml.safe_load(f)
        self.R, self.t = np.array(c['R'], float), np.array(c['t'], float)
        self.tool_offset = float(c.get('tool_offset_mm', 0.0))   # 캘리브레이션 때 쓴 값과 같아야 함
        return path, c.get('rms_mm')

    # ---------------------------------------------------------------- 콜백
    def _on_info(self, msg):
        k = msg.k
        self._K = (k[0], k[4], k[2], k[5])     # fx, fy, cx, cy

    def _on_frames(self, color_msg, depth_msg):
        import cv2
        if self._K is None:
            return
        now = time.monotonic()
        if now - self._last_proc < self.cfg.get('detect_period_s', 0.1):
            return                       # 뎁스 검출은 프레임당 수십 ms라 초당 ~10회로 제한
        self._last_proc = now
        bgr = self.bridge.imgmsg_to_cv2(color_msg, 'bgr8')
        depth = self.bridge.imgmsg_to_cv2(depth_msg)          # 16UC1, mm
        c = self.cfg
        point, contour, uv, label = self._detect(bgr, depth)
        if contour is not None:
            cv2.drawContours(bgr, [contour], -1, (0, 255, 0), 2)
        if uv is not None:
            cv2.circle(bgr, (int(uv[0]), int(uv[1])), 4, (0, 0, 255), -1)
        if point is not None:
            label = 'cam %.0f %.0f %.0f mm' % tuple(point) + label
            if self.R is not None:
                r = vision.apply_rigid(self.R, self.t, point)
                r[:2] += c.get('xy_correction_mm', [0.0, 0.0])
                label += ' | tip %.0f %.0f %.0f' % tuple(r)
        cv2.putText(bgr, label, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
        roi = c.get('roi')
        if roi:
            cv2.rectangle(bgr, tuple(roi[:2]), tuple(roi[2:]), (255, 0, 0), 1)
        with self._lock:
            self._hist.append((time.monotonic(), point))
        if self.debug_pub.get_subscription_count():
            self.debug_pub.publish(self.bridge.cv2_to_imgmsg(bgr, 'bgr8'))

    def _detect(self, bgr, depth):
        """반환 (카메라 점 mm 또는 None, 윤곽, (u, v), 라벨 문자열)."""
        c = self.cfg
        if c.get('detector', 'depth') == 'color':
            found = vision.find_block(bgr, c['hsv_lo'], c['hsv_hi'], c.get('min_area', 150),
                                      c.get('roi'))
            if not found:
                return None, None, None, 'no color blob'
            u, v, blob, contour = found
            z = vision.block_depth_mm(depth, blob)
            if z is None:
                return None, contour, (u, v), 'no depth'
            return vision.deproject(u, v, z, *self._K), contour, (u, v), ''
        d = c.get('depth_detect', {})
        res, why = vision.find_object_by_height(
            depth, self._K, c.get('roi'),
            min_height=d.get('min_height_mm', 10.0), max_height=d.get('max_height_mm', 150.0),
            plane_tol=d.get('plane_tol_mm', 4.0), top_band=d.get('top_band_mm', 6.0),
            min_area=d.get('min_area', 150))
        if res is None:
            return None, None, None, why
        return res['point'], res['contour'], (res['u'], res['v']), ' h=%.0fmm' % res['height']

    # ---------------------------------------------------------------- 조회
    def camera_point(self, n=5, timeout=3.0):
        """호출 시점 이후에 들어온 프레임 n장의 검출 결과 중앙값 (카메라 mm).

        팔이 시야를 가린 채 찍힌 예전 프레임을 쓰지 않도록 호출 이후 프레임만 본다.
        """
        t0 = time.monotonic()
        end = t0 + timeout
        while time.monotonic() < end:
            with self._lock:
                fresh = [p for ts, p in self._hist if ts > t0]
            hits = [p for p in fresh if p is not None]
            if len(hits) >= n:
                pts = np.array(hits[:n])
                spread = np.ptp(pts, axis=0).max()
                if spread > self.cfg.get('max_spread_mm', 15.0):
                    raise BlockNotFound(f'검출 위치가 프레임마다 {spread:.0f}mm 흔들림 (깊이 불안정)')
                return np.median(pts, axis=0)
            time.sleep(0.03)
        if self._K is None:
            raise BlockNotFound('카메라 토픽이 안 들어옵니다 (realsense 실행, align_depth.enable:=true 확인)')
        raise BlockNotFound('블록을 찾지 못했습니다 (가려짐/HSV 범위/ROI 확인: /dobot/block_debug)')

    def tip_point(self, n=5, timeout=3.0):
        """블록 윗면 중심을 석션컵 끝 좌표(Dobot 베이스 기준, mm)로."""
        if self.R is None:
            self.load_calib()
        tip = vision.apply_rigid(self.R, self.t, self.camera_point(n, timeout))
        dx, dy = self.cfg.get('xy_correction_mm', [0.0, 0.0])
        return tip + np.array([dx, dy, 0.0])

    def robot_point(self, n=5, timeout=3.0):
        """석션컵 끝이 블록 윗면 중심에 오도록 Dobot에 보낼 좌표(손목/플랜지, mm). PTP에 그대로 쓴다."""
        tip = self.tip_point(n, timeout)
        try:
            return vision.tip_to_flange(tip, self.tool_offset)
        except ValueError as e:
            raise BlockNotFound(str(e))
