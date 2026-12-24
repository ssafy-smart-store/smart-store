"""One bounded trial at a time. Only the Pi clock and local inputs drive the motor."""
from collections import deque
from datetime import datetime, timezone
import json
import sqlite3
import threading
import time
import uuid

BUSY = {"release","armed","running"}
CAMERA_LIMIT = .8


class VirtualPins:
    def __init__(self):
        self.enabled = False
        self.edges = 0

    def buttons(self):
        return False, False

    def enable(self):
        self.enabled = True

    def disable(self):
        self.enabled = False

    def step(self, high):
        if high:
            self.edges += 1


class Controller:
    def __init__(self, path, pins, physical=False, guard=None):
        self.lock = threading.RLock()
        self.guard = guard
        self.pins, self.physical = pins, physical
        self.boot = uuid.uuid4().hex
        self.frame = float("-inf")
        self.vision = {}
        self.frame_no = 0
        self.history = deque(maxlen=3)
        self.error = "카메라 대기"
        self.image = None
        self.preview_until = 0
        self.job = None
        self.fault = False
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        for (body,) in self.db.execute("SELECT body FROM jobs ORDER BY rowid DESC LIMIT 1"):
            self.job = json.loads(body)
            if self.busy():
                self.job.update(state="interrupted", reason="restart", result="incomplete")
                self.save()

    def busy(self):
        return self.job and self.job["state"] in BUSY

    def save(self):
        self.db.execute("INSERT INTO jobs VALUES (?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                        (self.job["id"],json.dumps(self.job)))

    def records(self, after):
        with self.lock:
            rows = self.db.execute("SELECT rowid,body FROM jobs WHERE rowid>? ORDER BY rowid LIMIT 20",(after,))
            return [dict(json.loads(body),seq=seq) for seq,body in rows
                    if json.loads(body)["state"] not in BUSY]

    def camera(self, stamp, info, center, drive=None):
        with self.lock:
            if stamp-self.frame > CAMERA_LIMIT:
                self.history.clear()
            self.error = None
            self.frame = stamp
            self.frame_no += 1
            self.history.append(info["ids"])
            self.vision = dict(info,stable=len(self.history)==3 and len(info["ids"])==1
                               and all(v==info["ids"] for v in self.history))
            j = self.job
            if not (j and drive and drive[0]==j["id"] and drive[1]=="running"
                    and 0 < drive[2] < j["target"] and j["state"]=="running"):
                return
            j["samples"] += 1
            if info["ids"] == [j["expected"]]:
                j["matched"] += 1
                j["merged"] += int(info.get("merged",False))
                self.streak += 1
                j["longest"] = max(j["longest"], self.streak)
                if center is not None:
                    if self.first is None:
                        self.first = center
                    j["delta"] = [round(b-a,1) for a,b in zip(self.first,center)]
            else:
                self.streak = 0
                key = "missed" if not info["ids"] else "other" if len(info["ids"])==1 else "multiple"
                j[key] += 1

    def drive(self):
        with self.lock:
            j = self.job
            return (j["id"],j["state"],j["count"]) if j else None

    def status(self, now):
        with self.lock:
            fresh = not self.error and 0 <= now-self.frame < CAMERA_LIMIT
            return dict(boot=self.boot,physical=self.physical,frame=self.frame_no,
                        people=self.guard.status(now) if self.guard else None,
                        camera=fresh,vision=self.vision if fresh else None,
                        error=self.error or (None if fresh else "카메라 지연"),
                        fault=self.fault,job=self.job.copy() if self.job else None)

    def prepare(self, key, expected, target, boot, frame, now):
        with self.lock:
            row = self.db.execute("SELECT body FROM jobs WHERE id=?",(key,)).fetchone()
            if row:
                previous = self.job if self.job and self.job["id"]==key else json.loads(row[0])
                if (previous["target"],previous["expected"]) != (target,expected):
                    raise ValueError("작업 번호 충돌")
                return previous.copy()
            if self.fault or self.busy():
                raise ValueError("장비 오류 또는 진행 중인 작업")
            if self.guard and self.guard.reason(now):
                raise ValueError("손·발 감지 또는 영상 판독 대기 중")
            if boot!=self.boot or not 0 <= self.frame_no-frame <= 12:
                raise ValueError("기한이 지난 요청")
            if target not in (20,200) or expected not in (0,1,3,10,11,12,13):
                raise ValueError("잘못된 시험 설정")
            if not self.status(now)["camera"]:
                raise ValueError("카메라 연결 확인 필요")
            if self.physical and (not self.vision["stable"] or self.vision["ids"]!=[expected]):
                raise ValueError("기대 ID를 3장 연속 확인한 후 준비하세요")
            self.job = dict(id=key,expected=expected,target=target,count=0,state="release",
                            physical=self.physical,at=datetime.now(timezone.utc).isoformat(),
                            matched=0,merged=0,missed=0,other=0,multiple=0,samples=0,longest=0,
                            delta=None,result=None,reason=None)
            self.streak = 0
            self.first = self.since = None
            self.deadline = now+15
            try:
                self.save()
            except Exception:
                self.job = None
                self.fault = True
                raise
            return self.job.copy()

    def end(self, state, reason):
        with self.lock:
            self.pins.disable()
            if self.busy():
                j = self.job
                result = "incomplete"
                if state=="complete":
                    result = "insufficient" if j["samples"]<3 else (
                        "match" if j["longest"]>=3 and not j["multiple"] and not j["other"] else "review")
                j.update(state=state,reason=reason,result=result)
                self.save()

    def tick(self, now):
        with self.lock:
            if not self.busy():
                return
            j = self.job
            start,stop = self.pins.buttons()
            if stop:
                return self.end("stopped","button2")
            if self.guard:
                reason = self.guard.reason(now)
                if reason:
                    return self.end("stopped","yolo_"+reason)
            if self.error or not 0 <= now-self.frame < CAMERA_LIMIT:
                return self.end("stopped","camera")
            if now >= self.deadline:
                return self.end("timeout","limit")
            if j["state"]!="running":
                wants_press = j["state"]=="armed"
                if not self.physical:
                    start = wants_press
                if start != wants_press:
                    self.since = None
                elif self.since is None:
                    self.since = now
                elif now-self.since >= .05:
                    self.since = None
                    if not wants_press:
                        j["state"]="armed"
                    else:
                        if self.physical and (not self.vision["stable"] or self.vision["ids"]!=[j["expected"]]):
                            return self.end("stopped","marker")
                        self.pins.enable()
                        j["state"]="running"
                        self.deadline = now+4
                        self.high = False
                        self.next_edge = now+.01
                return
            if now >= self.next_edge:
                self.high = not self.high
                self.pins.step(self.high)
                self.next_edge = now+.005
                if not self.high:
                    j["count"] += 1
                    if j["count"] == j["target"]:
                        self.end("complete","pulse_limit")

    def run(self, closing):
        try:
            while not closing.wait(.001 if self.busy() else .02):
                self.tick(time.monotonic())
        finally:
            self.fault = True
            self.end("stopped","service_exit")
