"""Share the latest local and TurtleBot camera frames over HTTP."""

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from http.client import HTTPException, parse_headers
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import signal
from threading import Condition, Event, Thread
from time import monotonic
from urllib.request import ProxyHandler, build_opener

import cv2
import numpy as np
import pyrealsense2 as rs


MAX_JPEG_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True)
class Frame:
    rgb: bytes
    distance_m: float | None
    captured_at: str
    captured_tick: float


def jpeg(image):
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 75])
    if not ok:
        raise RuntimeError("Could not encode a camera frame")
    return encoded.tobytes()


class Camera:
    def __init__(self):
        self.changed = Condition()
        self.stopping = Event()
        self.latest = None

    def publish(self, frame):
        with self.changed:
            self.latest = frame
            self.changed.notify_all()

    def current_frame(self):
        with self.changed:
            frame = self.latest
            return frame if frame and monotonic() - frame.captured_tick < 2 else None

    def next_frame(self, previous):
        with self.changed:
            self.changed.wait_for(
                lambda: self.stopping.is_set() or self.latest is not previous, timeout=2
            )
            frame = self.current_frame()
            if self.stopping.is_set() or frame is previous:
                return None
            return frame


class RealSenseCamera(Camera):
    def __init__(self, serial, *, depth_enabled=True):
        super().__init__()
        self.serial = serial
        self.depth_enabled = depth_enabled

    def capture(self):
        config = rs.config()
        if self.serial:
            config.enable_device(self.serial)
        config.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 30)
        if self.depth_enabled:
            config.enable_stream(rs.stream.depth, 640, 480, rs.format.z16, 30)
        while not self.stopping.is_set():
            pipeline = rs.pipeline()
            try:
                profile = pipeline.start(config)
                try:
                    serial = profile.get_device().get_info(rs.camera_info.serial_number)
                    logging.info("Streaming RealSense %s", serial)
                    self.read_frames(pipeline)
                finally:
                    self.publish(None)
                    pipeline.stop()
            except (RuntimeError, cv2.error) as error:
                logging.warning("RealSense unavailable: %s", error)
                self.stopping.wait(2)

    def read_frames(self, pipeline):
        last_sent = 0
        last_pair = monotonic()
        while not self.stopping.is_set():
            frames = pipeline.wait_for_frames(2000)
            color = frames.get_color_frame()
            depth = frames.get_depth_frame() if self.depth_enabled else None
            now = monotonic()
            if not color or (self.depth_enabled and not depth):
                if now - last_pair >= 2:
                    raise RuntimeError("Missing RGB or depth frames")
                continue
            last_pair = now
            if now - last_sent < 1 / 15:
                continue
            last_sent = now
            distance = depth.get_distance(depth.get_width() // 2, depth.get_height() // 2) if depth else 0
            self.publish(Frame(
                rgb=jpeg(np.asanyarray(color.get_data())),
                distance_m=round(distance, 3) if distance > 0 else None,
                captured_at=datetime.now(timezone.utc).isoformat(),
                captured_tick=now,
            ))


class UsbCamera(Camera):
    def __init__(self, device):
        super().__init__()
        self.device = device

    def capture(self):
        while not self.stopping.is_set():
            video = cv2.VideoCapture()
            try:
                if not video.open(self.device, cv2.CAP_V4L2):
                    raise RuntimeError("Could not open the video device")
                video.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                video.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                video.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                logging.info("Streaming SO-ARM USB camera %s", self.device)
                self.read_frames(video)
            except (RuntimeError, cv2.error) as error:
                logging.warning("SO-ARM camera unavailable: %s", error)
            finally:
                self.publish(None)
                video.release()
            self.stopping.wait(2)

    def read_frames(self, video):
        last_sent = 0
        while not self.stopping.is_set():
            ok, color = video.read()
            if not ok:
                raise RuntimeError("Could not read a video frame")
            now = monotonic()
            if now - last_sent < 1 / 15:
                continue
            last_sent = now
            self.publish(Frame(
                rgb=jpeg(color),
                distance_m=None,
                captured_at=datetime.now(timezone.utc).isoformat(),
                captured_tick=now,
            ))


class MjpegCamera(Camera):
    def __init__(self, url):
        super().__init__()
        self.url = url

    def capture(self):
        opener = build_opener(ProxyHandler({}))
        reported_failure = False
        while not self.stopping.is_set():
            try:
                with opener.open(self.url, timeout=3) as response:
                    self.read_frames(response)
            except (OSError, HTTPException, ValueError) as error:
                if not self.stopping.is_set() and (not reported_failure or self.latest is not None):
                    logging.warning("TurtleBot camera unavailable: %s", error)
                    reported_failure = True
            finally:
                self.publish(None)
            self.stopping.wait(2)

    def read_frames(self, response):
        boundary = response.headers.get_param("boundary")
        if response.headers.get_content_type() != "multipart/x-mixed-replace" or not boundary:
            raise ValueError("TurtleBot response is not an MJPEG stream")
        marker = b"--" + boundary.encode("ascii")
        while not self.stopping.is_set():
            line = response.readline(256)
            if line == b"\r\n":
                line = response.readline(256)
            if line.rstrip(b"\r\n") != marker:
                raise ValueError("TurtleBot MJPEG stream ended or has an invalid boundary")
            headers = parse_headers(response)
            length = int(headers.get("Content-Length", "0"))
            if headers.get_content_type() != "image/jpeg" or not 0 < length <= MAX_JPEG_BYTES:
                raise ValueError("TurtleBot MJPEG stream has an invalid JPEG header")
            image = response.read(length)
            if len(image) != length or not image.startswith(b"\xff\xd8") or not image.endswith(b"\xff\xd9"):
                raise ValueError("TurtleBot MJPEG stream has an incomplete JPEG frame")
            if self.latest is None:
                logging.info("Receiving TurtleBot camera frames")
            self.publish(Frame(
                rgb=image,
                distance_m=None,
                captured_at=datetime.now(timezone.utc).isoformat(),
                captured_tick=monotonic(),
            ))


class CameraHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def do_GET(self):
        first, separator, rest = self.path[1:].partition("/")
        source = first if separator else "realsense"
        path = "/" + rest if separator else self.path
        camera = self.server.cameras.get(source)
        frame = camera.current_frame() if camera else None
        try:
            if path == "/status":
                self.send_json(200, {
                    "enabled": camera is not None,
                    "connected": frame is not None,
                    "captured_at": frame.captured_at if frame else None,
                })
            elif path == "/distance" and source == "realsense":
                self.send_json(200, {
                    "captured_at": frame.captured_at if frame else None,
                    "distance_m": frame.distance_m if frame else None,
                })
            elif path == "/rgb.mjpg":
                if frame is None:
                    self.send_json(503, {"error": "카메라 프레임을 받을 수 없습니다."})
                else:
                    self.send_video(camera, frame)
            else:
                self.send_json(404, {"error": "카메라 주소를 찾을 수 없습니다."})
        except (ConnectionError, TimeoutError):
            pass

    def send_json(self, status, data):
        payload = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def send_video(self, camera, frame):
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        while frame is not None:
            image = frame.rgb
            self.wfile.write(
                f"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: {len(image)}\r\n\r\n".encode()
            )
            self.wfile.write(image)
            self.wfile.write(b"\r\n")
            frame = camera.next_frame(frame)
        self.wfile.write(b"--frame--\r\n")

    def log_message(self, *_args):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--serial", help="Open the RealSense camera with this serial number")
    parser.add_argument("--dobot", action="store_true", help="Serve only the Dobot RGB camera")
    args = parser.parse_args()
    settings_path = Path(__file__).with_name(".env.json")
    settings = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path.is_file() else {}
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if args.dobot:
        serial = args.serial or settings.get("dobot_serial")
        if not serial:
            parser.error("--dobot requires dobot_serial in .env.json or --serial")
        cameras = {"dobot": RealSenseCamera(serial, depth_enabled=False)}
    else:
        cameras = {"realsense": RealSenseCamera(args.serial or settings.get("serial"))}
        if device := settings.get("so101_device"):
            cameras["so101"] = UsbCamera(device)
        if turtlebot_url := settings.get("turtlebot_url"):
            cameras["turtlebot3"] = MjpegCamera(turtlebot_url)
    stopping = Event()
    with ThreadingHTTPServer(("127.0.0.1", args.port), CameraHandler) as server:
        server.cameras = cameras
        server.timeout = 0.5
        for stop_signal in (signal.SIGINT, signal.SIGTERM):
            signal.signal(stop_signal, lambda *_: stopping.set())
        capture_threads = [Thread(target=camera.capture) for camera in cameras.values()]
        for thread in capture_threads:
            thread.start()
        logging.info("Camera service at http://127.0.0.1:%s", server.server_port)
        try:
            while not stopping.is_set():
                server.handle_request()
        finally:
            for camera in cameras.values():
                camera.stopping.set()
                camera.publish(None)
            for thread in capture_threads:
                thread.join()


if __name__ == "__main__":
    main()
