import json
import os
from pathlib import Path
import runpy
import queue
import sys
import threading
import time
import traceback

from measurements import StationReader
from robodk.robolink import Robolink, RUNMODE_SIMULATE, WINDOWSTATE_NORMAL, ITEM_TYPE_CAMERA

ROOT = Path(__file__).resolve().parent
COMMANDS = ("navigate_shelf", "pick", "navigate_conveyor", "unload", "inspect", "sort", "navigate_standby")
output = sys.stdout
sys.stdout = sys.stderr
lock = threading.Lock()


def emit(kind, **data):
    with lock:
        print(json.dumps(dict(type=kind, **data), ensure_ascii=False), file=output, flush=True)


def stream(port, scene, stop, ready):
    link = Robolink(port=port)
    try:
        camera = link.Item("SIM_ArUco_Camera", ITEM_TYPE_CAMERA)
        if not camera.Valid():
            raise RuntimeError("가상 카메라가 없습니다.")
        while not stop.is_set():
            frame = scene["capture"](link, camera)
            emit("frame", image=scene["jpeg"](frame))
            ready.set()
            stop.wait(0.14)
    except Exception:
        traceback.print_exc()
        emit("offline")
    finally:
        link.Disconnect()


class Motion:
    def __init__(self):
        self.inbox = queue.Queue()
        self.condition = threading.Condition()
        self.paused = None
        self.closed = False
        self.command_id = None
        self.probes = queue.Queue()

    def read(self):
        try:
            for line in sys.stdin:
                msg = json.loads(line)
                with self.condition:
                    if msg.get("control") == "measure" and self.paused:
                        self.probes.put(msg)
                        self.condition.notify_all()
                    elif msg.get("control") == "pause":
                        self.paused = (msg["command_id"], msg["incident"])
                        self.condition.notify_all()
                    elif msg.get("control") == "resume":
                        if self.paused and self.paused[0] == msg["command_id"]:
                            self.paused = None
                            self.condition.notify_all()
                    else:
                        self.inbox.put(msg)
        finally:
            with self.condition:
                self.closed = True
                self.condition.notify_all()
            self.inbox.put(None)

    def checkpoint(self):
        with self.condition:
            while not self.closed and self.paused and self.paused[0] == self.command_id:
                current = self.paused
                emit("paused", command_id=self.command_id, incident=current[1], reading=self.reader.capture())
                while not self.closed and self.paused == current:
                    if self.probes.empty():
                        self.condition.wait()
                    else:
                        self.measure(self.probes.get())

            if self.closed:
                raise SystemExit

    def measure(self, req):
        emit("measurement", nonce=req["nonce"], command_id=req["command_id"],
             reading=self.reader.capture(req.get("test")))


def serve(rdk):
    motion = Motion()
    if not rdk.AddFile(str(ROOT / "ArUco_Store.rdk")).Valid():
        raise RuntimeError("RoboDK 스테이션을 열 수 없습니다.")
    rdk.setRunMode(RUNMODE_SIMULATE)
    rdk.setWindowState(WINDOWSTATE_NORMAL)
    rdk.setSimulationSpeed(8)
    scene = runpy.run_path(str(ROOT / "smart_store_scenario.py"), init_globals={"SIM_CONNECTION": rdk, "checkpoint": motion.checkpoint})
    state = scene["build"]()
    motion.reader = StationReader(rdk, state)
    initial = json.loads(sys.stdin.readline())
    index, job, active = 0, None, None
    rdk.Render(False)
    try:
        for saved in initial["items"]:
            if index:
                raise RuntimeError("복원할 상품의 공정 순서가 일치하지 않습니다.")
            job = scene["restore_item"](state, saved)
            active = tuple(saved["unit"])
            index = saved["step"] % len(COMMANDS)
    finally:
        rdk.Render(True)
    rdk.Command("FitAll", "")
    keys = {value[1]: key for key, value in scene["PRODUCTS"].items()}
    stop, ready = threading.Event(), threading.Event()
    camera = threading.Thread(target=stream, args=(rdk.PORT, scene, stop, ready), daemon=True)
    camera.start()
    try:
        if not ready.wait(15):
            raise RuntimeError("카메라 연결 시간 초과")
        emit("ready", reading=motion.reader.capture())
        wrong = os.environ.get("STORE_WRONG_ONCE") == "1"
        threading.Thread(target=motion.read, daemon=True).start()
        for req in iter(motion.inbox.get, None):
            if req.get("control") == "measure":
                motion.measure(req)
                continue
            motion.command_id = req["command_id"]
            motion.checkpoint()
            params = req["params"]
            unit = (req["order_id"], req["order_item_id"], req["unit_index"])
            try:
                if rdk.RunMode() != RUNMODE_SIMULATE or rdk.ActiveStation() != state["station"]:
                    raise RuntimeError("RoboDK 시뮬레이션 창을 확인하세요.")
                if req["command"] != COMMANDS[index]:
                    raise RuntimeError("공정 순서 오류")
                if index == 0:
                    active = unit
                    key = keys[params["marker_id"]]
                    pick = next(k for k in keys.values() if k != key) if wrong else key
                    wrong = False
                    job = scene["process_item"](state, key, pick)
                if active != unit:
                    raise RuntimeError("상품 작업 번호 오류")
                stage, result = job.send(params if index else None)
                if stage != req["command"]:
                    raise RuntimeError("RoboDK 작업 응답 불일치")
                index = (index + 1) % len(COMMANDS)
                if stage == "sort" and not params["matched"]:
                    index = 0
                motion.checkpoint()
                snapshot = scene["scene_state"](state)
                snapshot.update(unit=unit, step=index or len(COMMANDS))
                if stage == "inspect":
                    snapshot["inspection"] = {k: result[k] for k in ("detected_marker_id", "status")}
                emit("done", command_id=req["command_id"], result=result, scene=snapshot, reading=motion.reader.capture())
            except Exception as error:
                traceback.print_exc()
                emit("failed", command_id=req["command_id"], error=str(error))
                break
    finally:
        stop.set()
        camera.join(2)


if __name__ == "__main__":
    session = Robolink(robodk_path=os.getenv("ROBODK_EXE", "C:/RoboDK/bin/RoboDK.exe"),
                       args=["-NEWINSTANCE", "-SKIPINI", "-Settings=LicenseLoad",
                             "-EXIT_LAST_COM", "-NOSPLASH", "-API_NODELAY"])
    if not session.isNewInstance():
        raise RuntimeError("별도 시뮬레이션 창이 필요합니다.")
    try:
        serve(session)
    finally:
        session.CloseRoboDK()
