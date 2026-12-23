"""Read-only camera observations and simulated bins. This module has no actuator driver."""
from collections import deque
from datetime import datetime, timezone
import json
import time
from uuid import UUID

import numpy as np
from side_trial import group_faces, upright_edges


def folded_pair(a,b):
    """Allow a small height offset only for strongly foreshortened adjacent faces."""
    for p,q,h,u in upright_edges(a):
        axis=(q-p)/h
        normal=np.array([-axis[1],axis[0]])
        for r,s,k,v in upright_edges(b):
            if min(h,k)<.72*max(h,k) or np.dot(s-r,axis)<.97*k:
                continue
            scale=min(h,k)
            if max(abs(np.dot(x,normal)) for x in (r-p,s-q))>.20*scale:
                continue
            if min(h,np.dot(s-p,axis))-max(0,np.dot(r-p,axis))<.70*scale:
                continue
            if np.dot(u,normal)*np.dot(v,normal)>=0:
                continue
            if np.dot(u,v)>-.75*np.linalg.norm(u)*np.linalg.norm(v):
                return True
    return False


def grouped(hits):
    groups={}
    for hit in hits:
        groups.setdefault(hit[0],[]).append(hit)
    result=[]
    for marker,faces in groups.items():
        if len(faces)==2 and (len(group_faces(faces))==1 or folded_pair(faces[0][1],faces[1][1])):
            result.append((marker,faces))
        else:
            result.extend((marker,[face]) for face in faces)
    return result


def targets(hits):
    groups=grouped(hits)
    if len({i for i,_ in groups})!=len(groups):
        return []
    boxes = []
    for marker, faces in groups:
        xs = [float(x) for _, quad, _ in faces for x in quad.reshape(-1, 2)[:, 0]]
        boxes.append((min(xs), max(xs), int(marker)))
    boxes.sort()
    if len(boxes)>2 or any(a[1]+4 >= b[0] for a,b in zip(boxes,boxes[1:])):
        return []
    return [b[2] for b in boxes]


class VirtualSort:
    def __init__(self, controller):
        self.c = controller
        self.frames = deque(maxlen=3)
        self.c.db.execute("CREATE TABLE IF NOT EXISTS virtual_bins (id TEXT PRIMARY KEY, data TEXT NOT NULL)")

    def update(self, stamp, hits):
        if self.frames and stamp-self.frames[-1][0]>.45:
            self.frames.clear()
        self.frames.append((stamp,targets(hits)))

    def scene(self, now):
        if (self.c.physical or self.c.fault or self.c.busy() or self.c.error or
                len(self.frames)!=3 or not 0<=now-self.frames[-1][0]<.55):
            return []
        ids = self.frames[-1][1]
        return ids if all(frame==ids for _,frame in self.frames) else []

    def state(self):
        with self.c.lock:
            recent = self.c.db.execute("SELECT data FROM virtual_bins ORDER BY rowid DESC LIMIT 6")
            return {"scene":self.scene(time.monotonic()),"recent":[json.loads(row[0]) for row in recent]}

    def route(self, key, expected, index, boot, frame, observed, destination=None):
        with self.c.lock:
            if self.c.physical:
                raise ValueError("실물 모드에서는 가상 분류를 실행할 수 없습니다.")
            if str(UUID(key))!=key or expected not in (0,1,3,10,11,12,13):
                raise ValueError("시험 번호 또는 기대 ID 오류")
            row = self.c.db.execute("SELECT data FROM virtual_bins WHERE id=?", (key,)).fetchone()
            if row:
                old = json.loads(row[0])
                if (old["index"],old["expected"],old["requested"],old["detected"])!=(index,expected,destination,observed):
                    raise ValueError("작업 번호 충돌")
                return old
            scene = self.scene(time.monotonic())
            if boot!=self.c.boot or not 0<=self.c.frame_no-frame<=12:
                raise ValueError("오래된 검수 요청")
            if not 0<=index<len(scene):
                raise ValueError("마커가 겹치거나 안정된 판독이 없습니다.")
            detected=scene[index]
            if observed!=detected:
                raise ValueError("대상 ID가 변경되었습니다. 화면을 다시 확인하세요.")
            matched=detected==expected
            output="left_output" if matched else "right_error"
            if destination is not None and destination!=output:
                raise ValueError("현재 판독과 서버 분류 방향이 일치하지 않습니다.")
            result=dict(id=key,at=datetime.now(timezone.utc).isoformat(),virtual=True,
                        index=index,expected=expected,detected=detected,scene=scene,frame=self.c.frame_no,
                        matched=matched,destination=output,requested=destination)
            self.c.db.execute("INSERT INTO virtual_bins VALUES (?,?)",(key,json.dumps(result)))
            return result
