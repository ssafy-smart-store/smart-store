"""학습 로그(.log)에서 loss를 뽑아 그래프(png)와 표(csv)로 저장한다.

    python act/plot_loss.py diffusion_box.log act_box.log        # 여러 개를 한 번에
    → 각 로그 옆에 <이름>_loss.png, <이름>_loss.csv

LeRobot 로그 한 줄 예:  ... step:10K smpl:76K ep:128 epch:2.56 loss:0.231 grdn:19.1 lr:1.0e-05 ...
step 표시는 반올림(10K)이라, log_freq(기본 100)마다 한 줄씩 찍힌다고 보고 줄 순서로 스텝을 센다.
이어서 학습(resume)하면 마지막 저장분 뒤의 줄이 다시 찍히므로, epch가 되돌아간 지점에서 앞의 겹치는 줄을 버린다.
주의: ACT와 Diffusion은 loss의 뜻(단위)이 달라서 두 그래프의 높이를 서로 비교하면 안 된다. 각자 줄어드는 모양만 본다.
"""
import csv
import re
import sys
from pathlib import Path

LINE = re.compile(r'epch:([0-9.]+) loss:([0-9.eE+-]+)')


def parse(path, log_freq=100):
    rows = []                                   # (epoch, loss)
    text = Path(path).read_text(errors='ignore').replace('\r', '\n')
    for m in LINE.finditer(text):
        ep, loss = float(m.group(1)), float(m.group(2))
        if rows and ep < rows[-1][0]:            # epch가 되돌아감 = resume: 겹치는 앞부분 버리기
            while rows and rows[-1][0] >= ep:
                rows.pop()
        rows.append((ep, loss))
    return [((i + 1) * log_freq, ep, loss) for i, (ep, loss) in enumerate(rows)]


def main(paths):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    for p in paths:
        data = parse(p)
        if not data:
            print(f'{p}: loss 줄을 못 찾음')
            continue
        stem = Path(p).with_suffix('')
        with open(f'{stem}_loss.csv', 'w', newline='') as f:
            w = csv.writer(f)
            w.writerow(['step', 'epoch', 'loss'])
            w.writerows(data)

        steps = [d[0] for d in data]
        loss = [d[2] for d in data]
        k = max(1, len(loss) // 50)             # 이동평균으로 흐름을 보기 쉽게
        smooth = [sum(loss[max(0, i - k + 1):i + 1]) / len(loss[max(0, i - k + 1):i + 1]) for i in range(len(loss))]

        fig, ax = plt.subplots(figsize=(8, 4.5))
        ax.plot(steps, loss, color='#9db4d8', linewidth=0.8, label='loss (100 steps)')
        ax.plot(steps, smooth, color='#1f4e9c', linewidth=2, label=f'moving avg ({k})')
        ax.set_yscale('log')
        ax.set_xlabel('step')
        ax.set_ylabel('loss (log scale)')
        ax.set_title(f'{Path(p).stem}: {loss[0]:.3f} -> {loss[-1]:.3f} ({steps[-1]:,} steps)')
        ax.grid(alpha=0.3)
        ax.legend()
        fig.tight_layout()
        fig.savefig(f'{stem}_loss.png', dpi=120)
        print(f'{p}: {len(data)}줄, step {steps[-1]:,}, loss {loss[0]:.3f} -> {loss[-1]:.3f}'
              f'  → {stem}_loss.png, {stem}_loss.csv')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
