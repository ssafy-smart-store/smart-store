# -*- coding: utf-8 -*-
"""
주문부터 출고까지: 이종 로봇 협업 스마트 스토어 - RoboDK 시뮬레이션

시나리오 (시퀀스 다이어그램과 같은 순서)
  1. 웹 주문 접수
  2. TurtleBot3가 대기 위치 -> 진열대로 이동
  3. SO-101이 진열대에서 주문 상품을 집어 TurtleBot3에 적재
  4. TurtleBot3가 컨베이어로 이동
  5. Dobot이 TurtleBot3 위 상품을 컨베이어에 올림
  6. 컨베이어 가동 -> 웹캠이 ArUco 마커를 읽어 주문 상품과 비교
  7. 컨베이어 끝 핀 조작: 일치 -> 핀 오른쪽 -> 왼쪽(출고) 바구니 / 불일치 -> 핀 왼쪽 -> 오른쪽(오류) 바구니
  8. TurtleBot3 대기 위치 복귀

준비
  - RoboDK에 로봇 2대를 불러온다 (File > Open online library).
      * Dobot Magician
      * SO-101 역할 로봇: RoboDK 라이브러리에 SO-101이 없으므로 소형 6축 로봇 아무거나
        (예: UFACTORY Lite 6, Elephant myCobot 280 등). 이름에 "SO-101"이 들어가게 바꾸면 자동으로 찾는다.
  - TurtleBot3, 진열대, 상품, 컨베이어, 웹캠은 스크립트가 박스로 만든다 (이름이 SIM_ 으로 시작).
  - 다시 실행하면 SIM_ 항목을 지우고 새로 만든다.

실행
  - RoboDK: Program > Add Python Program -> 이 코드 붙여넣기 -> 우클릭 Run Python Script
  - 또는 RoboDK를 켜 둔 상태에서 PC 터미널: pip install robodk 후 python 이 파일
"""
from robodk.robolink import *
from robodk.robomath import *
import math
import time

# ----------------------------- 설정 -----------------------------
ORDER = "B"            # 웹에서 주문한 상품 (A / B / C)
WRONG_PICK = False     # True: 일부러 다른 상품을 집어 '불일치' 장면 시연
PRODUCTS = {           # 상품: (ArUco 마커 ID, 색 RGBA)
    "A": (1, [0.90, 0.30, 0.30, 1]),
    "B": (2, [0.30, 0.55, 0.95, 1]),
    "C": (3, [0.95, 0.80, 0.25, 1]),
}
SO_HINT = "SO-101"         # SO-101 역할 로봇 이름에 들어간 글자
DOBOT_HINT = "Magician"    # Dobot 이름에 들어간 글자
BOX = 30.0                 # 상품 한 변 (mm)
TURTLE_TOP_MIN = 150.0     # TurtleBot3 트레이 최소 높이 (mm)
DOBOT_X = 1400.0           # Dobot 설치 위치 (월드 x, mm)
ANIM_DT = 0.02             # 애니메이션 프레임 간격 (s)
PIN_ANGLE = 35.0           # 핀 회전 각도 (도)
OK_BASKET = "left"         # 일치 상품이 떨어질 바구니 (left / right). 핀은 반대쪽으로 둔다

RDK = Robolink()


# ----------------------------- 도우미 -----------------------------
def say(text):
    print(text)
    RDK.ShowMessage(text, False)   # 하단 상태바에 표시 (멈추지 않음)


def make_box(name, sx, sy, sz, color, parent=None, pose=None, absolute=True):
    """바닥 중심이 원점인 박스 생성"""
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


def make_basket(name, cx, cy, sx, sy, h, color):
    f = RDK.AddFrame(name)
    f.setPose(transl(cx, cy, 0))
    t = 6
    make_box(name + "_바닥", sx, sy, t, color, parent=f, absolute=False, pose=transl(0, 0, 0))
    make_box(name + "_벽1", sx, t, h, color, parent=f, absolute=False, pose=transl(0, -sy / 2, 0))
    make_box(name + "_벽2", sx, t, h, color, parent=f, absolute=False, pose=transl(0, sy / 2, 0))
    make_box(name + "_벽3", t, sy, h, color, parent=f, absolute=False, pose=transl(-sx / 2, 0, 0))
    make_box(name + "_벽4", t, sy, h, color, parent=f, absolute=False, pose=transl(sx / 2, 0, 0))
    return f


def set_pin(pin, x, y, z, side):
    """side='right': 핀이 벨트 오른쪽(+x)에 붙어 상품을 왼쪽(-x)으로 밀어냄 / 'left'는 반대"""
    sign = 1 if side == "right" else -1
    target = math.radians(-sign * PIN_ANGLE)
    cur = getattr(pin, "_ang", 0.0)
    steps = 15
    for i in range(1, steps + 1):
        a = cur + (target - cur) * i / steps
        pin.setPoseAbs(transl(x + sign * 50, y, z) * rotz(a))
        time.sleep(ANIM_DT)
    pin._ang = target


def cleanup():
    for it in RDK.ItemList():
        try:
            if it.Valid() and it.Name().startswith("SIM_"):
                it.Delete()
        except Exception:
            pass


def find_robot(hint, prompt, exclude=None):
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


def plan(robot, angles):
    """홈 자세 근처에서 베이스 z축으로 돌린 위치들(angles, 도)이 모두 닿는 높이/거리를 찾는다.
    반환: home 관절, 기준 플랜지 자세, {key: (내려간 플랜지 자세, 내려간 관절, 위쪽 관절)}"""
    home = robot.JointsHome()
    dof = len(home.list())
    robot.setJoints(home)
    F0 = robot.SolveFK(home)
    p0 = F0.Pos()
    R0 = transl(-p0[0], -p0[1], -p0[2]) * F0          # 홈 자세의 회전만
    r = math.hypot(p0[0], p0[1])
    ux, uy = (p0[0] / r, p0[1] / r) if r > 1 else (1.0, 0.0)
    for R in (rotx(math.pi), R0):                       # 먼저 그리퍼가 아래를 보는 자세 시도
        for dr in (0, 80, 150, -60):
            for dz in (-100, -70, -40, -150, 0):
                ref = transl(p0[0] + ux * dr, p0[1] + uy * dr, p0[2] + dz) * R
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


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def xyyaw(x, y, yaw):
    return transl(x, y, 0) * rotz(yaw)


def move_turtle(frame, path):
    """path: [(x, y, yaw), ...] 를 순서대로 부드럽게 이동"""
    cur = path[0]
    for nxt in path[1:]:
        dist = math.hypot(nxt[0] - cur[0], nxt[1] - cur[1])
        dyaw = wrap(nxt[2] - cur[2])
        steps = max(10, int(dist / 12), int(abs(dyaw) / 0.06))
        for i in range(1, steps + 1):
            t = i / steps
            frame.setPose(xyyaw(cur[0] + (nxt[0] - cur[0]) * t,
                                cur[1] + (nxt[1] - cur[1]) * t,
                                cur[2] + dyaw * t))
            time.sleep(ANIM_DT)
        cur = (nxt[0], nxt[1], cur[2] + dyaw)


def slide(obj, p_from, p_to, steps=60):
    for i in range(1, steps + 1):
        t = i / steps
        obj.setPoseAbs(transl(p_from[0] + (p_to[0] - p_from[0]) * t,
                              p_from[1] + (p_to[1] - p_from[1]) * t,
                              p_from[2] + (p_to[2] - p_from[2]) * t))
        time.sleep(ANIM_DT)


def pick_place(robot, tool, home, s_pick, s_place, obj, place_parent):
    robot.MoveJ(home)
    robot.MoveJ(s_pick[2])          # 위
    robot.MoveJ(s_pick[1])          # 내려가기
    obj.setParentStatic(tool)       # 잡기
    robot.MoveJ(s_pick[2])
    robot.MoveJ(s_place[2])
    robot.MoveJ(s_place[1])
    obj.setParentStatic(place_parent)  # 놓기
    robot.MoveJ(s_place[2])
    robot.MoveJ(home)


# ----------------------------- 스테이션 만들기 -----------------------------
def build():
    station = RDK.ActiveStation()
    cleanup()
    RDK.Render(False)

    so = find_robot(SO_HINT, "SO-101 역할로 쓸 로봇을 선택하세요")
    db = find_robot(DOBOT_HINT, "Dobot 역할로 쓸 로봇을 선택하세요", exclude=so)
    if so == db:
        raise Exception("SO-101 역할과 Dobot 역할에 서로 다른 로봇이 필요합니다.")
    f_so = base_frame(so, "Base_SO101")
    f_db = base_frame(db, "Base_Dobot")
    if f_so == f_db:
        f_db = RDK.AddFrame("Base_Dobot")
        db.setParent(f_db)
    t_so = get_tool(so, "SIM_Tool_SO101")
    t_db = get_tool(db, "SIM_Tool_Dobot")
    H_so, H_db = so.PoseTool(), db.PoseTool()

    say("도달 가능한 위치 계산 중...")
    home_so, ref_so, sol_so = plan(so, {"A": 40, "B": 60, "C": 80, "drop": -60})
    home_db, ref_db, sol_db = plan(db, {"pick": 60, "place": -60})

    # 두 로봇의 작업 높이(TCP)를 같게 맞추도록 받침대 높이 결정
    tcp_so, tcp_db = (ref_so * H_so).Pos(), (ref_db * H_db).Pos()
    T = max(TURTLE_TOP_MIN + BOX, tcp_so[2], tcp_db[2])
    zb_so, zb_db = T - tcp_so[2], T - tcp_db[2]
    th_so = math.atan2(tcp_so[1], tcp_so[0])
    th_db = math.atan2(tcp_db[1], tcp_db[0])
    P_so = transl(0, 0, zb_so) * rotz(-th_so)                  # 홈 방향 = 월드 +x
    P_db = transl(DOBOT_X, 0, zb_db) * rotz(math.pi - th_db)   # 홈 방향 = 월드 -x (SO-101 쪽)
    f_so.setPoseAbs(P_so)
    f_db.setPoseAbs(P_db)

    def world(P, sols, key, H):
        return (P * sols[key][0] * H).Pos()

    gray, dark, light = [0.6, 0.6, 0.6, 1], [0.25, 0.25, 0.28, 1], [0.85, 0.85, 0.85, 1]
    if zb_so > 1:
        make_box("SIM_받침대_SO101", 160, 160, zb_so, gray, pose=transl(0, 0, 0))
    if zb_db > 1:
        make_box("SIM_받침대_Dobot", 180, 180, zb_db, gray, pose=transl(DOBOT_X, 0, 0))

    # 진열대 + 상품 (윗면 중심 = 로봇 TCP 위치)
    products = {}
    for key, (mid, color) in PRODUCTS.items():
        w = world(P_so, sol_so, key, H_so)
        make_box("SIM_진열대_" + key, 70, 70, w[2] - BOX, light, pose=transl(w[0], w[1], 0))
        prod = make_box("SIM_상품_%s (마커 %d)" % (key, mid), BOX, BOX, BOX, color,
                        pose=transl(w[0], w[1], w[2] - BOX))
        make_box("SIM_마커_%d" % mid, 20, 20, 1, [0.05, 0.05, 0.05, 1], parent=prod,
                 pose=transl(0, 0, BOX), absolute=False)
        products[key] = prod

    # TurtleBot3 (트레이 = SO-101 drop / Dobot pick 위치)
    d1 = world(P_so, sol_so, "drop", H_so)
    d2 = world(P_db, sol_db, "pick", H_db)
    a1 = math.atan2(d1[1], d1[0])
    a2 = math.atan2(d2[1], d2[0] - DOBOT_X)
    c1 = (d1[0] + 100 * math.cos(a1), d1[1] + 100 * math.sin(a1), a1)
    c2 = (d2[0] + 100 * math.cos(a2), d2[1] + 100 * math.sin(a2), a2)
    lane = min(c1[1], c2[1]) - 300
    wait = (c1[0] + 150, lane, 0.0)
    tray_top = T - BOX
    turtle = RDK.AddFrame("SIM_TurtleBot3", station)
    turtle.setPose(xyyaw(*wait))
    make_box("SIM_TB3_본체", 260, 260, tray_top - 10, dark, parent=turtle, absolute=False,
             pose=transl(0, 0, 0))
    make_box("SIM_TB3_트레이", 120, 120, 10, light, parent=turtle, absolute=False,
             pose=transl(-100, 0, tray_top - 10))
    make_box("SIM_TB3_라이다", 70, 70, 40, [0.1, 0.1, 0.1, 1], parent=turtle, absolute=False,
             pose=transl(40, 0, tray_top - 10))

    # 컨베이어 + 웹캠 + 끝단 핀 + 바구니 2개 (컨베이어 진행 방향 = 월드 +y, 왼쪽 = -x)
    q = world(P_db, sol_db, "place", H_db)
    conv_len = 620
    make_box("SIM_컨베이어", 120, conv_len, tray_top, [0.2, 0.2, 0.2, 1],
             pose=transl(q[0], q[1] - 60 + conv_len / 2, 0))
    cam_y = q[1] + 280
    end_y = q[1] - 60 + conv_len
    make_box("SIM_웹캠_기둥", 20, 20, T + 120, gray, pose=transl(q[0] + 100, cam_y, 0))
    make_box("SIM_웹캠", 90, 40, 40, [0.1, 0.1, 0.1, 1], pose=transl(q[0] + 55, cam_y, T + 100))
    pin_y = end_y - 70
    pin = make_box("SIM_분류핀", 8, 90, 35, [0.95, 0.5, 0.1, 1], pose=transl(q[0], pin_y, tray_top))
    pin._ang = 0.0
    bx = 170
    make_basket("SIM_바구니_왼쪽", q[0] - bx, end_y + 60, 170, 170, 110, [0.55, 0.75, 0.95, 1])
    make_basket("SIM_바구니_오른쪽", q[0] + bx, end_y + 60, 170, 170, 110, [0.95, 0.6, 0.6, 1])

    RDK.Render(True)
    for r in (so, db):
        r.setSpeed(200, 120)
        r.setJoints(r.JointsHome())

    return dict(so=so, db=db, t_so=t_so, t_db=t_db, home_so=home_so, home_db=home_db,
                sol_so=sol_so, sol_db=sol_db, products=products, turtle=turtle,
                c1=c1, c2=c2, lane=lane, wait=wait, q=q, cam_y=cam_y, station=station,
                pin=pin, pin_y=pin_y, end_y=end_y, bx=bx, tray_top=tray_top)


# ----------------------------- 시나리오 실행 -----------------------------
def run(s):
    order_id = PRODUCTS[ORDER][0]
    pick_key = ORDER
    if WRONG_PICK:
        pick_key = [k for k in PRODUCTS if k != ORDER][0]
    prod = s["products"][pick_key]

    say("[웹] 주문 접수: 상품 %s (마커 ID %d)" % (ORDER, order_id))
    time.sleep(1.0)

    say("[Back -> TurtleBot3] 진열대로 이동")
    c1, c2, lane, wait = s["c1"], s["c2"], s["lane"], s["wait"]
    move_turtle(s["turtle"], [wait, (c1[0], lane, math.pi / 2), c1])

    say("[Back -> SO-101] 상품 %s picking -> TurtleBot3 적재" % pick_key)
    pick_place(s["so"], s["t_so"], s["home_so"], s["sol_so"][pick_key], s["sol_so"]["drop"],
               prod, s["turtle"])

    say("[Back -> TurtleBot3] 컨베이어로 이동")
    move_turtle(s["turtle"], [c1, (c1[0], lane, 0.0), (c2[0], lane, 0.0), c2])

    say("[Back -> Dobot] 하역: TurtleBot3 -> 컨베이어")
    pick_place(s["db"], s["t_db"], s["home_db"], s["sol_db"]["pick"], s["sol_db"]["place"],
               prod, s["station"])

    say("[Back -> 컨베이어] 가동 + 주문 마커 ID %d 전달" % order_id)
    q, cam_y, pin, pin_y, end_y, bx = s["q"], s["cam_y"], s["pin"], s["pin_y"], s["end_y"], s["bx"]
    start = prod.PoseAbs().Pos()
    z = start[2]
    slide(prod, start, (q[0], cam_y, z))

    detected = PRODUCTS[pick_key][0]
    match = (detected == order_id)
    basket = OK_BASKET if match else ("right" if OK_BASKET == "left" else "left")
    pin_side = "right" if basket == "left" else "left"     # 핀 오른쪽 -> 왼쪽 바구니
    if match:
        prod.setColor([0.2, 0.8, 0.3, 1])
        say("[웹캠] 마커 %d 식별 -> 주문과 일치: 핀 %s -> %s 바구니(출고)" %
            (detected, "오른쪽" if pin_side == "right" else "왼쪽", "왼쪽" if basket == "left" else "오른쪽"))
    else:
        prod.setColor([0.9, 0.1, 0.1, 1])
        say("[웹캠] 마커 %d 식별 -> 주문(%d)과 불일치: 핀 %s -> %s 바구니(오류)" %
            (detected, order_id, "오른쪽" if pin_side == "right" else "왼쪽", "왼쪽" if basket == "left" else "오른쪽"))
    set_pin(pin, q[0], pin_y, s["tray_top"], pin_side)

    bxs = -bx if basket == "left" else bx
    slide(prod, (q[0], cam_y, z), (q[0], pin_y - 50, z), steps=30)
    slide(prod, (q[0], pin_y - 50, z), (q[0] + bxs * 0.5, end_y, z), steps=25)      # 핀에 밀려 비스듬히
    slide(prod, (q[0] + bxs * 0.5, end_y, z), (q[0] + bxs, end_y + 60, z - 20), steps=15)
    slide(prod, (q[0] + bxs, end_y + 60, z - 20), (q[0] + bxs, end_y + 60, 8), steps=15)  # 바구니로 낙하
    say("[컨베이어 -> Back] 검수 결과: %s" % ("일치, 출고 완료" if match else "불일치, 관리자 화면 오류 알림"))
    time.sleep(0.8)

    say("[Back -> TurtleBot3] 대기 위치 복귀")
    move_turtle(s["turtle"], [c2, (c2[0], lane, math.pi), wait])
    say("시뮬레이션 완료")


if __name__ == "__main__":
    st = build()
    run(st)
