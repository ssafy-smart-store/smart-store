# -*- coding: utf-8 -*-
"""
자동차 부품 SPS(Set Parts Supply) 키팅 셀 - RoboDK 시뮬레이션

혼류 생산 라인에 차종별 부품 키트를 공급하고, 라인 투입 전에 오품을 걸러낸다.
실물은 SO-ARM 1대(키팅 스테이션 1셀)이고, 여기서는 랙마다 SO-ARM을 둔 확장 모습을 보여준다.

공장 배치 (위에서 본 모습)
    [랙]  [랙]  [랙]  [랙]          <- SPS 존: 부품 랙 4개. 랙마다 SO-ARM 1대 (부품 종류별 랙)
     |SO   |SO   |SO   |SO           TurtleBot3(AMR)는 랙 사이 통로와 아래 가로 통로로 다닌다
    ====================== AMR 통로
    [불량 격리함]       [Dobot]
        \\ [ 컨베이어 <-- ]          Dobot이 오른쪽 끝에 올리면 왼쪽으로 흘러가 카메라 검사 후
    [라인 공급 대차]                  끝단 핀이 정상(아래 대차) / 오품(위 격리함)으로 보낸다
    [차체]-[차체]-[차체] <- 조립 라인 (혼류: 차종이 섞여서 흘러옴)

시나리오 (작업지시 1건마다 아래 반복)
  1. MES 작업지시 접수 (예: WO-001 아반떼 HEV) -> BOM으로 필요한 부품 목록 결정
  2. 밀크런: TurtleBot3가 필요한 부품의 랙만 차례로 들르고, 그 랙의 SO-ARM이 부품을 키트 트레이 칸에 담는다
  3. TurtleBot3가 Dobot 앞으로 이동
  4. Dobot이 키트 부품을 하나씩 컨베이어에 투입
  5. 카메라가 부품 ArUco 마커를 읽어 작업지시(BOM)와 비교 (램프: 초록 일치 / 빨강 오품)
  6. 끝단 핀: 일치 -> 라인 공급 대차 / 오품 -> 불량 격리함
  7. 오품이 있으면 그 부품만 다시 밀크런 (재작업)
  8. 키트가 다 맞으면 차체에 투입하고 조립 라인 1피치 전진, TurtleBot3 대기 자리 복귀

  MIX_UP 을 켜 두면 HEV 브래킷 랙 맨 위에 가솔린 브래킷이 잘못 적치되어 있어, 5~7번의 오품 검출 장면이 나온다.

준비
  - RoboDK에 로봇 2대를 불러온다 (File > Open online library).
      * Dobot Magician
      * SO-ARM 역할 소형 6축 로봇 (예: UFACTORY Lite 6, Elephant myCobot 280).
        이름에 SO-101 / Lite6 / myCobot 이 들어가면 자동으로 찾는다. 랙 수만큼 스크립트가 복사한다.
    최종프로젝트.rdk 에는 둘 다 들어 있다.
  - 나머지(공장 바닥, 랙, 부품, TurtleBot3, 컨베이어, 카메라, 대차, 조립 라인, 차체)는 스크립트가 만든다
    (이름이 SIM_ 으로 시작). 다시 실행하면 SIM_ 항목을 지우고 새로 만든다 (옷 매장 시뮬레이션 장면도 지워짐).
  - 공용 도우미(TurtleBot3 주행, IK 계획, 컨베이어 분류 핀 등)는 같은 폴더의 smart_store_scenario.py 에서 가져온다.

실행
  - 최종프로젝트.rdk 를 연 뒤 같은 폴더의 SPS_공장_시뮬레이션_실행.py 를 RoboDK 창에 끌어다 놓고
    트리에 생긴 항목을 더블클릭.
  - 또는 RoboDK를 켜 둔 상태에서 터미널:
    cd ~/smart-store/robodk && PYTHONPATH=~/RoboDK/Python python3 sps_factory_scenario.py
"""
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from robodk.robomath import transl, rotz  # noqa: E402
from smart_store_scenario import (RDK, TB_DOCK, BLACK, WHITE, GRAY, say, shade, make_box, Static,  # noqa: E402
                                  hide_axes, hide_all_axes, make_basket, set_pin, cleanup, find_robot,
                                  base_frame, get_tool, plan, lowered, ease, Turtle, slide, pick_place)

# ----------------------------- 설정 -----------------------------
PARTS = {   # 랙 순서(왼쪽부터) = 이 순서. 키: (표시 이름, ArUco 마커 ID, 색 RGBA)
    "bracket_gas": ("엔진 브래킷(가솔린)", 10, [0.72, 0.74, 0.78, 1]),   # 마커 10~12 = 백엔드 상품 A/B/C
    "bracket_hev": ("모터 브래킷(HEV)", 11, [0.22, 0.45, 0.85, 1]),
    "sunroof":     ("썬루프 모듈",       12, [0.25, 0.25, 0.28, 1]),
    "harness":     ("고전압 하네스",     13, [0.97, 0.52, 0.12, 1]),   # 시뮬레이션 전용 (백엔드에 아직 없음)
}
MODELS = {  # 차종: (표시 이름, BOM 부품 목록, 차체 색, 썬루프 여부)
    "gas":    ("아반떼 가솔린",          ["bracket_gas"],            [0.92, 0.92, 0.94, 1], False),
    "hev":    ("아반떼 HEV",             ["bracket_hev", "harness"], [0.35, 0.55, 0.85, 1], False),
    "gas_sr": ("아반떼 가솔린+썬루프",   ["bracket_gas", "sunroof"], [0.75, 0.15, 0.18, 1], True),
}
WORK_ORDERS = ["hev", "gas_sr", "gas"]      # 생산 순서 (혼류). 차종당 부품 최대 3개 (키트 칸 수)
MIX_UP = ("bracket_hev", "bracket_gas")     # (랙, 잘못 섞인 부품): 그 랙 맨 위에 다른 부품 적치 -> 오품 장면. None 이면 정상
SO_HINT = ("SO-101", "Lite6", "myCobot")
DOBOT_HINT = "Magician"
PW, PD, PH = 40.0, 34.0, 22.0   # 부품 상자 크기 (가로, 세로, 높이 mm)
STACK = 3                  # 랙 피킹 자리마다 쌓아 둘 부품 수 (SO-ARM 하나에 위/아래 두 자리)
TURTLE_TOP_MIN = 150.0     # TurtleBot3 트레이 최소 높이 (mm)
CONV_LEN = 800.0           # 컨베이어 길이 (mm)
OK_SIDE = "bottom"         # 정상 부품이 갈 쪽 (bottom = 조립 라인 쪽 대차)
SO_REACH = 260.0           # SO-ARM이 베이스에서 몇 mm 떨어진 곳을 집을지
SLOTS = (-145.0, -100.0, -55.0)   # 키트 트레이 칸 위치 (TurtleBot3 로컬 x, 뒤쪽이 -)
LINE_H = 90.0              # 조립 라인 컨베이어 높이
PITCH = 520.0              # 조립 라인 차체 간격
CAR_SPOTS = [(-135, -35), (-135, 35), (148, 0)]   # 차체 위 부품 투입 자리 (본넷 2, 트렁크 1)

FLOOR = [0.62, 0.64, 0.66, 1]
WALL = [0.85, 0.86, 0.88, 1]
ZONE_SPS = [0.56, 0.66, 0.78, 1]
ZONE_LINE = [0.58, 0.70, 0.60, 1]
YELLOW = [0.98, 0.80, 0.10, 1]
RACK_POST = [0.15, 0.30, 0.60, 1]
RACK_BEAM = [0.95, 0.50, 0.10, 1]
DECK = [0.70, 0.70, 0.72, 1]
BIN = [0.20, 0.40, 0.75, 1]
GREEN = [0.2, 0.85, 0.3, 1]
RED = [0.9, 0.1, 0.1, 1]


# ----------------------------- 도우미 -----------------------------
def wo_id(k):
    return "WO-%03d" % (k + 1)


def make_part(name, key, pose):
    """부품 상자 (바닥 중심이 원점). 윗면에 라벨과 ArUco 마커(검은 사각형)"""
    color = PARTS[key][2]
    body = make_box(name, PW, PD, PH, color, pose=pose)
    make_box(name + "_라벨", PW * 0.8, 6, 1, WHITE, parent=body, absolute=False, pose=transl(0, -PD / 2 + 5, PH))
    make_box(name + "_ArUco", 14, 14, 1, BLACK, parent=body, absolute=False,
             pose=transl(PW / 2 - 10, PD / 2 - 10, PH))
    return body


def spots(x_from, x_to, pitch, avoid=None, gap=45.0):
    n = int((x_to - x_from) // pitch)
    if n <= 0:
        return []
    start = (x_from + x_to) / 2 - pitch * (n - 1) / 2
    xs = [start + pitch * j for j in range(n)]
    return [x for x in xs if avoid is None or abs(x - avoid) > gap]


def make_rack_half(st, at, length, depth, hs, color, seed, pick):
    """부품 랙 반쪽 (로컬 x = 길이 방향, 앞면 = 로컬 -y = 통로 쪽). 아래 칸에 부품 상자(빈),
    윗면 pick=(로컬 x, 로컬 y) 자리는 SO-ARM이 집는 곳 (노란 표시판)"""
    t = 10
    for sx in (-1, 1):
        for sy in (-1, 1):
            st.box(at, t, t, hs + 40, RACK_POST, sx * (length / 2 - t / 2), sy * (depth / 2 - t / 2))
    levels = [0.0] + ([hs * 0.45] if hs > 90 else [])
    decks = levels + [hs - t]
    for z in decks:
        st.box(at, length, depth, t, DECK, 0, 0, z)
        st.box(at, length, 4, 14, RACK_BEAM, 0, -depth / 2 - 2, max(0.0, z - 4))
    inner = spots(-length / 2 + t + 6, length / 2 - t - 6, PW + 18)
    for i, z0 in enumerate(levels):
        bh = min(45.0, decks[i + 1] - z0 - t - 6)
        if bh < 15:
            continue
        for j, x in enumerate(inner):
            st.box(at, PW + 12, depth - 16, bh, BIN, x, 0, z0 + t)
            st.box(at, PW - 4, PD - 4, 4, shade(color, 0.9 + 0.05 * ((seed + j) % 3)), x, 0, z0 + t + bh - 6)
    st.box(at, PW + 14, PD + 14, 2, YELLOW, pick[0], pick[1], hs)          # 피킹 위치 표시
    for j, x in enumerate(spots(-length / 2 + t + 6, length / 2 - t - 6, PW + 18, avoid=pick[0])):
        st.box(at, PW + 8, depth - 20, 30, BIN, x, 0, hs)
        st.box(at, PW - 6, PD - 6, 4, shade(color, 0.95), x, 0, hs + 26)


def dock_slot(target, base_xy, sx):
    """키트 트레이의 sx 칸이 target 아래 오도록 붙는 TurtleBot3 자세와 정렬 지점.
    로봇 팔 반대쪽을 보고 후진으로 붙는다 (트레이가 팔 쪽)"""
    a = math.atan2(target[1] - base_xy[1], target[0] - base_xy[0])
    k = -sx
    c = (target[0] + k * math.cos(a), target[1] + k * math.sin(a), a)
    pre = (c[0] + TB_DOCK * math.cos(a), c[1] + TB_DOCK * math.sin(a))
    return c, pre


def creep(tb, c):
    """도킹한 채로 앞뒤로만 조금 움직여 다른 칸을 맞춘다"""
    d = (c[0] - tb.x) * math.cos(tb.yaw) + (c[1] - tb.y) * math.sin(tb.yaw)
    if abs(d) < 1:
        return
    tb.go(c[0], c[1], reverse=d < 0)
    tb.turn(c[2])


def make_car(name, mkey, x, y):
    label, bom, color, sunroof = MODELS[mkey]
    f = RDK.AddFrame(name)
    hide_axes(f)
    f.setPose(transl(x, y, 0))
    z = LINE_H

    def part(suffix, sx, sy, sz, c, px, py, pz):
        make_box(name + "_" + suffix, sx, sy, sz, c, parent=f, absolute=False, pose=transl(px, py, pz))

    part("스키드", 400, 120, 20, [0.40, 0.40, 0.42, 1], 0, 0, z)
    part("하부", 380, 170, 55, color, 0, 0, z + 20)
    part("캐빈", 180, 150, 55, shade(color, 0.95), 15, 0, z + 75)
    part("유리", 182, 152, 26, [0.20, 0.25, 0.30, 1], 15, 0, z + 90)
    if sunroof:
        part("썬루프", 90, 100, 2, BLACK, 15, 0, z + 130)
    for wx in (-120, 120):
        for wy in (-1, 1):
            part("바퀴%d%d" % (wx > 0, wy > 0), 60, 14, 60, BLACK, wx, wy * 88, z + 5)
    return dict(f=f, x=x, y=y)


# ----------------------------- 스테이션 만들기 -----------------------------
def build():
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
    home_so, ref_so, sol_so = plan(so, {"up": 90, "down": -90, "drop": 0}, reach=SO_REACH)
    home_db, ref_db, sol_db = plan(db, {"pick": 90, "place": -90})

    # 두 로봇의 작업 높이(TCP)를 같게 맞추도록 받침대 높이 결정. 둘 다 홈 방향 = 월드 +x
    tcp_so, tcp_db = (ref_so * H_so).Pos(), (ref_db * H_db).Pos()
    T = max(TURTLE_TOP_MIN + PH, tcp_so[2], tcp_db[2])
    zb_so, zb_db = T - tcp_so[2], T - tcp_db[2]
    R_so = rotz(-math.atan2(tcp_so[1], tcp_so[0]))
    R_db = rotz(-math.atan2(tcp_db[1], tcp_db[0]))

    def rel(P, sols, key, H):
        return (P * sols[key][0] * H).Pos()

    # SO-ARM 하나(베이스 x=0, y=0) 기준 위치들 -> 랙 크기와 간격 결정
    P0 = transl(0, 0, zb_so) * R_so
    up, down, drop = rel(P0, sol_so, "up", H_so), rel(P0, sol_so, "down", H_so), rel(P0, sol_so, "drop", H_so)
    z_top = up[2] - PH
    n_stack = STACK
    while n_stack > 1 and z_top - (n_stack - 1) * PH < 40:
        n_stack -= 1
    hs = z_top - (n_stack - 1) * PH                        # 랙 윗면 높이
    sx_lo = min(-70.0, min(up[0], down[0]) - PD / 2 - 25)
    sx_hi = max(70.0, max(up[0], down[0]) + PD / 2 + 25)
    gap_y = 95.0
    L_half = max(abs(up[1]), abs(down[1])) + 3 * (PW + 18) + 30
    pre_far = dock_slot(drop, (0, 0), min(SLOTS))[1]
    SP = max(800.0, pre_far[0] + 130 + 70 + (-sx_lo))     # 랙 간격: 통로에서 TurtleBot3가 돌 수 있게

    st = Static()
    O = (0.0, 0.0, 0.0, 0.0)
    arms, stacks = [], {}
    for i, key in enumerate(PARTS):
        label, marker, color = PARTS[key]
        x = i * SP
        if i == 0:
            robot, tool, frame = so, t_so, f_so
        else:
            frame = RDK.AddFrame("SIM_SOARM%d_베이스" % (i + 1))
            so.Copy()
            robot = RDK.Paste(frame)
            robot.setName("SIM_SOARM%d" % (i + 1))
            tool = get_tool(robot, "SIM_Tool_SO101")
        frame.setPoseAbs(transl(x, 0, zb_so) * R_so)
        hide_axes(frame, tool)
        robot.setSpeed(200, 120)
        robot.setJoints(home_so)
        st.box(O, 160, 160, zb_so, GRAY, x, 0)
        drop_w = (x + drop[0], drop[1])
        docks = [dock_slot(drop_w, (x, 0), sx) for sx in SLOTS]
        arms.append(dict(robot=robot, tool=tool, docks=docks, name="SO-ARM%d" % (i + 1)))

        depth = sx_hi - sx_lo
        cx = x + (sx_lo + sx_hi) / 2
        stacks[key] = {}
        for half, sign in (("up", 1), ("down", -1)):
            cy = sign * (gap_y + L_half) / 2
            at = (cx, cy, 0.0, math.pi / 2)            # 로컬 x = 월드 +y, 로컬 y = 월드 -x
            pick = up if half == "up" else down
            make_rack_half(st, at, L_half - gap_y, depth, hs, color, i * 3 + sign,
                           (pick[1] - cy, cx - (x + pick[0])))
            items = []
            for k in range(n_stack):                     # 아래 -> 위 순서
                real = key
                if MIX_UP and key == MIX_UP[0] and half == "up" and k == n_stack - 1:
                    real = MIX_UP[1]
                tag = "_오적치" if real != key else ""
                obj = make_part("SIM_부품_%s_%s%d%s (마커 %d)" % (PARTS[real][0], half, k + 1, tag, PARTS[real][1]),
                                real, transl(x + pick[0], pick[1], hs + k * PH) * rotz(math.pi / 2))
                items.append((real, obj))
            stacks[key][half] = items

    # ---- AMR 통로, 충전(대기) 자리, TurtleBot3 ----
    lane = -L_half - 230
    tray_top = T - PH
    wait = (arms[0]["docks"][1][1][0], -L_half + 170, math.pi / 2)
    st.box(O, 280, 280, 1, [0.75, 0.85, 0.95, 1], wait[0], wait[1], -0.5)
    tb_frame = RDK.AddFrame("SIM_TurtleBot3", station)
    hide_axes(tb_frame)
    make_box("SIM_TB3_본체", 260, 260, tray_top - 10, [0.25, 0.25, 0.28, 1], parent=tb_frame,
             absolute=False, pose=transl(0, 0, 0))
    make_box("SIM_TB3_키트트레이", 160, 120, 10, [0.85, 0.85, 0.85, 1], parent=tb_frame, absolute=False,
             pose=transl(-100, 0, tray_top - 10))
    make_box("SIM_TB3_라이다", 70, 70, 40, [0.1, 0.1, 0.1, 1], parent=tb_frame, absolute=False,
             pose=transl(40, 0, tray_top - 10))
    make_box("SIM_TB3_앞표시", 20, 120, 4, YELLOW, parent=tb_frame, absolute=False,
             pose=transl(120, 0, tray_top - 10))
    turtle = Turtle(tb_frame, *wait)

    # ---- Dobot: AMR 통로 아래. TurtleBot3가 위에서 후진으로 붙고, 아래 컨베이어로 투입 ----
    Pd0 = transl(0, 0, zb_db) * R_db
    dpick, dplace = rel(Pd0, sol_db, "pick", H_db), rel(Pd0, sol_db, "place", H_db)
    _, pre2_rel = dock_slot(dpick, (0, 0), SLOTS[1])
    DX = arms[min(2, len(arms) - 1)]["docks"][1][1][0] - pre2_rel[0]
    DY = lane - 60 - pre2_rel[1]
    f_db.setPoseAbs(transl(DX, DY, zb_db) * R_db)
    hide_axes(f_db, t_db)
    db.setSpeed(200, 120)
    db.setJoints(home_db)
    st.box(O, 180, 180, zb_db, GRAY, DX, DY)
    docks2 = [dock_slot((DX + dpick[0], DY + dpick[1]), (DX, DY), sx) for sx in SLOTS]
    q = (DX + dplace[0], DY + dplace[1], dplace[2])

    # ---- 검사 컨베이어 (-x 방향으로 흐름) + 카메라(검사 램프) + 끝단 핀 + 대차/격리함 ----
    conv_y = q[1]
    right_x = q[0] + 70
    left_x = right_x - CONV_LEN
    st.box(O, CONV_LEN, 120, tray_top, [0.2, 0.2, 0.2, 1], (left_x + right_x) / 2, conv_y)
    for sgn in (-1, 1):
        st.box(O, CONV_LEN, 4, 6, YELLOW, (left_x + right_x) / 2, conv_y + sgn * 62, tray_top - 6)
    cam_x = q[0] - 330
    st.box(O, 20, 20, T + 120, GRAY, cam_x, conv_y + 100)
    st.box(O, 40, 90, 40, [0.1, 0.1, 0.1, 1], cam_x, conv_y + 55, T + 100)
    lamp = make_box("SIM_검사램프", 26, 26, 18, GRAY, pose=transl(cam_x, conv_y + 100, T + 120))
    pin_x = left_x + 75
    pin = make_box("SIM_분류핀", 90, 8, 35, [0.95, 0.5, 0.1, 1], pose=transl(pin_x, conv_y - 55, tray_top))
    pin._st = (0.0, -55.0)
    bxs = left_x - 95
    by = {"top": conv_y + 150, "bottom": conv_y - 150}
    for side in ("top", "bottom"):
        ok = side == OK_SIDE
        make_basket("SIM_" + ("라인공급대차" if ok else "불량격리함"), bxs, by[side], 170, 170, 110,
                    [0.55, 0.75, 0.95, 1] if ok else [0.95, 0.45, 0.45, 1])

    # ---- 조립 라인 (혼류) + 차체 + 안돈 ----
    line_y = conv_y - 470
    x_st = bxs                                            # 부품 투입 위치 = 라인 공급 대차 옆
    line_x0 = x_st - (len(WORK_ORDERS) + 0.5) * PITCH   # 다 끝나면 차체가 모두 왼쪽으로 빠져나가 있음
    line_x1 = x_st + (len(WORK_ORDERS) - 0.4) * PITCH
    st.box(O, line_x1 - line_x0, 240, LINE_H, [0.25, 0.27, 0.30, 1], (line_x0 + line_x1) / 2, line_y)
    for sgn in (-1, 1):
        st.box(O, line_x1 - line_x0, 6, 4, YELLOW, (line_x0 + line_x1) / 2, line_y + sgn * 118, LINE_H)
    cars = [make_car("SIM_차체_%s_%s" % (wo_id(k), MODELS[m][0]), m, x_st + k * PITCH, line_y)
            for k, m in enumerate(WORK_ORDERS)]
    st.box(O, 16, 16, 380, GRAY, x_st, line_y - 170)
    andon = make_box("SIM_안돈램프", 40, 20, 30, GRAY, pose=transl(x_st, line_y - 170, 380))

    # ---- 공장 바닥, 구역 표시, 벽 (뒤쪽 +y, 왼쪽 -x) ----
    x_lo = min(sx_lo - 450, line_x0 - 250)
    x_hi = max((len(arms) - 1) * SP + sx_hi + 450, right_x + 350, line_x1 + 250)
    y_lo = min(conv_y - 400, DY - 300, line_y - 350)
    y_hi = L_half + 350
    st.box(O, x_hi - x_lo, y_hi - y_lo, 2, FLOOR, (x_lo + x_hi) / 2, (y_lo + y_hi) / 2, -3)
    zx0, zx1 = sx_lo - 120, (len(arms) - 1) * SP + sx_hi + 120
    st.box(O, zx1 - zx0, 2 * L_half + 120, 0.8, ZONE_SPS, (zx0 + zx1) / 2, 0, -1)          # SPS 존
    st.box(O, line_x1 - line_x0 + 200, 480, 0.8, ZONE_LINE, (line_x0 + line_x1) / 2, line_y - 30, -1)
    for sgn in (-1, 1):                                                                     # AMR 통로 라인
        st.box(O, x_hi - x_lo - 200, 12, 0.8, YELLOW, (x_lo + x_hi) / 2, lane + sgn * 175, -0.9)
    st.box(O, x_hi - x_lo, 20, 320, WALL, (x_lo + x_hi) / 2, y_hi + 10)
    st.box(O, 20, y_hi - y_lo, 320, WALL, x_lo - 10, (y_lo + y_hi) / 2)
    st.flush("SIM_공장")

    hide_all_axes([a["robot"] for a in arms] + [db], [f_so, f_db])
    RDK.Command("ShowCoords", 0)
    RDK.Render(True)
    return dict(arms=arms, home_so=home_so, sol_so=sol_so, db=db, t_db=t_db, home_db=home_db,
                sol_db=sol_db, stacks=stacks, n_stack=n_stack, turtle=turtle, lane=lane, wait=wait,
                docks2=docks2, conv_y=conv_y, cam_x=cam_x, pin=pin, pin_x=pin_x, left_x=left_x,
                bxs=bxs, by=by, tray_top=tray_top, lamp=lamp, andon=andon, cars=cars, station=station,
                basket_n={"top": 0, "bottom": 0}, cart=[])


# ----------------------------- 시나리오 실행 -----------------------------
def collect(s, keys, head):
    """밀크런: keys 부품의 랙을 왼쪽부터 들러 키트 트레이 칸에 하나씩 담는다.
    반환: [(칸 번호, 지시 부품, 실제 집힌 부품, 물체)]"""
    tb, lane = s["turtle"], s["lane"]
    order = sorted(keys, key=lambda k: list(PARTS).index(k))
    kit = []
    for slot, key in enumerate(order):
        arm = s["arms"][list(PARTS).index(key)]
        stack = s["stacks"][key]
        half = "up" if stack["up"] else "down"
        if not stack[half]:
            raise Exception(PARTS[key][0] + " 랙에 부품이 없습니다 (STACK 을 늘리세요)")
        real, obj = stack[half].pop()
        depth = (s["n_stack"] - 1 - len(stack[half])) * PH     # 맨 위에서 몇 개 내려갔는지
        c, pre = arm["docks"][slot]

        say("%s [Back -> TurtleBot3] 밀크런: %s 랙으로" % (head, PARTS[key][0]))
        if abs(tb.x - pre[0]) > 60:                            # 다른 통로면 AMR 통로를 거쳐서
            tb.route([(tb.x, lane), (pre[0], lane)])
        tb.dock(c)
        say("%s [Back -> %s] pick: %s -> 키트 %d번 칸" % (head, arm["name"], PARTS[key][0], slot + 1))
        pick_place(arm["robot"], arm["tool"], s["home_so"],
                   lowered(arm["robot"], s["home_so"], s["sol_so"][half], depth),
                   s["sol_so"]["drop"], obj, tb.f)
        tb.undock(c)
        kit.append((slot, key, real, obj))
    return kit


def inspect(s, obj, key, real, head):
    """컨베이어로 흘려 카메라 앞에서 마커를 읽고, 정상 -> 라인 공급 대차 / 오품 -> 불량 격리함"""
    conv_y, cam_x, pin, pin_x, left_x = s["conv_y"], s["cam_x"], s["pin"], s["pin_x"], s["left_x"]
    expected, detected = PARTS[key][1], PARTS[real][1]
    say("%s [Back -> 컨베이어] inspect: 가동 + 기대 마커 %d 전달" % (head, expected))
    s["lamp"].setColor(GRAY)
    start = obj.PoseAbs().Pos()
    z = start[2]
    slide(obj, start, (cam_x, conv_y, z))

    match = detected == expected
    side = OK_SIDE if match else ("top" if OK_SIDE == "bottom" else "bottom")
    if match:
        s["lamp"].setColor(GREEN)
        say("%s [카메라] 마커 %d 식별 -> BOM 일치: 라인 공급 대차로" % (head, detected))
    else:
        s["lamp"].setColor(RED)
        say("%s [카메라] 마커 %d(%s) 식별 -> 기대 %d(%s)와 불일치: 오품, 불량 격리함으로" %
            (head, detected, PARTS[real][0], expected, PARTS[key][0]))
    set_pin(pin, pin_x, conv_y, s["tray_top"], side)

    k = s["basket_n"][side]
    s["basket_n"][side] += 1
    ox, oy = ((k % 3) - 1) * 45, ((k // 3) % 2) * 45 - 22
    sgn = 1 if side == "top" else -1
    bx, byy = s["bxs"], s["by"][side]
    slide(obj, (cam_x, conv_y, z), (pin_x + 50, conv_y, z), steps=35)
    slide(obj, (pin_x + 50, conv_y, z), (left_x, conv_y + sgn * 45, z), steps=25)
    slide(obj, (left_x, conv_y + sgn * 45, z), (bx + ox, byy + oy, z - 20), steps=15)
    slide(obj, (bx + ox, byy + oy, z - 20), (bx + ox, byy + oy, 8 + PH * (k // 6)), steps=15)
    set_pin(pin, pin_x, conv_y, s["tray_top"], "rest")
    if match:
        s["cart"].append(obj)
    return match


def deliver(s, kit, head):
    """키트를 싣고 Dobot 앞으로 가서 칸마다 투입 -> 검사. 반환: (오품이 나온 지시 부품 목록, 마지막 도킹 자세)"""
    tb, lane, docks2 = s["turtle"], s["lane"], s["docks2"]
    c, pre = docks2[kit[0][0]]
    say("%s [Back -> TurtleBot3] navigate_line: 키트 %d개 싣고 Dobot 앞으로" % (head, len(kit)))
    tb.route([(tb.x, lane), (pre[0], lane)])
    tb.dock(c)
    ng = []
    for slot, key, real, obj in kit:
        c = docks2[slot][0]
        creep(tb, c)
        say("%s [Back -> Dobot] unload: 키트 %d번 칸 -> 컨베이어" % (head, slot + 1))
        pick_place(s["db"], s["t_db"], s["home_db"], s["sol_db"]["pick"], s["sol_db"]["place"],
                   obj, s["station"])
        if not inspect(s, obj, key, real, head):
            ng.append(key)
    return ng, c


def feed_line(s, k, head):
    """라인 공급 대차의 키트를 차체에 투입하고 조립 라인을 1피치 전진"""
    car = s["cars"][k]
    tz = LINE_H + 75
    say("%s [라인] 키트 %d개를 차체에 투입" % (head, len(s["cart"])))
    for i, obj in enumerate(s["cart"]):
        dx, dy = CAR_SPOTS[i % len(CAR_SPOTS)]
        p = obj.PoseAbs().Pos()
        tx, ty = car["x"] + dx, car["y"] + dy
        slide(obj, p, (p[0], p[1], tz + 40), steps=12)
        slide(obj, (p[0], p[1], tz + 40), (tx, ty, tz + 40), steps=30)
        slide(obj, (tx, ty, tz + 40), (tx, ty, tz), steps=12)
        obj.setParentStatic(car["f"])
    s["cart"] = []
    s["basket_n"][OK_SIDE] = 0
    s["andon"].setColor(GREEN)
    time.sleep(0.5)
    say("%s [라인] 투입 완료 -> 조립 라인 1피치 전진" % head)
    cars = s["cars"]
    x0 = [c["x"] for c in cars]
    n = 50
    for i in range(1, n + 1):
        t = ease(i / n)
        for c, x in zip(cars, x0):
            c["f"].setPose(transl(x - PITCH * t, c["y"], 0))
        time.sleep(0.02)
    for c, x in zip(cars, x0):
        c["x"] = x - PITCH


def go_standby(s, c):
    tb, lane, wait = s["turtle"], s["lane"], s["wait"]
    tb.undock(c)
    tb.route([(tb.x, lane), (wait[0], lane), (wait[0], wait[1])])
    tb.turn(wait[2])


def run(s):
    for m in WORK_ORDERS:
        if m not in MODELS:
            raise Exception("MODELS 에 없는 차종: " + m)
        if len(MODELS[m][1]) > len(SLOTS):
            raise Exception("키트 칸(%d)보다 부품이 많은 차종: %s" % (len(SLOTS), m))
    say("[MES] 생산 순서: " + " -> ".join("%s %s" % (wo_id(k), MODELS[m][0]) for k, m in enumerate(WORK_ORDERS)))
    time.sleep(1.0)
    stats = []
    for k, m in enumerate(WORK_ORDERS):
        label, bom = MODELS[m][0], MODELS[m][1]
        head = "[%s %s]" % (wo_id(k), label)
        t0 = time.time()
        s["andon"].setColor(YELLOW)
        say("%s 작업지시 접수 -> BOM: %s" % (head, ", ".join(PARTS[p][0] for p in bom)))
        ng, c = deliver(s, collect(s, bom, head), head)
        n_ng = 0
        while ng:
            n_ng += len(ng)
            if n_ng > 3:
                raise Exception(head + " 오품이 계속 나옵니다. 랙 적치 상태를 확인하세요.")
            s["andon"].setColor(RED)
            say("%s [Back] 오품 %d건 -> 해당 부품만 재피킹" % (head, len(ng)))
            s["turtle"].undock(c)
            ng, c = deliver(s, collect(s, ng, head + "[재작업]"), head + "[재작업]")
        feed_line(s, k, head)
        say("%s [Back -> TurtleBot3] navigate_standby: 대기 자리로" % head)
        go_standby(s, c)
        ct = time.time() - t0
        stats.append((wo_id(k), label, ct, n_ng))
        say("%s 완료: 사이클타임 %.0f초 (시뮬레이션), 오품 검출 %d건" % (head, ct, n_ng))

    total_ng = sum(x[3] for x in stats)
    print("\n===== 생산 실적 =====")
    for wid, label, ct, n_ng in stats:
        print("%s  %-14s 사이클타임 %5.0f초  오품 %d건" % (wid, label, ct, n_ng))
    say("[MES] 생산 완료: 작업지시 %d건, 오품 %d건 라인 투입 전 차단" % (len(stats), total_ng))


if __name__ == "__main__":
    st = build()
    run(st)
