"""Standalone Pi service. No motor pins are requested in virtual mode."""
import argparse
from contextlib import asynccontextmanager, nullcontext
import os
from pathlib import Path
import secrets
import sys
import threading
import time
from uuid import UUID

import cv2
from fastapi import Depends, FastAPI, Header, HTTPException, Response
import numpy as np
from pydantic import BaseModel, ConfigDict
import uvicorn

from control import Controller, VirtualPins
ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/"conveyor_pi"))
from marker_vision import draw, observe
from pi_agent import Pins, color_source, usb_formats
sys.path.insert(0,str(ROOT/"sorting"))
from virtual_sort import VirtualSort, grouped
sys.path.insert(0,str(ROOT/"field"/"speed"))
from exit_watch import box_positions
sys.path.insert(0,str(ROOT/"automatic"))
sys.path.insert(0,str(ROOT.parents[1]/"ros2_ws"/"src"/"store_robots"/"store_robots"))
from virtual_cycle import VirtualCycle
sys.path.insert(0,str(ROOT/"people"))
from person_guard import MODEL, PersonGuard


class Task(BaseModel):
    model_config = ConfigDict(strict=True,extra="forbid")
    id: str
    expected: int
    target: int
    boot: str
    frame: int


class SortTask(BaseModel):
    model_config = ConfigDict(strict=True,extra="forbid")
    id: str
    expected: int
    index: int
    observed: int
    boot: str
    frame: int
    destination: str | None = None


def camera(c, closing):
    automatic=None if c.physical else VirtualCycle(observe_id2=True)
    while not closing.is_set():
        cap = None
        try:
            source = int(color_source(usb_formats()) or 4)
            cap = cv2.VideoCapture(source,cv2.CAP_V4L2)
            if not cap.isOpened():
                raise RuntimeError("USB camera unavailable")
            for prop,value in [(cv2.CAP_PROP_FRAME_WIDTH,640),(cv2.CAP_PROP_FRAME_HEIGHT,480),
                               (cv2.CAP_PROP_BUFFERSIZE,1)]:
                cap.set(prop,value)
            next_frame = 0
            while not closing.is_set():
                ok,image = cap.read()
                if not ok:
                    raise RuntimeError("USB camera read failed")
                stamp = time.monotonic()
                if stamp < next_frame:
                    continue
                drive = c.drive()
                next_frame = stamp+(.04 if drive and drive[1]=="running" else .12)
                if c.guard:
                    c.guard.submit(stamp,image)
                blue=box_positions(image,3) if not c.physical else []
                parcel=c.guard.parcels(stamp) if c.guard and not c.physical else None
                box_centers=[(x,y) for x,y,_ in parcel["centers"]
                             if .23<x<.94 and .52<y<.81] if parcel else []
                hits,info = observe(image,blue_centers=blue,box_centers=box_centers)
                if not c.physical:
                    ids=sorted(marker for marker,_ in grouped(hits))
                    info.update(ids=ids,merged=len(ids)<len(hits))
                    info["yellow"]=box_positions(image,2)
                    info["red"]=box_positions(image,0)
                    info["blue"]=blue
                    info["markers"]=[
                        dict(id=marker,xy=[float(x)/image.shape[1],float(y)/image.shape[0]])
                        for marker,quad,_ in hits for x,y in (quad.mean(axis=0),)
                    ]
                    info["observation_version"]=1
                center = None
                if len(info["ids"])==1:
                    face = max(hits,key=lambda h: abs(cv2.contourArea(h[1].astype(np.float32))))
                    center = face[1].mean(axis=0).tolist()
                    info["marker_xy"]=[center[0]/image.shape[1],center[1]/image.shape[0]]
                with c.lock:
                    if automatic is not None:
                        pause=c.guard.reason(time.monotonic()) if c.guard else None
                        info["auto"]=automatic.update(stamp,info,bool(c.busy() or c.fault),pause)
                    c.camera(stamp,info,center,drive)
                    if not c.physical:
                        c.sorting.update(stamp,hits)
                if stamp < c.preview_until:
                    c.image = (stamp,image,hits,info["ids"],c.vision["stable"])
        except Exception as e:
            with c.lock:
                c.error = str(e)[:120]
                c.history.clear()
                c.sorting.frames.clear()
                c.image = None
            closing.wait(2)
        finally:
            if cap is not None:
                cap.release()


def application(c,token):
    if c.guard is None:
        c.guard=PersonGuard()
    c.sorting=VirtualSort(c)
    closing = threading.Event()

    @asynccontextmanager
    async def lifespan(app):
        cv2.setNumThreads(2)
        if c.guard:
            worker=threading.Thread(target=c.guard.run,args=(ROOT.parent/"data"/MODEL,closing),daemon=True)
            worker.start()
        motor = threading.Thread(target=c.run,args=(closing,),daemon=True)
        video = threading.Thread(target=camera,args=(c,closing),daemon=True)
        motor.start()
        video.start()
        try:
            yield
        finally:
            closing.set()
            motor.join(2)
            video.join(2)
            if c.guard:
                worker.join(2)

    def authorize(authorization: str=Header(default="")):
        if not secrets.compare_digest(authorization.encode(),("Bearer "+token).encode()):
            raise HTTPException(403)

    app = FastAPI(lifespan=lifespan,dependencies=[Depends(authorize)],
                  docs_url=None,redoc_url=None,openapi_url=None)

    @app.get("/state")
    def state(after:int=0):
        with c.lock:
            now=time.monotonic()
            return dict(c.status(now),synthetic=False,results=c.records(after),
                        parcel=c.guard.parcels(now) if c.guard else None,
                        sorting=c.sorting.state() if not c.physical else None)

    @app.post("/virtual-sort")
    def virtual_sort(task:SortTask):
        try:
            if c.guard and c.guard.reason(time.monotonic()):
                raise ValueError("손·발 감지 또는 영상 판독 대기 중")
            return c.sorting.route(task.id,task.expected,task.index,task.boot,task.frame,task.observed,task.destination)
        except ValueError as e:
            raise HTTPException(409,str(e)) from e

    @app.post("/tasks")
    def tasks(task:Task):
        try:
            if str(UUID(task.id))!=task.id:
                raise ValueError("작업 ID 형식 오류")
            return c.prepare(task.id,task.expected,task.target,task.boot,task.frame,time.monotonic())
        except ValueError as e:
            raise HTTPException(409,str(e)) from e

    @app.post("/stop")
    def stop():
        c.end("stopped","operator")
        return {"ok":True}

    @app.get("/preview")
    def preview():
        now = time.monotonic()
        c.preview_until = now+1.6
        snapshot = c.image
        if not snapshot or now-snapshot[0]>.55 or c.error or c.busy():
            return Response(status_code=204)
        _,image,hits,ids,stable = snapshot
        if c.physical:
            annotated=draw(image,hits,ids,stable)
        else:
            annotated=image
            for marker,faces in grouped(hits):
                annotated=draw(annotated,faces,[marker],stable)
        frame = cv2.resize(annotated,(320,240),interpolation=cv2.INTER_AREA)
        ok,data = cv2.imencode(".jpg",frame,[cv2.IMWRITE_JPEG_QUALITY,37])
        if not ok or data.size>20000:
            return Response(status_code=204)
        return Response(data.tobytes(),media_type="image/jpeg",headers={"Cache-Control":"no-store"})
    return app


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=5262)
    args=p.parse_args()
    data = ROOT.parent/"data"
    data.mkdir(mode=0o700,exist_ok=True)
    physical = os.getenv("EDGE_LOCAL_PHYSICAL")=="1"
    token = (data/"token").read_text().strip()
    tls = dict(ssl_certfile=str(data/"cert.pem"),ssl_keyfile=str(data/"key.pem"))
    with (Pins() if physical else nullcontext(VirtualPins())) as pins:
        c = Controller(data/"edge.sqlite3",pins,physical)
        uvicorn.run(application(c,token),port=args.port,host="0.0.0.0",
                    access_log=False,ws="none",proxy_headers=False,**tls)
