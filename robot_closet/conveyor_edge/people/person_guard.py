"""Local hand and foot detection. No network, GPIO or image storage."""
from collections import deque
import hashlib
from pathlib import Path
import threading
import time

import cv2
import numpy as np


MODEL = "parts.onnx"
BOX_MODEL = "parts-box.onnx"
BOX_DIGEST = "parts-box.sha256"
LABELS = ("hand", "foot", "footwear", "glove")
SHA256 = "c8828a77361a30a9f4bef0aaa878cd9940bc220f1727e28cbc1ec8181c1751ae"
PALM = "palm.onnx"
PALM_HASH = "78ff51c38496b7fc8b8ebdb6cc8c1abb02fa6c38427c6848254cdaba57fcce7c"
INTERVAL = .30
MAX_AGE = .8
CLEAR_SECONDS = 2.
THRESHOLD = .20
PALM_THRESHOLD = .75


def box_centers(heat, shape):
    if heat.shape!=(1,1,32,40) or not np.isfinite(heat).all() or heat.min()<0 or heat.max()>1:
        raise ValueError("invalid box output")
    grid = heat[0,0]
    _, labels = cv2.connectedComponents((grid>=.60).astype(np.uint8))
    h,w = shape[:2]
    scale = min(320/w,256/h)
    width,height = round(w*scale),round(h*scale)
    left,top = (320-width)//2,(256-height)//2
    centers = []
    for label in range(1,int(labels.max())+1):
        idx = np.where(labels==label,grid,-1).argmax()
        row,col = divmod(int(idx),40)
        x = ((col+.5)*8-left)/width
        y = ((row+.5)*8-top)/height
        if 0<=x<=1 and .50<=y<=1:
            centers.append([round(x,4),round(y,4),round(float(grid[row,col]),3)])
    merged = []
    for center in sorted(centers,key=lambda item:item[2],reverse=True):
        x,y,_ = center
        if not any(abs(x-px)<.16 and abs(y-py)<.16 for px,py,_ in merged):
            merged.append(center)
    return merged


def targets(scores):
    hits = [key for key in LABELS if scores[key] >= THRESHOLD]
    if scores["palm"] >= PALM_THRESHOLD and "hand" not in hits:
        hits.insert(0,"hand")
    return hits


def load_model(path, digest):
    if path.stat().st_size > 16_000_000 or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("model checksum mismatch")
    net = cv2.dnn.readNetFromONNX(str(path))
    net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
    return net


def padded_rgb(bgr, width, height, fill):
    h, w = bgr.shape[:2]
    scale = min(width/w, height/h)
    a, b = round(w*scale), round(h*scale)
    x, y = (width-a)//2, (height-b)//2
    padded = np.full((height, width, 3), fill, np.uint8)
    padded[y:y+b, x:x+a] = cv2.resize(bgr, (a, b))
    return cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)


class Detector:
    def __init__(self, path):
        path = Path(path)
        combined = path.with_name(BOX_MODEL)
        self.with_box = combined.exists()
        if self.with_box:
            digest = path.with_name(BOX_DIGEST).read_text(encoding="ascii").strip()
            self.net = load_model(combined,digest)
        else:
            self.net = load_model(path,SHA256)
        self.palm = load_model(path.with_name(PALM),PALM_HASH)

    def scores(self, bgr):
        return self.analyze(bgr)[0]

    def analyze(self, bgr):
        self.net.setInput(cv2.dnn.blobFromImage(padded_rgb(bgr,320,256,114),1/255))
        if self.with_box:
            out,heat = self.net.forward(["parts","box_center"])
            boxes = box_centers(heat,bgr.shape)
        else:
            out,boxes = self.net.forward(),None
        if out.shape != (1, 4, 1680) or not np.isfinite(out).all() or out.min()<0 or out.max()>1:
            raise ValueError("invalid YOLOv8 output")
        scores = dict(zip(LABELS, out[0].max(axis=1).tolist()))
        self.palm.setInput(padded_rgb(bgr,192,192,0)[None].astype(np.float32)/255)
        outputs = self.palm.forward(self.palm.getUnconnectedOutLayersNames())
        logits, = [o for o in outputs if o.shape==(1,2016,1)]
        if not np.isfinite(logits).all():
            raise ValueError("invalid palm output")
        scores["palm"] = float(1/(1+np.exp(-np.clip(logits.max(),-50,50))))
        return scores,boxes


class PersonGuard:
    def __init__(self):
        self.lock = threading.Lock()
        self.stamp = self.clear_since = self.ms = self.score = None
        self.state = "starting"
        self.samples = deque(maxlen=16)
        self.detections = 0
        self.targets = []
        self.last_targets = []
        self.latest = None
        self.boxes = None
        self.sample = 0

    def submit(self, stamp, image):
        with self.lock:
            self.latest = (stamp, image)

    def fail(self):
        with self.lock:
            self.latest = self.clear_since = self.score = self.ms = self.boxes = None
            self.samples.clear()
            self.targets = []
            self.state = "error"

    def result(self, stamp, scores, ms, boxes=None):
        score = max(scores.values())
        with self.lock:
            if self.stamp is not None and not 0 < stamp - self.stamp < MAX_AGE:
                self.clear_since = None
                self.samples.clear()
            self.stamp, self.score, self.ms = stamp, round(score, 3), round(ms, 1)
            self.boxes = boxes
            self.sample += 1
            self.samples.append(stamp)
            self.targets = targets(scores)
            if self.targets:
                self.state = "detected"
                self.last_targets = self.targets
                self.detections += 1
                self.clear_since = None
            else:
                if self.clear_since is None:
                    self.clear_since = stamp
                self.state = "clear" if stamp - self.clear_since >= CLEAR_SECONDS else "checking"

    def _state(self, now):
        if self.state in ("starting", "error"):
            return self.state
        if not 0 <= now - self.stamp < MAX_AGE:
            return "stale"
        return self.state

    def reason(self, now):
        with self.lock:
            state = self._state(now)
            return None if state == "clear" else state

    def status(self, now):
        with self.lock:
            state = self._state(now)
            hz = 0
            if len(self.samples) >= 2 and state != "stale":
                hz = (len(self.samples)-1)/(self.samples[-1]-self.samples[0])
            return dict(state=state, score=self.score, ms=self.ms, hz=round(hz, 1),
                        targets=self.targets if state=="detected" else [], last_targets=self.last_targets,
                        age_ms=None if self.stamp is None else round(1000*(now-self.stamp)),
                        detections=self.detections)

    def parcels(self, now):
        with self.lock:
            if self.boxes is None or self.stamp is None or not 0<=now-self.stamp<MAX_AGE:
                return None
            return dict(sample=self.sample,age_ms=round(1000*(now-self.stamp)),centers=self.boxes)

    def run(self, model, closing):
        detector = None
        while not closing.is_set():
            try:
                if detector is None:
                    detector = Detector(model)
                with self.lock:
                    sample, self.latest = self.latest, None
                if sample is None:
                    closing.wait(.01)
                    continue
                stamp, image = sample
                start = time.monotonic()
                if start - stamp >= MAX_AGE:
                    continue
                scores,boxes = detector.analyze(image)
                elapsed = time.monotonic() - start
                self.result(stamp, scores, elapsed*1000, boxes)
                closing.wait(max(0, INTERVAL - elapsed))
            except Exception as exc:
                self.fail()
                print("YOLOv8", type(exc).__name__, str(exc)[:140], flush=True)
                detector = None
                closing.wait(3)
