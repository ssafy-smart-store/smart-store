"""so101_rollout.LoadChecker: front 카메라로 적재를 판정하고 일찍 끝낼 때를 정한다."""
import numpy as np

from store_robots.so101_rollout import LoadChecker, pop_arg

INIT = {'shoulder_pan.pos': 0.0, 'elbow_flex.pos': 0.0, 'gripper.pos': 50.0}


def frame(box_at=None):
    img = np.full((480, 640, 3), 230, np.uint8)          # 흰 작업판
    img[110:290, 460:640] = 20                           # 검은 상판
    if box_at:
        x, y = box_at
        img[y:y + 35, x:x + 35] = (240, 200, 0)          # 노란 박스 (RGB)
    return img


def obs(img, pan):
    return {'front': img, 'shoulder_pan.pos': pan, 'elbow_flex.pos': 0.0, 'gripper.pos': 10.0}


SOURCE, PLATE = (270, 320), (530, 180)


def run(frames):
    ck = LoadChecker({'stable_s': 0.2}, INIT)
    t, stopped = 0.0, False
    for img, pan in frames:
        if ck.update(obs(img, pan), t):
            stopped = True
            break
        t += 0.1
    ck.finish()
    return ck.result, stopped


def test_box_moved_to_plate_stops_early():
    frames = [(frame(SOURCE), 0.0)] + [(frame(), 40.0)] * 5 + [(frame(PLATE), 0.0)] * 10
    r, stopped = run(frames)
    assert r['loaded'] and r['source_cleared'] and stopped and r['stopped_early']


def test_box_left_at_source_is_not_loaded():
    frames = [(frame(SOURCE), 0.0)] + [(frame(SOURCE), 40.0)] * 5 + [(frame(SOURCE), 0.0)] * 10
    r, stopped = run(frames)
    assert not r['loaded'] and not r['source_cleared'] and not stopped


def test_box_dropped_outside_plate():
    frames = [(frame(SOURCE), 0.0)] + [(frame(), 40.0)] * 5 + [(frame((60, 60)), 0.0)] * 10
    r, _ = run(frames)
    assert r['source_cleared'] and not r['loaded']


def test_no_judgement_before_arm_leaves_home():
    # 팔이 아직 출발 안 했는데 상판에 원래 색 있는 물체가 있어도 끝내지 않는다 (기준 사진과 비교)
    frames = [(frame(PLATE), 0.0)] * 10
    r, stopped = run(frames)
    assert not stopped and not r['loaded']


def test_pop_arg():
    argv = ['x', '--load-check={"a": 1}', '--robot.port=/dev/x', '--result-file', 'r.json']
    assert pop_arg(argv, '--load-check') == '{"a": 1}'
    assert pop_arg(argv, '--result-file') == 'r.json'
    assert argv == ['x', '--robot.port=/dev/x']


def test_ending_while_holding_box_over_plate_is_not_loaded():
    # 실제 사례 (12/23): 터틀봇이 없어 팔이 박스를 든 채 상판 영역 위에서 시간이 끝남 → 성공으로 보면 안 됨
    frames = [(frame(SOURCE), 0.0)] + [(frame(), 40.0)] * 5 + [(frame(PLATE), 40.0)] * 10
    r, stopped = run(frames)
    assert not stopped and not r['loaded'] and not r['returned_home'] and r['source_cleared']
