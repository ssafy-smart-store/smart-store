"""lerobot-rollout + 적재 확인 (conda env "lerobot", so101_worker가 실행한다).

lerobot-rollout과 같은 인자를 받아 lerobot의 base 전략을 그대로 돌리고, 매 프레임 front 카메라로
"박스가 집기 자리에서 사라져 터틀봇 상판에 놓였는지"를 본다.
  - 팔이 한 번 대기 자세를 벗어났다가 돌아오고, 그때 상판에 박스가 보이면 0.5초 뒤 rollout을 끝낸다
    (끝까지 기다리지 않음). 팔이 대기 자세일 때만 판정한다: 팔이 영역을 가리면 잘못 보인다.
  - 끝날 때 결과를 --result-file 에 JSON으로 쓰고, 집기 전·후 사진을 --debug-image 에 남긴다.

판정은 색이 진한(채도 높은) 픽셀을 집기 직전 사진과 픽셀 단위로 비교한다. 박스는 노랑·파랑·주황이고
상판(검정)·작업판(흰색)은 채도가 낮다. 집기 자리의 빨간 테이프나 상판에 이미 있던 물건은 빼고,
상판에 "새로 생긴" 색 픽셀과 집기 자리에서 "사라진" 색 픽셀만 센다.

    python -m store_robots.so101_rollout --load-check '{...}' --result-file r.json \\
        --debug-image d.jpg  <lerobot-rollout 인자들>
"""
import json
import logging
import sys
import time

import cv2
import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_CHECK = {
    'camera': 'front',
    # 640x480 front 화면의 [x0, y0, x1, y1]. pick_box_all140 140개 에피소드의 시작·끝 박스 위치로 정함
    'source_roi': [214, 276, 355, 401],   # 박스 놓는 자리
    'plate_roi': [460, 110, 640, 290],    # 팔이 박스를 내려놓는 터틀봇 상판
    'min_area': 300,          # 박스 한 개 ≈ 800~1500 px
    'sat_min': 110, 'val_min': 90,
    'left_tol': 25.0,         # 관절이 처음 자세에서 이만큼 벗어나면 "출발했다"
    'home_tol': 12.0,         # 다시 이 안으로 들어오면 "대기 자세로 돌아왔다" (그리퍼 제외)
    'final_home_tol': 20.0,   # 끝날 때 판정용 (대기 자세 근처면 됨. 박스를 들고 뻗은 자세는 이보다 훨씬 큼)
    'stable_s': 0.5,
    'early_stop': True,
}


def color_mask(rgb, roi, sat_min, val_min):
    x0, y0, x1, y1 = roi
    hsv = cv2.cvtColor(np.ascontiguousarray(rgb[y0:y1, x0:x1]), cv2.COLOR_RGB2HSV)
    return cv2.inRange(hsv, (0, sat_min, val_min), (180, 255, 255)) > 0


class LoadChecker:
    """집기 전 사진과 비교해 적재 여부를 판정하고, 일찍 끝낼 때를 알려 준다."""

    def __init__(self, cfg, initial_joints):
        self.c = {**DEFAULT_CHECK, **(cfg or {})}
        self.init = {k: v for k, v in (initial_joints or {}).items() if 'gripper' not in k}
        self.ref = None          # 집기 직전 (source, plate) 색 픽셀 마스크
        self.ref_img = self.last_img = self.home_img = None
        self.left = False
        self.last_dev = float('inf')
        self.stable_since = None
        self.result = {'loaded': False, 'source_cleared': False, 'stopped_early': False}

    def deviation(self, obs):
        if not self.init:
            return 0.0
        return max(abs(float(obs[k]) - float(v)) for k, v in self.init.items() if k in obs)

    def masks(self, rgb):
        c = self.c
        return (color_mask(rgb, c['source_roi'], c['sat_min'], c['val_min']),
                color_mask(rgb, c['plate_roi'], c['sat_min'], c['val_min']))

    def judge(self, rgb):
        src, plate = self.masks(rgb)
        r = self.result
        r['source_gone_px'] = int((self.ref[0] & ~src).sum())    # 집기 자리에서 사라진 색
        r['plate_new_px'] = int((plate & ~self.ref[1]).sum())     # 상판에 새로 생긴 색
        r['source_cleared'] = r['source_gone_px'] >= self.c['min_area']
        r['loaded'] = r['plate_new_px'] >= self.c['min_area']
        return r['loaded']

    def update(self, obs, now):
        """매 프레임 호출. True면 rollout을 끝내도 된다."""
        rgb = obs.get(self.c['camera'])
        if rgb is None:
            return False
        if self.ref is None:
            self.ref, self.ref_img = self.masks(rgb), rgb.copy()
            logger.info('적재 확인 기준: 집기 자리 %d px, 상판 %d px', *(int(m.sum()) for m in self.ref))
        d = self.deviation(obs)
        if d > self.c['left_tol']:
            self.left = True
        home = self.left and d < self.c['home_tol']
        self.result['max_joint_dev'] = round(d, 1)
        self.last_dev = d
        if home:
            self.home_img = rgb          # 출발 뒤 대기 자세로 돌아온 마지막 장면
        self.last_img = rgb
        if not (home and self.judge(rgb)):
            self.stable_since = None
            return False
        self.stable_since = self.stable_since or now
        if self.c['early_stop'] and now - self.stable_since >= self.c['stable_s']:
            self.result['stopped_early'] = True
            return True
        return False

    def finish(self, result_file=None, debug_image=None, elapsed=None):
        """끝날 때 판정. 팔이 대기 자세가 아니면(박스를 든 채 끝남 등) 팔·그리퍼가 영역을 가려서
        잘못 보이므로 '적재 안 됨'으로 본다."""
        r = self.result
        near_home = self.left and self.last_dev < self.c['final_home_tol']
        scene = self.last_img if near_home else self.home_img   # 팔이 영역을 가리지 않는 장면
        r['returned_home'] = bool(self.left and scene is not None)
        if self.ref is not None and r['returned_home']:
            self.judge(scene)
        elif self.ref is not None:
            r['loaded'] = False
            r['source_cleared'] = int((self.ref[0] & ~self.masks(self.last_img)[0]).sum()) >= self.c['min_area']
        r['elapsed_s'] = round(elapsed or 0.0, 1)
        if result_file:
            with open(result_file, 'w') as f:
                json.dump(self.result, f, ensure_ascii=False)
        if debug_image and self.ref_img is not None:
            cv2.imwrite(debug_image, self.debug_view())
        logger.info('적재 확인: %s', self.result)

    def debug_view(self):
        tiles = []
        for title, img in (('before', self.ref_img), ('after', self.last_img)):
            v = cv2.cvtColor(np.ascontiguousarray(img), cv2.COLOR_RGB2BGR)
            for roi, color in ((self.c['source_roi'], (255, 160, 0)), (self.c['plate_roi'], (0, 200, 0))):
                cv2.rectangle(v, tuple(roi[:2]), tuple(roi[2:]), color, 2)
            cv2.putText(v, title, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
            tiles.append(v)
        r = self.result
        text = f"loaded={r['loaded']} cleared={r['source_cleared']} early={r['stopped_early']}"
        cv2.putText(tiles[1], text, (10, 470), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
        return np.hstack(tiles)


def pop_arg(argv, name):
    for i, a in enumerate(argv):
        if a.startswith(name + '='):
            argv.pop(i)
            return a.split('=', 1)[1]
        if a == name and i + 1 < len(argv):
            argv.pop(i)
            return argv.pop(i)
    return None


def make_strategy_class():
    from lerobot.rollout.strategies.base import BaseStrategy
    from lerobot.utils.robot_utils import precise_sleep

    class CheckedBaseStrategy(BaseStrategy):
        """lerobot BaseStrategy.run 과 같은 루프에 적재 확인만 끼워 넣었다."""

        check_cfg, result_file, debug_image = None, None, None

        def run(self, ctx):
            engine, cfg = self._engine, ctx.runtime.cfg
            robot, interpolator = ctx.hardware.robot_wrapper, self._interpolator
            control_interval = interpolator.get_control_interval(cfg.fps)
            checker = LoadChecker(self.check_cfg, ctx.hardware.initial_position)
            from lerobot.rollout.strategies.core import send_next_action

            start = time.perf_counter()
            engine.resume()
            try:
                while not ctx.runtime.shutdown_event.is_set():
                    loop_start = time.perf_counter()
                    if cfg.duration > 0 and loop_start - start >= cfg.duration:
                        logger.info('Duration limit reached (%.0fs)', cfg.duration)
                        break
                    obs = robot.get_observation()
                    if checker.update(obs, loop_start):
                        logger.info('박스가 상판에 놓였고 팔이 대기 자세로 돌아옴 → rollout 종료 (%.1fs)',
                                    loop_start - start)
                        break
                    obs_processed = self._process_observation_and_notify(ctx.processors, obs)
                    if self._handle_warmup(cfg.use_torch_compile, loop_start, control_interval):
                        continue
                    action_dict = send_next_action(obs_processed, obs, ctx, interpolator)
                    self._log_telemetry(obs_processed, action_dict, ctx.runtime)
                    if (sleep_t := control_interval - (time.perf_counter() - loop_start)) > 0:
                        precise_sleep(sleep_t)
            finally:
                checker.finish(self.result_file, self.debug_image, time.perf_counter() - start)

    return CheckedBaseStrategy


def main(argv=None):
    argv = sys.argv if argv is None else argv
    check = pop_arg(argv, '--load-check')
    result_file = pop_arg(argv, '--result-file')
    debug_image = pop_arg(argv, '--debug-image')

    # lerobot-rollout 스크립트를 그대로 쓰되 base 전략만 바꿔 끼운다 (로봇·카메라 등록, 인자 해석은 원본대로)
    import lerobot.scripts.lerobot_rollout as lr
    strategy_cls = make_strategy_class()
    strategy_cls.check_cfg = json.loads(check) if check else {}
    strategy_cls.result_file, strategy_cls.debug_image = result_file, debug_image
    original = lr.create_strategy

    def create_strategy(config):
        return strategy_cls(config) if config.type == 'base' else original(config)

    lr.create_strategy = create_strategy
    lr.main()


if __name__ == '__main__':
    main()
