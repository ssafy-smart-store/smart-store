"""Read-only live camera input, simulated Dobot and simulated belt. No GPIO."""
from types import SimpleNamespace
from motion import dobot_unload_steps, run_steps
from exit_watch import LeftExitWatch


def mock_unload():
    # Named waypoints, deliberately without any hardware coordinates.
    poses={name:(name,) for name in ("home","tray_pre","tray","conveyor_pre","conveyor")}
    actions=[]
    feedback=[]
    driver=SimpleNamespace(move_to=actions.append,set_tool=actions.append)
    run_steps(dobot_unload_steps(driver,poses),lambda:False,
              lambda stage,progress:feedback.append(stage))
    return actions[-3:]==[False,"conveyor_pre","home"] and feedback[-1]=="done"


class VirtualCycle:
    def __init__(self,unload=mock_unload,observe_id2=False):
        self.unload=unload
        self.observe_id2=observe_id2
        self.clear()
        self.sequence=0
        self.last=None

    def clear(self):
        self.state="waiting"
        self.marker=None
        self.count=self.empty=0
        self.start=None
        self.progress=0
        self.returned=False
        self.lost=0
        self.watch=None
        self.origin=None
        self.inlet=[]
        self.reason=None
        self.paused_at=None

    def stop(self,reason):
        self.state="review"
        self.paused_at=None
        self.reason=reason
        self.empty=0

    def start_yellow(self,stamp,info):
        boxes=info.get("yellow",[])
        ids=info["ids"]
        xy=info.get("marker_xy")
        if (len(boxes)!=1 or info.get("red") or ids not in ([],[2])
                or not (.55<boxes[0][0]<.95 and .54<=boxes[0][1]<.86)
                or ids and (not xy or abs(xy[0]-boxes[0][0])>.1 or abs(xy[1]-boxes[0][1])>.18)):
            self.inlet.clear()
            self.marker=None
            self.count=0
            return
        self.inlet=(self.inlet+[(stamp,ids,boxes)])[-4:]
        self.marker=2
        if not ids or sum(bool(i) for _,i,_ in self.inlet)<3:
            return
        xs=[b[0][0] for _,_,b in self.inlet]
        if max(xs)-min(xs)>.035:
            return
        self.sequence+=1
        self.watch=LeftExitWatch(2)
        for t,i,b in self.inlet:
            self.watch.update(t,i,b)
        self.origin=xs[-1]
        self.state="unload"
        self.start=stamp

    def observe_yellow(self,stamp,info):
        ids,boxes=info["ids"],info.get("yellow",[])
        if info.get("red") or len(boxes)>1:
            self.stop("conflict")
            return
        result=self.watch.update(stamp,ids,boxes)
        if result=="review":
            self.stop("track")
            return
        if self.state in ("unload","guide"):
            if not boxes or abs(boxes[0][0]-self.origin)>.05:
                self.stop("lost")
                return
            if stamp-self.start<.65:
                return
            if self.state=="unload":
                try:
                    self.returned=self.unload() is True
                except Exception:
                    self.returned=False
                if not self.returned:
                    self.stop("dobot")
                    return
                self.state="guide"
            else:
                self.state="running"
            self.start=stamp
        if result=="exit_candidate":
            self.state="complete"
            self.progress=100
        elif not boxes:
            if self.watch.empty:
                self.state="checking"
            else:
                self.stop("lost")
        elif self.state=="running":
            self.progress=max(0,min(99,round(100*(self.origin-boxes[0][0])/self.origin)))

    def status(self):
        return dict(state=self.state,marker=self.marker,sequence=self.sequence,simulated=True,
                    direction=None if self.marker is None else "right" if self.marker==1 else "left",
                    returned=self.returned,progress=self.progress,reason=self.reason,
                    observation=self.watch.state if self.watch else None,
                    camera_path=self.observe_id2 and self.marker==2)

    def update(self,stamp,info,blocked=False,pause=None):
        ids=info["ids"]
        empty=not ids and not info.get("yellow") and not info.get("red")
        if self.last is not None and not 0<stamp-self.last<=.45:
            self.inlet.clear()
            if self.state!="waiting":
                self.stop("camera")
            self.count=0
        self.last=stamp
        if blocked:
            self.stop("busy")
            return self.status()
        if pause and self.state not in ("review","complete"):
            if self.paused_at is None:
                self.paused_at=stamp
            self.inlet.clear()
            self.count=0
            return dict(self.status(),state="paused",reason="yolo_"+pause)
        if self.paused_at is not None:
            if self.start is not None:
                self.start+=stamp-self.paused_at
                if ids!=[self.marker] or self.state=="checking":
                    self.stop("lost")
            if self.watch:
                self.watch.last_stamp=None
            self.paused_at=None
        if self.state in ("review","complete"):
            self.empty=self.empty+1 if empty else 0
            if self.empty>=16:
                self.clear()
            return self.status()
        if self.state=="waiting":
            if self.observe_id2 and (ids==[2] or (not ids and self.inlet)):
                self.start_yellow(stamp,info)
                return self.status()
            self.inlet.clear()
            xy=info.get("marker_xy")
            if (len(ids)!=1 or type(ids[0])!=int or ids[0] not in (0,1,2)
                    or not xy or not (.55<=xy[0]<=.96 and .50<=xy[1]<=.95)):
                self.marker=None
                self.count=0
                return self.status()
            if ids[0]!=self.marker:
                self.marker=ids[0]
                self.count=0
            self.count+=1
            if self.count>=3:
                self.sequence+=1
                self.state="unload"
                self.start=stamp
                if self.marker in (0,2):
                    self.watch=LeftExitWatch(self.marker)
        elif ids and ids!=[self.marker]:
            self.stop("conflict")
        elif self.observe_id2 and self.marker==2:
            self.observe_yellow(stamp,info)
            return self.status()
        elif self.state=="unload":
            if not ids:
                self.stop("lost")
            elif stamp-self.start>=.65:
                try:
                    self.returned=self.unload() is True
                except Exception:
                    self.returned=False
                if not self.returned:
                    self.stop("dobot")
                else:
                    self.state="guide"
                    self.start=stamp
        elif self.state=="guide":
            if not ids:
                self.stop("lost")
            elif stamp-self.start>=.65:
                self.state="running"
                self.start=stamp
        elif self.state=="running":
            # A synthetic position signal for the demo only, unrelated to real travel.
            self.lost=self.lost+1 if not ids else 0
            if self.lost>=3:
                self.stop("lost")
                return self.status()
            self.progress=min(100,int((stamp-self.start)*20))
            if self.progress>=100:
                self.state="complete"
        if self.watch and self.state not in ("review","complete"):
            self.watch.update(stamp,ids,info["yellow" if self.marker==2 else "red"])
        return self.status()
