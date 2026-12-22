"""교육장에서 실제 자세값을 읽어 yaml에 붙여넣기 위한 도구 (ROS 불필요).

    (conda env lerobot) python -m store_robots.teach so101 --port /dev/ttyACM1 --id my_follower_arm
    ros2 run store_robots dobot_teach        # magician 스택을 띄우기 전에 (포트 공유 불가). 포트는 $DOBOT_PORT

자세 이름을 입력하고 Enter -> 현재 값을 yaml 한 줄로 출력한다. 빈 입력이면 종료.
"""
import argparse


def so101_main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', default='/dev/ttyACM1')
    ap.add_argument('--id', default='my_follower_arm')
    a = ap.parse_args()

    from store_robots.drivers.so101_driver import JOINTS, LeRobotSO101Driver
    d = LeRobotSO101Driver(port=a.port, robot_id=a.id)
    d.connect()
    try:
        # 손으로 움직이려면 토크를 꺼야 한다. LeRobot 버전에 따라 API가 달라 실패하면 안내만 한다.
        d.robot.bus.disable_torque()
        print('토크 OFF: 팔을 손으로 움직일 수 있습니다. (팔이 처질 수 있으니 받치고 시작)')
    except Exception as e:  # noqa: BLE001
        print(f'토크를 끄지 못했습니다 ({e}). leader 팔 텔레오퍼레이션으로 자세를 잡은 뒤 읽으세요.')
    try:
        while True:
            name = input('자세 이름 (예: box_pre, box, tray_pre, tray, home, 빈 입력=종료): ').strip()
            if not name:
                break
            j = d.read_joints()
            body = ', '.join(f'{k}: {j[k]:.1f}' for k in JOINTS if k != 'gripper' and k in j)
            print(f'  {name}: {{{body}}}    # gripper={j.get("gripper", float("nan")):.1f}')
    finally:
        d.disconnect()


def dobot_main():
    ap = argparse.ArgumentParser()
    from store_robots.drivers.dobot_driver import PyDobotDriver, default_port
    ap.add_argument('--port', default=default_port(), help='기본: $DOBOT_PORT (source act/env.sh)')
    a = ap.parse_args()
    print(f'Dobot 포트: {a.port}')

    d = PyDobotDriver(port=a.port)
    d.connect()
    print('팔 위쪽의 잠금 해제 버튼을 누른 채 손으로 옮긴 뒤 이름을 입력하세요.')
    try:
        while True:
            name = input('자세 이름 (예: tray_pre, 빈 입력=종료): ').strip()
            if not name:
                break
            x, y, z, r = d.read_pose()
            print(f'  {name}: [{x:.1f}, {y:.1f}, {z:.1f}, {r:.1f}]')
    finally:
        d.disconnect()


if __name__ == '__main__':
    import sys
    which = sys.argv.pop(1) if len(sys.argv) > 1 else ''
    {'so101': so101_main, 'dobot': dobot_main}.get(which, lambda: print('usage: python -m store_robots.teach so101|dobot ...'))()
