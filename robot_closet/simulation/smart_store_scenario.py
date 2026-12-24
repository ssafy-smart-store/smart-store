# -*- coding: utf-8 -*-
"""
주문부터 출고까지: 이종 로봇 협업 스마트 옷 매장 - RoboDK 시뮬레이션

매장 배치 (위에서 본 모습)
    선반 선반 선반 선반        <- 세로로 긴 진열 선반 4줄. 가운데마다 SO-ARM 1대 (옷 종류별 선반)
     |SO  |SO  |SO  |SO         TurtleBot3는 선반 사이 통로와 아래 가로 통로로 다닌다
    ---------------------- 가로 통로
    [위 바구니]      [Dobot]
        \\ [ 컨베이어 <-- ]     Dobot이 오른쪽 끝에 올리면 왼쪽으로 흘러가 웹캠 검수 후
    [아래 바구니]               끝단 핀이 위(출고) / 아래(오류) 바구니로 보낸다

시나리오 (백엔드와 같은 순서. 주문에 옷이 여러 벌이면 한 벌씩 아래를 반복)
  1. 웹 주문 접수 (예: 후드티 1벌 + 청바지 1벌)
  2. TurtleBot3가 그 옷 선반의 통로로 이동 (제자리 회전 -> 직진 -> 후진 도킹)
  3. 그 선반의 SO-ARM이 접힌 옷 한 벌을 집어 TurtleBot3 트레이에 적재
  4. TurtleBot3가 Dobot 앞으로 이동
  5. Dobot이 TurtleBot3 위 옷을 컨베이어에 올림
  6. 컨베이어 가동 -> 웹캠이 옷의 ArUco 택을 읽어 주문 상품과 비교 (램프: 초록 일치 / 빨강 불일치)
  7. 컨베이어 끝 핀 조작: 일치 -> 출고 바구니 / 불일치 -> 오류 바구니
  8. TurtleBot3 대기 자리 복귀

실행은 상위 폴더의 start.cmd를 사용한다.
"""
from robodk.robolink import *
from robodk.robomath import *
import json
import os
from camera_vision import inspect
import cv2
import numpy as np
import base64
from pathlib import Path
import math
import time

# ----------------------------- 설정 -----------------------------
PRODUCTS = {           # 선반 순서(왼쪽부터) = 이 순서. 키: (표시 이름, ArUco 마커 ID, 종류, 색 RGBA)
    "tshirt": ("티셔츠", 10, "tshirt", [0.95, 0.95, 0.92, 1]),   # 마커 10~12 = 웹·백엔드 상품 A/B/C
    "hoodie": ("후드티", 11, "hoodie", [0.50, 0.53, 0.58, 1]),
    "jeans":  ("청바지", 12, "jeans",  [0.20, 0.33, 0.62, 1]),
    "knit":   ("니트",   13, "knit",   [0.80, 0.58, 0.38, 1]),   # 시뮬레이션 전용 (백엔드에 아직 없음)
}
SO_HINT = ("SO-101", "Lite6", "myCobot")   # SO-ARM 역할 로봇 이름에 들어간 글자 (앞에서부터 찾음)
DOBOT_HINT = "Magician"    # Dobot 이름에 들어간 글자
CW, CD, CH = 44.0, 36.0, 12.0   # 접힌 옷 한 벌 크기 (가로, 세로, 두께 mm)
STACK = 3                  # 집는 자리마다 쌓아 둘 옷 수 (SO-ARM 하나에 위/아래 두 자리)
TURTLE_TOP_MIN = 150.0     # TurtleBot3 트레이 최소 높이 (mm)
CONV_LEN = 800.0           # 컨베이어 길이 (mm)
OK_BASKET = "top"          # 일치 상품이 떨어질 바구니 (top / bottom)
checkpoint = globals().get("checkpoint", lambda: None)
ANIM_DT = 0.012             # 애니메이션 프레임 간격 (s)
TB_LIN = 18.0               # TurtleBot3 직진 속도 (mm/프레임)
TB_ANG = 0.1             # TurtleBot3 회전 속도 (rad/프레임)
TB_DOCK = 230.0            # 도킹 전 정렬 지점까지 거리 (여기서 돌아서 후진으로 붙음)
PIN_ANGLE = 35.0           # 분류 핀 회전 각도 (도)
SO_REACH = 260.0           # SO-ARM이 베이스에서 몇 mm 떨어진 곳을 집을지 (클수록 선반이 길어짐)

WOOD = [0.72, 0.55, 0.38, 1]
WOOD_DARK = [0.55, 0.40, 0.27, 1]
WALL = [0.93, 0.91, 0.87, 1]
FLOOR = [0.88, 0.84, 0.78, 1]
BLACK = [0.05, 0.05, 0.05, 1]
WHITE = [0.97, 0.97, 0.97, 1]
GRAY = [0.6, 0.6, 0.6, 1]

RDK = globals()["SIM_CONNECTION"]
ROOT = Path(__file__).resolve().parent
if Path(RDK.getParam("PATH_OPENSTATION")).resolve() != ROOT or RDK.RunMode() != RUNMODE_SIMULATE:
    raise RuntimeError("ArUco_Store.rdk 복사본을 시뮬레이션 모드에서 열어주세요.")
with (ROOT / "markers.json").open(encoding="utf-8") as fp:
    MARKERS = {int(k): tuple(rows) for k, rows in json.load(fp).items()}
TAG_MM = 25.0
CELL = TAG_MM / 6  # 검은 테두리 1칸과 4 × 4 데이터 영역

try:   # 리눅스에서 API 호출마다 ~40ms 지연(Nagle)이 생겨 장면 만들기가 몇 분 걸리던 것을 1/5로 줄임
    import socket
    RDK.COM.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
except Exception:
    pass


# ----------------------------- 도우미 -----------------------------
def say(text):
    print(text)
    RDK.ShowMessage(text, False)   # 하단 상태바에 표시 (멈추지 않음)


def shade(color, k):
    return [min(1.0, c * k) for c in color[:3]] + [1]


def make_box(name, sx, sy, sz, color, parent=None, pose=None, absolute=True):
    """바닥 중심이 원점인 박스 생성 (움직이는 물체용. 배경은 Static 사용)"""
    x0, x1, y0, y1, z0, z1 = -sx / 2, sx / 2, -sy / 2, sy / 2, 0.0, sz
    v = [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
         [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]]
    faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
             (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    tris = [v[i] for f in faces for i in f]
    obj = RDK.AddShape(tris)
    obj.setName(name)
    obj.setColor(color)
    if parent is not None:
        obj.setParent(parent)
    if pose is not None:
        if absolute:
            obj.setPoseAbs(pose)
        else:
            obj.setPose(pose)
    return obj


def attach_tag(body, marker_id):
    # 택의 윗면까지 CH 안에 배치해 쌓인 옷과 겹치지 않게 한다.
    paper = make_box("SIM_ArUco_%02d" % marker_id, TAG_MM + 2*CELL, TAG_MM + 2*CELL,
                     0.2, WHITE, body, transl(0, 0, CH - 0.55), False)
    ink = make_box("SIM_Ink", TAG_MM, TAG_MM, 0.12, [0, 0, 0, 1],
                   paper, transl(0, 0, 0.2), False)
    for row, line in enumerate(MARKERS[marker_id]):
        for col, bit in enumerate(line):
            if bit == "1":
                make_box("SIM_Cell", CELL, CELL, 0.12, WHITE, ink,
                         transl((col-2.5)*CELL, (2.5-row)*CELL, 0.12), False)


def add_camera(cam_x, conv_y, tray_top):
    ref = RDK.AddFrame("SIM_InspectionMount")
    ref.setPoseAbs(transl(cam_x, conv_y, tray_top + 108) * rotx(math.pi))
    hide_axes(ref)
    # A graphics context must exist before Cam2D_Add, including after station reload.
    RDK.Render(True)
    camera = RDK.Cam2D_Add(ref, "FOV=40 FAR_LENGTH=350 SIZE=640x480 SNAPSHOT=640x480")
    camera.setName("SIM_ArUco_Camera")
    return camera


def capture(link, camera):
    data = link.Cam2D_Snapshot("", camera)
    if not data:
        raise RuntimeError("검수 카메라 영상이 없습니다.")
    frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise RuntimeError("카메라 영상 디코딩 실패")
    return frame


def jpeg(frame):
    ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 87])
    if not ok:
        raise RuntimeError("카메라 영상 인코딩 실패")
    return base64.b64encode(data).decode("ascii")


def inspect_camera(camera, expected):
    RDK.Render()
    time.sleep(0.18)
    frames = []
    for _ in range(3):
        frames.append(capture(RDK, camera))
        checkpoint()
        time.sleep(0.08)
    result, image = inspect(frames, expected)
    return dict(detected_marker_id=result["detected"], status=result["status"],
                frames=result["frames"], image=jpeg(image))


def make_cloth(name, kind, color, pose, marker_id):
    """옷과 장식, 택을 합쳐 한 벌 높이를 CH로 유지한다."""
    body = make_box(name, CW, CD, CH - 2.2, color, pose=pose)
    dark = shade(color, 0.72)

    def part(suffix, sx, sy, sz, c, x, y):
        make_box(name + "_" + suffix, sx, sy, sz * 0.30, c, parent=body,
                 pose=transl(x, y, CH - 2.2), absolute=False)

    if kind == "tshirt":
        part("목둘레", CW * 0.38, 5, 1.5, shade(color, 0.8), 0, CD / 2 - 5)
        part("소매접힘1", 2.5, CD * 0.85, 1, shade(color, 0.85), -CW / 2 + 7, 0)
        part("소매접힘2", 2.5, CD * 0.85, 1, shade(color, 0.85), CW / 2 - 7, 0)
        part("프린트", CW * 0.36, CD * 0.3, 1, [0.25, 0.35, 0.70, 1], 0, -2)
    elif kind == "hoodie":
        part("후드", CW * 0.55, CD * 0.32, 5, dark, 0, CD / 2 - CD * 0.16 - 1)
        part("끈1", 2, 9, 1, WHITE, -4, CD / 2 - CD * 0.32 - 6)
        part("끈2", 2, 9, 1, WHITE, 4, CD / 2 - CD * 0.32 - 6)
        part("주머니", CW * 0.34, 7, 1, dark, 0, -CD / 2 + 7)
    elif kind == "jeans":
        part("허리밴드", CW, 5, 1.5, shade(color, 1.25), 0, CD / 2 - 3)
        part("가운데솔기", 1.5, CD * 0.75, 1, dark, 0, -3)
        part("가죽패치", 8, 5, 1, [0.55, 0.35, 0.20, 1], CW / 2 - 9, CD / 2 - 10)
    elif kind == "knit":
        part("목둘레", CW * 0.4, 5, 1.5, dark, 0, CD / 2 - 5)
        for i in range(3):
            part("골지%d" % (i + 1), CW * 0.8, 2, 1, shade(color, 0.85), 0, -CD / 2 + 7 + i * 7)
    attach_tag(body, marker_id)
    return body


class Static:
    """움직이지 않는 배경(벽, 선반, 장식용 옷)을 색깔별로 모아 한 번에 만든다.
    박스마다 물체를 만들면 RoboDK와 수천 번 통신해서 몇 분씩 걸리기 때문."""

    def __init__(self):
        self.parts = {}

    def box(self, at, sx, sy, sz, color, dx=0.0, dy=0.0, dz=0.0):
        """at = (x, y, z, yaw) 기준 좌표. 그 로컬 (dx, dy, dz)에 바닥 중심이 오는 박스"""
        x0, y0, z0, yaw = at
        c, s = math.cos(yaw), math.sin(yaw)
        pts = []
        for lx, ly, lz in ((-sx / 2, -sy / 2, 0), (sx / 2, -sy / 2, 0), (sx / 2, sy / 2, 0), (-sx / 2, sy / 2, 0),
                           (-sx / 2, -sy / 2, sz), (sx / 2, -sy / 2, sz), (sx / 2, sy / 2, sz), (-sx / 2, sy / 2, sz)):
            px, py = lx + dx, ly + dy
            pts.append([x0 + c * px - s * py, y0 + s * px + c * py, z0 + lz + dz])
        faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
                 (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
        key = tuple(round(v, 3) for v in color[:3])
        self.parts.setdefault(key, []).extend(pts[i] for f in faces for i in f)

    def flush(self, name):
        for i, (col, tris) in enumerate(self.parts.items()):
            obj = RDK.AddShape(tris)
            obj.setName("%s_%02d" % (name, i))
            obj.setColor(list(col) + [1])
        self.parts = {}


def fold_row(st, at, xs, y, z, max_h, color, seed):
    """at 로컬 좌표의 x 위치들(xs)에 장식용 접힌 옷 더미 (같은 종류 옷이라 color 계열로 살짝씩 다르게)"""
    max_k = max(1, min(4, int(max_h // CH)))
    for j, x in enumerate(xs):
        k_n = 1 + (seed * 7 + j * 5) % max_k
        tone = 0.88 + 0.06 * ((seed + j) % 4)
        for k in range(k_n):
            st.box(at, CW, CD, CH - 0.6, shade(color, tone - 0.05 * (k % 2)), x, y, z + k * CH)


def spots(x_from, x_to, avoid=(), gap=50.0):
    """x_from~x_to 구간에 옷 더미 자리를 CW+10 간격으로. avoid 근처(gap 이내)는 비움"""
    pitch = CW + 10
    n = int((x_to - x_from) // pitch)
    if n <= 0:
        return []
    start = (x_from + x_to) / 2 - pitch * (n - 1) / 2
    xs = [start + pitch * j for j in range(n)]
    return [x for x in xs if all(abs(x - a) > gap for a in avoid)]


def make_display_half(st, at, length, depth, hs, color, seed, avoid=()):
    """진열 선반 반쪽 (로컬 x = 길이 방향, 앞면 = 로컬 -y = 통로 쪽). 아래 칸 2단 + 윗면에 같은 종류 옷.
    avoid: 윗면에서 SO-ARM이 집는 더미 자리(로컬 x) -> 장식 더미를 두지 않음"""
    t = 8
    for sx in (-1, 1):
        st.box(at, t, depth, hs, WOOD_DARK, sx * (length / 2 - t / 2), 0)
    st.box(at, length, t, hs + 60, WOOD, 0, depth / 2 - t / 2)       # 뒤판 (조금 높게)
    st.box(at, length - 2 * t, depth - t, t, WOOD, 0, -t / 2)          # 바닥판
    st.box(at, length, depth, t, WOOD_DARK, 0, 0, hs - t)             # 윗판
    inner = spots(-length / 2 + t + 4, length / 2 - t - 4)
    if hs > 70:
        mid = hs * 0.45
        st.box(at, length - 2 * t, depth - t, t, WOOD, 0, -t / 2, mid)
        fold_row(st, at, inner, -6, t, mid - t - 4, color, seed)
        fold_row(st, at, inner, -6, mid + t, hs - mid - 2 * t - 4, color, seed + 3)
    fold_row(st, at, spots(-length / 2 + t + 4, length / 2 - t - 4, avoid), 0, hs, 3 * CH, color, seed + 5)


def hide_axes(*items):
    """좌표축 표시 끄기 (화면이 화살표로 어지럽지 않게). 프레임·툴에만 쓴다
    (로봇에 쓰면 두 번째 값이 링크 표시 플래그라 로봇이 안 보일 수 있음)"""
    for it in items:
        try:
            it.setVisible(1, 0)
        except Exception:
            pass


def hide_all_axes(robots, frames):
    """장면을 다 만든 뒤 좌표축 화살표를 한꺼번에 끈다. 로봇은 형상(3D)만 보이게"""
    todo = list(frames)
    for r in robots:
        try:
            r.setVisible(1, 0x2AAAAAAA)     # VISIBLE_ROBOT_*_3D 비트만 (좌표축 REF, 플랜지 축 제외)
        except Exception:
            pass
        todo += [c for c in r.Childs() if c.Type() == ITEM_TYPE_TOOL]
    for c in RDK.ActiveStation().Childs():
        if c.Name().startswith("SIM_") and c.Type() == ITEM_TYPE_FRAME:
            todo.append(c)
    hide_axes(*todo)


def make_basket(name, cx, cy, sx, sy, h, color):
    f = RDK.AddFrame(name)
    hide_axes(f)
    f.setPose(transl(cx, cy, 0))
    t = 6
    make_box(name + "_바닥", sx, sy, t, color, parent=f, absolute=False, pose=transl(0, 0, 0))
    make_box(name + "_벽1", sx, t, h, color, parent=f, absolute=False, pose=transl(0, -sy / 2, 0))
    make_box(name + "_벽2", sx, t, h, color, parent=f, absolute=False, pose=transl(0, sy / 2, 0))
    make_box(name + "_벽3", t, sy, h, color, parent=f, absolute=False, pose=transl(-sx / 2, 0, 0))
    make_box(name + "_벽4", t, sy, h, color, parent=f, absolute=False, pose=transl(sx / 2, 0, 0))
    return f


def set_pin(pin, x, y, z, mode):
    """컨베이어(-x 방향으로 흐름) 끝의 분류 핀.
    mode='top': 벨트를 비스듬히 가로질러 옷을 위(+y)로 / 'bottom': 아래(-y)로 / 'rest': 벨트 가장자리에 붙어 대기"""
    target = {"top": (-math.radians(PIN_ANGLE), 0.0),
              "bottom": (math.radians(PIN_ANGLE), 0.0),
              "rest": (0.0, -55.0)}[mode]
    cur = getattr(pin, "_st", (0.0, -55.0))
    steps = 15
    for i in range(1, steps + 1):
        t = i / steps
        a = cur[0] + (target[0] - cur[0]) * t
        off = cur[1] + (target[1] - cur[1]) * t
        pin.setPoseAbs(transl(x, y + off, z) * rotz(a))
        time.sleep(ANIM_DT)
        checkpoint()
    pin._st = target


def cleanup():
    """SIM_ 항목 삭제. 트리를 위에서부터 내려가며 SIM_ 을 만나면 그 아래는 보지 않는다
    (부모를 지우면 자식도 같이 지워지므로)"""
    for cam in RDK.ItemList(ITEM_TYPE_CAMERA):
        if cam.Name() == "SIM_ArUco_Camera":
            RDK.Cam2D_Close(cam)
            if cam.Valid(True):
                cam.Delete()
    tops, todo = [], [RDK.ActiveStation()]
    while todo:
        for c in todo.pop().Childs():
            if c.Type() == ITEM_TYPE_TOOL:      # 로봇 툴은 지우지 않고 다시 쓴다
                continue                        # (툴을 지운 직후 새 툴을 만들면 RoboDK가 죽음)
            (tops if c.Name().startswith("SIM_") else todo).append(c)
    for it in tops:
        try:
            it.Delete()
        except Exception:
            pass


def find_robot(hints, prompt, exclude=None):
    if isinstance(hints, str):
        hints = (hints,)
    for hint in hints:
        for r in RDK.ItemList(ITEM_TYPE_ROBOT):
            if hint.lower() in r.Name().lower() and (exclude is None or r != exclude):
                return r
    r = RDK.ItemUserPick(prompt, ITEM_TYPE_ROBOT)
    if not r.Valid():
        raise Exception("로봇을 선택하지 않았습니다: " + prompt)
    return r


def base_frame(robot, name):
    p = robot.Parent()
    if p.Valid() and p.Type() == ITEM_TYPE_FRAME:
        return p
    f = RDK.AddFrame(name)
    robot.setParent(f)
    return f


def get_tool(robot, name):
    for t in robot.Childs():
        if t.Type() == ITEM_TYPE_TOOL:
            robot.setPoseTool(t)
            return t
    t = robot.AddTool(eye(4), name)
    robot.setPoseTool(t)
    return t


def ik(robot, pose, approx, dof):
    j = robot.SolveIK(pose, approx)
    jl = j.list() if hasattr(j, "list") else list(j)
    if len(jl) < dof:
        return None
    return jl[:dof]


def plan(robot, angles, reach=None):
    """홈 자세 근처에서 베이스 z축으로 돌린 위치들(angles, 도)이 모두 닿는 높이/거리를 찾는다.
    reach 를 주면 베이스에서 그 거리(mm)부터 먼저 시도한다.
    반환: home 관절, 기준 플랜지 자세, {key: (내려간 플랜지 자세, 내려간 관절, 위쪽 관절)}"""
    home = robot.JointsHome()
    dof = len(home.list())
    robot.setJoints(home)
    F0 = robot.SolveFK(home)
    p0 = F0.Pos()
    R0 = transl(-p0[0], -p0[1], -p0[2]) * F0          # 홈 자세의 회전만
    r = math.hypot(p0[0], p0[1])
    ux, uy = (p0[0] / r, p0[1] / r) if r > 1 else (1.0, 0.0)
    radii = [r + d for d in (0, 80, 150, -60)]
    if reach:
        radii = [reach, reach - 40, reach + 40, reach - 80] + radii
    for R in (rotx(math.pi), R0):                       # 먼저 그리퍼가 아래를 보는 자세 시도
        for rad in radii:
            for dz in (-100, -70, -40, -150, -200, -250, 0):
                ref = transl(ux * rad, uy * rad, p0[2] + dz) * R
                for s in (1.0, 0.8, 0.6, 0.45):
                    sols = {}
                    for key, ang in angles.items():
                        rz = rotz(math.radians(ang * s))
                        Fd = rz * ref
                        Fu = rz * transl(0, 0, 60) * ref
                        jd = ik(robot, Fd, home, dof)
                        ju = ik(robot, Fu, home, dof) if jd is not None else None
                        if jd is None or ju is None:
                            break
                        sols[key] = (Fd, jd, ju)
                    else:
                        return home, ref, sols
    raise Exception(robot.Name() + ": 닿는 위치를 찾지 못했습니다. 다른 로봇 모델로 바꿔 보세요.")


def lowered(robot, home, sol, depth):
    """sol(내려간 자세)보다 depth mm 아래를 집는 자세 (쌓인 옷의 아래 벌). IK 실패 시 원래 자세"""
    if depth <= 0:
        return sol
    Fd, jd, ju = sol
    F2 = transl(0, 0, -depth) * Fd
    j2 = ik(robot, F2, home, len(home.list()))
    return (F2, j2, ju) if j2 is not None else sol


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def xyyaw(x, y, yaw):
    return transl(x, y, 0) * rotz(yaw)


def ease(t):
    return t * t * (3 - 2 * t)


# ----------------------------- TurtleBot3 (차동 구동: 제자리 회전 + 직진/후진) -----------------------------
class Turtle:
    def __init__(self, frame, x, y, yaw):
        self.f, self.x, self.y, self.yaw = frame, x, y, yaw
        frame.setPose(xyyaw(x, y, yaw))

    def turn(self, yaw):
        d = wrap(yaw - self.yaw)
        n = int(abs(d) / TB_ANG)
        for i in range(1, n + 1):
            self.f.setPose(xyyaw(self.x, self.y, self.yaw + d * ease(i / n)))
            time.sleep(ANIM_DT)
            checkpoint()
        self.yaw = wrap(self.yaw + d)
        self.f.setPose(xyyaw(self.x, self.y, self.yaw))

    def go(self, x, y, reverse=False):
        dx, dy = x - self.x, y - self.y
        dist = math.hypot(dx, dy)
        if dist < 1:
            return
        self.turn(math.atan2(dy, dx) + (math.pi if reverse else 0.0))
        n = max(1, int(dist / TB_LIN))
        x0, y0 = self.x, self.y
        for i in range(1, n + 1):
            t = ease(i / n)
            self.f.setPose(xyyaw(x0 + dx * t, y0 + dy * t, self.yaw))
            time.sleep(ANIM_DT)
            checkpoint()
        self.x, self.y = x, y

    def route(self, pts):
        for p in pts:
            self.go(p[0], p[1])

    def dock(self, c):
        """정렬 지점까지 직진 -> c의 방향으로 돌기 -> 후진으로 붙기 (트레이가 뒤쪽)"""
        px, py = c[0] + TB_DOCK * math.cos(c[2]), c[1] + TB_DOCK * math.sin(c[2])
        self.go(px, py)
        self.turn(c[2])
        self.go(c[0], c[1], reverse=True)

    def undock(self, c):
        self.go(c[0] + TB_DOCK * math.cos(c[2]), c[1] + TB_DOCK * math.sin(c[2]))


def dock_pose(tray, base_xy):
    """트레이 중심이 tray 에 오도록 붙는 TurtleBot3 자세 (로봇 팔 반대쪽을 보고, 트레이가 팔 쪽)"""
    a = math.atan2(tray[1] - base_xy[1], tray[0] - base_xy[0])
    c = (tray[0] + 100 * math.cos(a), tray[1] + 100 * math.sin(a), a)
    pre = (c[0] + TB_DOCK * math.cos(a), c[1] + TB_DOCK * math.sin(a))
    return c, pre


def slide(obj, p_from, p_to, steps=60):
    """옷을 p_from -> p_to 로 미끄러뜨린다. 방향(yaw)은 유지"""
    R = obj.PoseAbs()
    p = R.Pos()
    R = transl(-p[0], -p[1], -p[2]) * R
    for i in range(1, steps + 1):
        t = i / steps
        obj.setPoseAbs(transl(p_from[0] + (p_to[0] - p_from[0]) * t,
                              p_from[1] + (p_to[1] - p_from[1]) * t,
                              p_from[2] + (p_to[2] - p_from[2]) * t) * R)
        time.sleep(ANIM_DT)
        checkpoint()


def pick_place(robot, tool, home, s_pick, s_place, obj, place_parent):
    def move(target):
        start = robot.Joints().list()
        end = target.list() if hasattr(target, "list") else target
        count = max(1, math.ceil(max(abs(a-b) for a,b in zip(start,end)) / 4))
        for n in range(1, count + 1):
            checkpoint()
            t = ease(n / count)
            robot.setJoints([a + (b-a)*t for a,b in zip(start,end)])
            time.sleep(ANIM_DT)
        checkpoint()

    move(home)
    move(s_pick[2])          # 위
    move(s_pick[1])          # 내려가기
    obj.setParentStatic(tool)       # 잡기
    move(s_pick[2])
    move(s_place[2])
    move(s_place[1])
    obj.setParentStatic(place_parent)  # 놓기
    move(s_place[2])
    move(home)


# ----------------------------- 스테이션 만들기 -----------------------------
def build():
    try:
        return build_scene()
    finally:
        RDK.Render(True)


def build_scene():
    station = RDK.ActiveStation()
    RDK.Render(False)
    cleanup()

    so = find_robot(SO_HINT, "SO-ARM 역할로 쓸 로봇을 선택하세요")
    db = find_robot(DOBOT_HINT, "Dobot 역할로 쓸 로봇을 선택하세요", exclude=so)
    if so == db:
        raise Exception("SO-ARM 역할과 Dobot 역할에 서로 다른 로봇이 필요합니다.")
    f_so = base_frame(so, "Base_SO101")
    f_db = base_frame(db, "Base_Dobot")
    if f_so == f_db:
        f_db = RDK.AddFrame("Base_Dobot")
        db.setParent(f_db)
    t_so = get_tool(so, "SIM_Tool_SO101")
    t_db = get_tool(db, "SIM_Tool_Dobot")
    H_so, H_db = so.PoseTool(), db.PoseTool()

    say("도달 가능한 위치 계산 중...")
    # SO-ARM: 선반 위쪽(+y)·아래쪽(-y) 두 자리에서 집어, 통로 쪽(+x) TurtleBot3 트레이에 놓는다
    home_so, ref_so, sol_so = plan(so, {"up": 90, "down": -90, "drop": 0}, reach=SO_REACH)
    # Dobot: 위쪽 TurtleBot3 트레이에서 집어, 아래쪽 컨베이어에 놓는다
    home_db, ref_db, sol_db = plan(db, {"pick": 90, "place": -90})

    # 두 로봇의 작업 높이(TCP)를 같게 맞추도록 받침대 높이 결정. 둘 다 홈 방향 = 월드 +x
    tcp_so, tcp_db = (ref_so * H_so).Pos(), (ref_db * H_db).Pos()
    T = max(TURTLE_TOP_MIN + CH, tcp_so[2], tcp_db[2])
    zb_so, zb_db = T - tcp_so[2], T - tcp_db[2]
    R_so = rotz(-math.atan2(tcp_so[1], tcp_so[0]))
    R_db = rotz(-math.atan2(tcp_db[1], tcp_db[0]))

    def rel(P, sols, key, H):
        return (P * sols[key][0] * H).Pos()

    # SO-ARM 하나(베이스 x=0, y=0) 기준 위치들 -> 선반 크기와 간격 결정
    P0 = transl(0, 0, zb_so) * R_so
    up, down, drop = rel(P0, sol_so, "up", H_so), rel(P0, sol_so, "down", H_so), rel(P0, sol_so, "drop", H_so)
    c_rel, pre_rel = dock_pose(drop, (0, 0))
    z_top = up[2] - CH                                    # 맨 위 옷의 바닥 높이
    n_stack = STACK
    while n_stack > 1 and z_top - (n_stack - 1) * CH < 40:
        n_stack -= 1
    hs = z_top - (n_stack - 1) * CH                       # 선반 윗면 높이
    sx_lo = min(-70.0, min(up[0], down[0]) - CD / 2 - 25)  # 선반 폭(x): 집는 자리를 덮게
    sx_hi = max(70.0, max(up[0], down[0]) + CD / 2 + 25)
    gap_y = 95.0                                          # 가운데 SO-ARM 받침대 자리
    L_half = max(abs(up[1]), abs(down[1])) + 3 * (CW + 10) + 30
    SP = max(750.0, pre_rel[0] + 130 + 70 + (-sx_lo))     # 선반 간격: 통로에서 TurtleBot3가 돌 수 있게

    st = Static()
    O = (0.0, 0.0, 0.0, 0.0)                              # 월드 좌표 그대로
    keys = list(PRODUCTS)
    arms, stacks = [], {}
    for i, key in enumerate(keys):
        label, mid_, kind, color = PRODUCTS[key]
        x = i * SP
        if i == 0:
            robot, tool, frame = so, t_so, f_so
        else:                                             # 원본을 복사해서 선반마다 1대씩
            frame = RDK.AddFrame("SIM_SOARM%d_베이스" % (i + 1))
            so.Copy()
            robot = RDK.Paste(frame)
            robot.setName("SIM_SOARM%d" % (i + 1))
            tool = get_tool(robot, "SIM_Tool_SO101")
        frame.setPoseAbs(transl(x, 0, zb_so) * R_so)
        hide_axes(frame, tool)
        robot.setSpeed(200, 120)
        robot.setJoints(home_so)
        st.box(O, 160, 160, zb_so, GRAY, x, 0)            # 받침대
        c = (x + c_rel[0], c_rel[1], c_rel[2])
        arms.append(dict(robot=robot, tool=tool, c=c, aisle=x + pre_rel[0], name="SO-ARM%d" % (i + 1)))

        # 진열 선반 (위/아래 반쪽). 로컬 x = 월드 +y, 앞면(로컬 -y) = 월드 +x 통로 쪽
        depth = sx_hi - sx_lo
        cx = x + (sx_lo + sx_hi) / 2
        stacks[key] = {}
        for half, sign in (("up", 1), ("down", -1)):
            cy = sign * (gap_y + L_half) / 2
            at = (cx, cy, 0.0, math.pi / 2)
            pick = up if half == "up" else down
            avoid = [pick[1] - cy]
            make_display_half(st, at, L_half - gap_y, depth, hs, color, seed=i * 3 + sign, avoid=avoid)
            st.box(at, 34, 2, 16, WHITE, avoid[0], -depth / 2 - 1, hs - 26)          # 가격표
            st.box(at, 10, 1, 10, color, avoid[0] - 9, -depth / 2 - 2.5, hs - 23)    # 색 표시
            stacks[key][half] = [make_cloth("SIM_상품_%s_%s%d (마커 %d)" % (label, half, k + 1, mid_), kind,
                                            color, transl(x + pick[0], pick[1], hs + k * CH) * rotz(math.pi / 2),
                                            marker_id=mid_)
                                 for k in range(n_stack)]   # 아래 -> 위 순서

    # ---- 가로 통로, 대기 자리, TurtleBot3 ----
    lane = -L_half - 230
    tray_top = T - CH
    wait = (arms[0]["aisle"], -L_half + 170, math.pi / 2)     # 첫 통로 아래쪽 (그림의 turtlebot 자리)
    st.box(O, 280, 280, 1, [0.75, 0.85, 0.95, 1], wait[0], wait[1], -0.5)
    tb_frame = RDK.AddFrame("SIM_TurtleBot3", station)
    hide_axes(tb_frame)
    make_box("SIM_TB3_본체", 260, 260, tray_top - 10, [0.25, 0.25, 0.28, 1], parent=tb_frame,
             absolute=False, pose=transl(0, 0, 0))
    make_box("SIM_TB3_트레이", 120, 120, 10, [0.85, 0.85, 0.85, 1], parent=tb_frame, absolute=False,
             pose=transl(-100, 0, tray_top - 10))
    make_box("SIM_TB3_라이다", 70, 70, 40, [0.1, 0.1, 0.1, 1], parent=tb_frame, absolute=False,
             pose=transl(40, 0, tray_top - 10))
    make_box("SIM_TB3_앞표시", 20, 120, 4, [0.95, 0.75, 0.1, 1], parent=tb_frame, absolute=False,
             pose=transl(120, 0, tray_top - 10))
    turtle = Turtle(tb_frame, *wait)

    # ---- Dobot: 가로 통로 아래. TurtleBot3가 위에서 후진으로 붙고, 아래 컨베이어로 옮김 ----
    Pd0 = transl(0, 0, zb_db) * R_db
    dpick, dplace = rel(Pd0, sol_db, "pick", H_db), rel(Pd0, sol_db, "place", H_db)
    c2_rel, pre2_rel = dock_pose(dpick, (0, 0))
    DX = arms[min(2, len(arms) - 1)]["aisle"] - pre2_rel[0]
    DY = lane - 60 - pre2_rel[1]
    f_db.setPoseAbs(transl(DX, DY, zb_db) * R_db)
    hide_axes(f_db, t_db)
    db.setSpeed(200, 120)
    db.setJoints(home_db)
    st.box(O, 180, 180, zb_db, GRAY, DX, DY)
    c2 = (DX + c2_rel[0], DY + c2_rel[1], c2_rel[2])
    pre2 = (DX + pre2_rel[0], DY + pre2_rel[1])
    q = (DX + dplace[0], DY + dplace[1], dplace[2])

    # ---- 컨베이어 (-x 방향으로 흐름) + 웹캠(검수 램프) + 끝단 핀 + 위/아래 바구니 ----
    conv_y = q[1]
    right_x = q[0] + 70
    left_x = right_x - CONV_LEN
    st.box(O, CONV_LEN, 120, tray_top, [0.2, 0.2, 0.2, 1], (left_x + right_x) / 2, conv_y)
    st.box(O, CONV_LEN, 4, 6, [0.85, 0.75, 0.2, 1], (left_x + right_x) / 2, conv_y - 62, tray_top - 6)
    st.box(O, CONV_LEN, 4, 6, [0.85, 0.75, 0.2, 1], (left_x + right_x) / 2, conv_y + 62, tray_top - 6)
    cam_x = q[0] - 330
    st.box(O, 20, 20, T + 120, GRAY, cam_x, conv_y + 100)                 # 웹캠 기둥
    st.box(O, 40, 120, 40, [0.1, 0.1, 0.1, 1], cam_x, conv_y + 40, T + 100)  # 웹캠
    lamp = make_box("SIM_검수램프", 26, 26, 18, GRAY, pose=transl(cam_x, conv_y + 100, T + 120))
    pin_x = left_x + 75
    pin = make_box("SIM_분류핀", 90, 8, 35, [0.95, 0.5, 0.1, 1], pose=transl(pin_x, conv_y - 55, tray_top))
    pin._st = (0.0, -55.0)
    bxs = left_x - 95
    by = {"top": conv_y + 150, "bottom": conv_y - 150}
    ok_color, ng_color = [0.55, 0.75, 0.95, 1], [0.95, 0.6, 0.6, 1]
    for side in ("top", "bottom"):
        ok = side == OK_BASKET
        make_basket("SIM_바구니_" + ("출고" if ok else "오류"), bxs, by[side], 170, 170, 110,
                    ok_color if ok else ng_color)

    # ---- 매장 바닥 + 벽 (뒤쪽 +y, 왼쪽 -x) ----
    x_lo = sx_lo - 450
    x_hi = max((len(arms) - 1) * SP + sx_hi + 450, right_x + 350)
    y_lo = min(conv_y - 400, DY - 300)
    y_hi = L_half + 350
    st.box(O, x_hi - x_lo, y_hi - y_lo, 2, FLOOR, (x_lo + x_hi) / 2, (y_lo + y_hi) / 2, -3)
    st.box(O, x_hi - x_lo, 20, 320, WALL, (x_lo + x_hi) / 2, y_hi + 10)
    st.box(O, 20, y_hi - y_lo, 320, WALL, x_lo - 10, (y_lo + y_hi) / 2)
    st.flush("SIM_매장")

    hide_all_axes([a["robot"] for a in arms] + [db], [f_so, f_db])
    RDK.Command("ShowCoords", 0)        # 좌표축 화살표 전체 끄기 (항목별로 끄는 건 이 버전에서 안 먹힘)
    RDK.Render(True)
    camera = add_camera(cam_x, conv_y, tray_top)
    return dict(camera=camera, arms=arms, home_so=home_so, sol_so=sol_so, db=db, t_db=t_db, home_db=home_db,
                sol_db=sol_db, stacks=stacks, n_stack=n_stack, turtle=turtle, lane=lane, wait=wait,
                c2=c2, pre2=pre2, q=q, conv_y=conv_y, cam_x=cam_x, pin=pin, pin_x=pin_x, left_x=left_x,
                bxs=bxs, by=by, tray_top=tray_top, lamp=lamp, station=station,
                basket_n={"top": 0, "bottom": 0})


# ----------------------------- 시나리오 실행 -----------------------------
def scene_state(s):
    tb = s["turtle"]
    prod = s["product"]
    pose = prod.PoseAbs()
    return dict(turtle=[tb.x, tb.y, tb.yaw], pose=[[pose[i, j] for j in range(4)] for i in range(4)],
                key=s["key"], pick=s["pick"], basket=s["basket_n"])


def restore_item(s, saved):
    step = saved["step"]
    tb = s["turtle"]
    tb.x, tb.y, tb.yaw = saved["turtle"]
    tb.f.setPose(xyyaw(tb.x, tb.y, tb.yaw))
    s["basket_n"] = saved["basket"]
    job = process_item(s, saved["key"], saved["pick"], saved)
    for _ in range(step):
        next(job)
    return job


def process_item(s, key, pick_key, saved=None):
    done = saved["step"] if saved else 0
    label, order_id = PRODUCTS[key][0], PRODUCTS[key][1]
    pick_label = PRODUCTS[pick_key][0]
    tb, lane, wait, c2, pre2 = s["turtle"], s["lane"], s["wait"], s["c2"], s["pre2"]
    arm = s["arms"][list(PRODUCTS).index(pick_key)]
    head = "[" + label + "]"

    slots = s["stacks"][pick_key]
    half = "up" if slots["up"] else "down"
    if not slots[half]:
        raise Exception(pick_label + " 재고가 선반에 없습니다 (STACK 을 늘리세요)")
    prod = slots[half].pop()
    s.update(product=prod, key=key, pick=pick_key)
    origin = prod.PoseAbs()
    if saved:
        if done in (2, 3):
            prod.setParentStatic(tb.f)
            prod.setPose(invH(xyyaw(tb.x, tb.y, tb.yaw)) * Mat(saved["pose"]))
        elif done >= 4:
            prod.setParentStatic(s["station"])
            prod.setPose(Mat(saved["pose"]))
    depth = (s["n_stack"] - 1 - len(slots[half])) * CH       # 맨 위에서 몇 벌 내려갔는지

    if done < 1:
        say("%s [Back -> TurtleBot3] navigate_shelf: %s 선반 통로로" % (head, pick_label))
        if abs(tb.x - arm["aisle"]) > 1:                          # 다른 통로면 가로 통로를 거쳐서
            tb.route([(tb.x, lane), (arm["aisle"], lane)])
        tb.dock(arm["c"])

    yield "navigate_shelf", {}
    if done < 2:
        say("%s [Back -> %s] pick: %s 한 벌 -> TurtleBot3 트레이" % (head, arm["name"], pick_label))
        pick_place(arm["robot"], arm["tool"], s["home_so"],
                   lowered(arm["robot"], s["home_so"], s["sol_so"][half], depth),
                   s["sol_so"]["drop"], prod, tb.f)

    yield "pick", {}
    if done < 3:
        say("%s [Back -> TurtleBot3] navigate_conveyor: Dobot 앞으로" % head)
        tb.undock(arm["c"])
        tb.route([(arm["aisle"], lane), (pre2[0], lane)])
        tb.dock(c2)

    yield "navigate_conveyor", {}
    if done < 4:
        say("%s [Back -> Dobot] unload: TurtleBot3 -> 컨베이어" % head)
        pick_place(s["db"], s["t_db"], s["home_db"], s["sol_db"]["pick"], s["sol_db"]["place"],
                   prod, s["station"])

    yield "unload", {}
    conv_y, cam_x, pin, pin_x, left_x = s["conv_y"], s["cam_x"], s["pin"], s["pin_x"], s["left_x"]
    s["lamp"].setColor(GRAY)
    start = prod.PoseAbs().Pos()
    z = start[2]
    if done < 5:
        say("%s [Back -> 컨베이어] inspect: 가동 + 주문 마커 ID %d 전달" % (head, order_id))
        slide(prod, start, (cam_x, conv_y, z))

        try:
            result = inspect_camera(s["camera"], order_id)
        except (RuntimeError, cv2.error) as err:
            print(err)
            result = dict(detected_marker_id=None, status="CAMERA ERROR", frames=[])
    else:
        result = saved.get("inspection", {})
    sort = yield "inspect", result
    if done < 6:
        detected, status = result["detected_marker_id"], result["status"]
        match = sort["matched"]
        if match != (detected == order_id):
            raise RuntimeError("서버 판정과 검수 ID가 다릅니다.")
        basket = OK_BASKET if match else ("bottom" if OK_BASKET == "top" else "top")
        side_kr = "위" if basket == "top" else "아래"
        if match:
            s["lamp"].setColor([0.2, 0.85, 0.3, 1])
            say("%s [OpenCV] 마커 %d 식별 -> 주문과 일치: sort 핀 -> %s 출고 바구니" % (head, detected, side_kr))
        else:
            s["lamp"].setColor([0.9, 0.1, 0.1, 1])
            say("%s [OpenCV] 마커 %s (%s) -> 주문(%d, %s)과 불일치: sort 핀 -> %s 오류 바구니" %
                (head, detected if detected is not None else "미검출", status, order_id, label, side_kr))
        for _ in range(45):
            checkpoint()
            time.sleep(ANIM_DT)
        set_pin(pin, pin_x, conv_y, s["tray_top"], basket)

        k = s["basket_n"][basket]                               # 바구니 안에서 겹치지 않게
        s["basket_n"][basket] += 1
        ox, oy = ((k % 3) - 1) * 45, ((k // 3) % 2) * 45 - 22
        sgn = 1 if basket == "top" else -1
        bx, byy = s["bxs"], s["by"][basket]
        slide(prod, (cam_x, conv_y, z), (pin_x + 50, conv_y, z), steps=35)
        slide(prod, (pin_x + 50, conv_y, z), (left_x, conv_y + sgn * 45, z), steps=25)   # 핀에 밀려 비스듬히
        slide(prod, (left_x, conv_y + sgn * 45, z), (bx + ox, byy + oy, z - 20), steps=15)
        slide(prod, (bx + ox, byy + oy, z - 20), (bx + ox, byy + oy, 8 + CH * (k // 6)), steps=15)  # 낙하
        set_pin(pin, pin_x, conv_y, s["tray_top"], "rest")
        say("%s [컨베이어 -> Back] 검수 결과: %s" % (head, "일치, 출고" if match else "검수 실패, 오류 바구니 배출"))

    else:
        match = True
    if match:
        yield "sort", {}
    if done < 7:
        say("%s [Back -> TurtleBot3] navigate_standby: 대기 자리로" % head)
        tb.undock(c2)
        tb.route([(pre2[0], lane), (wait[0], lane), (wait[0], wait[1])])
        tb.turn(wait[2])
        if not match:
            # 재처리할 때 DB 예약 수량과 선반 수량을 맞춘다.
            name, mid, kind, color = PRODUCTS[pick_key]
            slots[half].append(make_cloth(f"SIM_상품_{name}_보충", kind, color, origin, mid))
    yield "navigate_standby" if match else "sort", {}
