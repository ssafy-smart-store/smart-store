"""ROS와 무관한 동작 시퀀스 실행기.

액션 서버(ROS)와 테스트(ROS 없음)가 같은 시퀀스 코드를 쓰도록 분리했다.
각 단계 사이와 드라이버 이동 도중에 should_cancel()을 확인해서
정지 요청이 오면 Cancelled를 던진다. (현재 자세를 유지한 채 멈춤, 놓지 않음)
"""


class Cancelled(Exception):
    """정지(취소) 요청으로 시퀀스가 중단됨."""


class StepFailed(Exception):
    """단계 실행 실패. 메시지는 Back의 오류 사유로 그대로 올라간다."""


def run_steps(steps, should_cancel, on_feedback=lambda stage, progress: None):
    """steps: [(stage_name, callable), ...] 를 순서대로 실행한다."""
    total = len(steps)
    for i, (stage, fn) in enumerate(steps):
        if should_cancel():
            raise Cancelled(stage)
        on_feedback(stage, i / total)
        fn()
    on_feedback('done', 1.0)


def so101_pick_steps(driver, poses, fail_at=None):
    """SO-101 pick 시퀀스: 홈 -> 앞쪽 박스 위 -> 내려가 집기 -> 들기 -> 먼 쪽 트레이 위 -> 놓기 -> 홈.
    상품 구분은 컨베이어에서 하므로 팔은 늘 같은 자리(box)에서 집는다.

    poses: so101_poses.yaml의 poses 딕셔너리 (관절 이름 -> 값)
    fail_at: 강제 실패를 낼 stage 이름 (시연용), None이면 정상
    """
    pre, at = 'box_pre', 'box'
    for key in ('home', pre, at, 'tray_pre', 'tray'):
        if key not in poses:
            raise StepFailed(f'SO-101 자세 "{key}"가 설정에 없습니다 (so101_poses.yaml)')

    def move(key):
        return lambda: driver.move_joints(poses[key])

    def fail_or(stage, fn):
        if fail_at == stage:
            def boom():
                raise StepFailed(f'SO-101 강제 실패 ({stage})')
            return boom
        return fn

    steps = [
        ('home', move('home')),
        ('open_gripper', driver.open_gripper),
        ('approach_box', move(pre)),
        ('descend_box', move(at)),
        ('grasp', fail_or('grasp', driver.close_gripper)),
        ('lift', move(pre)),
        ('approach_tray', move('tray_pre')),
        ('descend_tray', move('tray')),
        ('release', driver.open_gripper),
        ('retreat', move('tray_pre')),
        ('return_home', move('home')),
    ]
    return steps


def dobot_unload_steps(driver, poses, fail_at=None):
    """Dobot unload 시퀀스: 홈 -> 트레이 위 -> 흡착 -> 컨베이어 위 -> 해제 -> 홈.

    poses: dobot.yaml의 poses 딕셔너리 ([x, y, z, r], mm/deg)
    """
    for key in ('home', 'tray_pre', 'tray', 'conveyor_pre', 'conveyor'):
        if key not in poses:
            raise StepFailed(f'Dobot 자세 "{key}"가 설정에 없습니다')

    def move(key):
        return lambda: driver.move_to(*poses[key])

    def fail_or(stage, fn):
        if fail_at == stage:
            def boom():
                raise StepFailed(f'Dobot 강제 실패 ({stage})')
            return boom
        return fn

    return [
        ('home', move('home')),
        ('approach_tray', move('tray_pre')),
        ('descend_tray', move('tray')),
        ('grip_on', fail_or('grip_on', lambda: driver.set_tool(True))),
        ('lift', move('tray_pre')),
        ('approach_conveyor', move('conveyor_pre')),
        ('descend_conveyor', move('conveyor')),
        ('grip_off', lambda: driver.set_tool(False)),
        ('retreat', move('conveyor_pre')),
        ('return_home', move('home')),
    ]
