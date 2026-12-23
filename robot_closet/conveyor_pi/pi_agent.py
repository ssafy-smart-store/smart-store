"""Pi-side camera and bounded, locally confirmed conveyor tests over SSH stdio."""
import argparse
import base64
import glob
import io
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from contextlib import contextmanager, nullcontext

EN, DIR, STEP, START, STOP = 22, 17, 27, 23, 24
LEASE = 0.8
MONITOR_SIZE = (512, 384)
MONITOR_INTERVAL = .25


class Pins:
    def __enter__(self):
        import gpiod
        from gpiod.line import Bias, Direction, Value

        self.high, self.low = Value.ACTIVE, Value.INACTIVE
        self.io = gpiod.request_lines("/dev/gpiochip0", consumer="smart-store-belt", config={
            EN: gpiod.LineSettings(direction=Direction.OUTPUT, output_value=self.high),
            (DIR, STEP): gpiod.LineSettings(direction=Direction.OUTPUT, output_value=self.low),
            (START, STOP): gpiod.LineSettings(direction=Direction.INPUT, bias=Bias.PULL_UP),
        })
        return self

    def buttons(self):
        return tuple(v == self.low for v in self.io.get_values([START, STOP]))

    def enable(self):
        self.io.set_value(EN, self.low)

    def step(self, on):
        self.io.set_value(STEP, self.high if on else self.low)

    def disable(self):
        try:
            self.io.set_value(EN, self.high)
        finally:
            self.step(False)

    def __exit__(self, *_):
        try:
            self.disable()
        finally:
            self.io.release()


class Belt:
    def __init__(self, pins):
        self.pins = pins
        self.state = "idle" if pins else "monitor"
        self.count = self.target = 0
        self.ack = self.last_frame = float("-inf")
        self.job = 0
        self.trial_id = 0
        self.expected = None
        self.lock = threading.Lock()
        self.phase_since = None
        self.level = False

    def fresh(self, now):
        return 0 <= now - self.ack < LEASE and 0 <= now - self.last_frame < LEASE

    def halt(self, state):
        if self.pins:
            self.pins.disable()
        self.state = state
        self.level = False

    def command(self, msg, now):
        with self.lock:
            if msg["op"] == "stop":
                self.job = max(self.job, msg["job"])
                if self.pins:
                    self.halt("stopped")
                return
            stamp = msg["stamp"]
            if self.ack <= stamp <= self.last_frame and 0 <= now - stamp < LEASE:
                self.ack = stamp
            if msg["op"] == "ack":
                return
            if msg["op"] != "arm" or not self.pins or msg["job"] <= self.job:
                return
            if self.state in ("release","armed","running"):
                self.halt("stopped")
                return
            self.job = msg["job"]
            self.trial_id = self.job
            self.expected = msg.get("expected")
            self.count = 0
            self.target = msg["pulses"]
            if self.target not in (20, 200) or not self.fresh(now) or stamp != self.ack:
                self.halt("rejected")
                return
            self.state = "release"
            self.phase_since = None
            self.deadline = now + 15

    def tick(self, now):
        with self.lock:
            if self.state not in ("release","armed","running"):
                return
            start, stop = self.pins.buttons()
            if stop or not self.fresh(now) or now >= self.deadline:
                self.halt("stopped" if stop else "timeout")
                return
            if self.state != "running":
                if start != (self.state == "armed"):
                    self.phase_since = None
                elif self.phase_since is None:
                    self.phase_since = now
                elif now - self.phase_since >= .05:
                    self.phase_since = None
                    if self.state == "release":
                        self.state = "armed"
                    else:
                        self.pins.enable()
                        self.state = "running"
                        self.next_edge = now + .01
                        self.deadline = now + 4
                return
            if now >= self.next_edge:
                self.level = not self.level
                self.pins.step(self.level)
                self.next_edge = now + .005
                if not self.level:
                    self.count += 1
                    if self.count == self.target:
                        self.halt("complete")

    def motion_state(self):
        with self.lock:
            return self.trial_id, self.state, self.count, self.target, self.expected

    def snapshot(self, stamp):
        with self.lock:
            self.last_frame = stamp
            return dict(stamp=stamp, state=self.state, job=self.job, count=self.count, target=self.target)


def color_source(formats):
    choices = []
    for index, codes in formats.items():
        if not set(codes).intersection({"MJPG", "YUYV", "UYVY", "RGB3", "BGR3", "NV12"}):
            continue
        if "Z16 " in codes or "GREY" in codes or "Y8I " in codes:
            continue
        choices.append(int(index))
    return str(min(choices)) if choices else None


def usb_formats():
    formats = {}
    if shutil.which("v4l2-ctl"):
        for node in Path("/sys/class/video4linux").glob("video[0-9]*"):
            if "usb" not in str(node.resolve()):
                continue
            result = subprocess.run(["v4l2-ctl", "-d", "/dev/"+node.name, "--list-formats-ext"],
                                    capture_output=True, timeout=3, text=True, errors="replace")
            codes = re.findall(r"\[\d+\]:\s*'(.{4})'", result.stdout)
            if codes:
                formats[node.name[5:]] = codes
    return formats


class MonitorFlow:
    """Allow only one unacknowledged image while the camera continues capturing."""
    def __init__(self):
        self.pending = None
        self.next_send = float("-inf")
        self.skipped = 0
        self.round_trip_ms = None
        self.lock = threading.Lock()

    def offer(self, stamp):
        with self.lock:
            if self.pending is not None or stamp < self.next_send:
                self.skipped += 1
                return False
            self.pending = stamp
            self.next_send = stamp + MONITOR_INTERVAL
            return True

    def confirm(self, message, now):
        with self.lock:
            if self.pending is None:
                return
            if message.get("op") == "stop" or (
                    message.get("op") == "ack" and message.get("stamp") == self.pending):
                self.round_trip_ms = round(1000*(now-self.pending))
                self.pending = None


@contextmanager
def jpeg_pipe(source, monitor=False):
    device = "/dev/video" + source
    if shutil.which("ffmpeg"):
        filters = "fps=8"
        if monitor:
            width, height = MONITOR_SIZE
            filters += f",scale={width}:{height}:flags=area"
        cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "v4l2",
               "-video_size", "640x480", "-i", device, "-vf", filters,
               "-c:v", "mjpeg", "-threads", "1", "-q:v", "7" if monitor else "4",
               "-f", "image2pipe", "pipe:1"]
    elif shutil.which("v4l2-ctl"):
        cmd = ["v4l2-ctl", "-d", device, "--set-fmt-video=width=640,height=480,pixelformat=MJPG",
               "--stream-mmap=3", "--stream-to=-"]
    else:
        raise RuntimeError("USB camera needs python3-opencv, ffmpeg or v4l2-ctl")
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    buf = bytearray()

    def capture():
        while True:
            start = buf.find(b"\xff\xd8")
            end = buf.find(b"\xff\xd9", start+2) if start >= 0 else -1
            if end >= 0:
                jpg = bytes(buf[start:end+2])
                del buf[:end+2]
                return jpg
            chunk = proc.stdout.read1(65536)
            if not chunk or len(buf) > 4_000_000:
                raise RuntimeError(f"{cmd[0]}: no MJPEG frames from {device}")
            buf.extend(chunk)

    try:
        yield capture
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


@contextmanager
def camera(source, monitor=False):
    quality = 60 if monitor else 85
    if source == "csi":
        from picamera2 import Picamera2
        cam = Picamera2()
        try:
            cam.configure(cam.create_video_configuration(main={"size": MONITOR_SIZE if monitor else (640,480)}))
            cam.start()

            def capture():
                buf = io.BytesIO()
                cam.capture_image().convert("RGB").save(buf, format="JPEG", quality=quality)
                return buf.getvalue()
            yield capture
        finally:
            cam.close()
    else:
        if not os.path.exists("/dev/video" + source):
            raise RuntimeError(f"/dev/video{source} not found")
        try:
            import cv2
        except ImportError:
            with jpeg_pipe(source,monitor) as capture:
                yield capture
            return
        cam = cv2.VideoCapture(int(source), cv2.CAP_V4L2)
        try:
            if not cam.isOpened():
                raise RuntimeError("USB camera not available")
            cam.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            cam.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            def capture():
                ok, image = cam.read()
                if not ok:
                    raise RuntimeError("Camera read failed")
                if monitor:
                    image = cv2.resize(image,MONITOR_SIZE,interpolation=cv2.INTER_AREA)
                ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
                if not ok:
                    raise RuntimeError("JPEG encoding failed")
                return data.tobytes()
            yield capture
        finally:
            cam.release()


def run(source, enabled):
    closing = threading.Event()
    for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: closing.set())
    with Pins() if enabled else nullcontext() as pins:
        belt = Belt(pins)
        flow = None if enabled else MonitorFlow()

        def receive():
            try:
                with os.fdopen(os.dup(0), "rb") as pipe:
                    for line in pipe:
                        if closing.is_set():
                            break
                        message = json.loads(line)
                        now = time.monotonic()
                        if flow is not None:
                            flow.confirm(message, now)
                        else:
                            belt.command(message, now)
            finally:
                closing.set()

        def stream():
            try:
                formats = usb_formats() if source == "auto" else {}
                selected = (color_source(formats) or "0") if source == "auto" else source
                print(json.dumps({"devices": sorted(glob.glob("/dev/v4l/by-id/*"))[:8],
                                  "formats": formats, "source": selected,
                                  "tools": [x for x in ("ffmpeg", "v4l2-ctl") if shutil.which(x)]}), flush=True)
                with camera(selected,monitor=not enabled) as capture:
                    while not closing.is_set():
                        stamp = time.monotonic()
                        jpg = capture()
                        if flow is None:
                            encoded = base64.b64encode(jpg).decode("ascii")
                            print(json.dumps(dict(belt.snapshot(stamp), jpeg=encoded)), flush=True)
                            closing.wait(max(0, .10 - (time.monotonic() - stamp)))
                        else:
                            ready = time.monotonic()
                            if flow.offer(ready):
                                header = dict(belt.snapshot(ready), jpeg_size=len(jpg),
                                              skipped=flow.skipped, round_trip_ms=flow.round_trip_ms)
                                sys.stdout.buffer.write(json.dumps(header).encode()+b"\n"+jpg)
                                sys.stdout.buffer.flush()
                            closing.wait(max(0, .04 - (time.monotonic() - stamp)))
            except Exception as e:
                if not closing.is_set():
                    print(json.dumps({"error": f"{type(e).__name__}: {e}"}), flush=True)
            finally:
                closing.set()

        threading.Thread(target=receive, daemon=True).start()
        streamer = threading.Thread(target=stream, daemon=True)
        streamer.start()
        try:
            while not closing.wait(.001):
                belt.tick(time.monotonic())
        finally:
            closing.set()
            with belt.lock:
                belt.halt("stopped")
            streamer.join(timeout=1.5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--camera", default="auto")
    parser.add_argument("--belt", action="store_true")
    args = parser.parse_args()
    run(args.camera, args.belt)
