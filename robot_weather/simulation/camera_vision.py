"""Decode only RoboDK camera frames. No station objects or product metadata."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np


def inspect(frames, expected):
    detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50))
    observations = []
    for frame in frames:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        corners, ids, _ = detector.detectMarkers(gray)
        observations.append((corners, [] if ids is None else ids.flatten().tolist()))

    votes = [ids for _, ids in observations]
    seen = [mid for ids in votes for mid in ids]
    detected = None
    if any(len(ids) > 1 for ids in votes) or len(set(seen)) > 1:
        status = "AMBIGUOUS"
    elif len(seen) < 2:
        status = "UNSTABLE" if seen else "NO MARKER"
    else:
        detected = seen[0]
        status = "MATCH" if detected == expected else "MISMATCH"

    best = max(range(len(frames)), key=lambda i: len(votes[i]))
    corners, ids = observations[best]
    image = frames[best].copy()
    color = (122, 221, 45) if status == "MATCH" else (80, 95, 252)
    for quad, mid in zip(corners, ids):
        pts = np.rint(quad[0]).astype(np.int32)
        cv2.polylines(image, [pts], True, color, 3, cv2.LINE_AA)
        cv2.circle(image, tuple(pts[0]), 5, color, -1, cv2.LINE_AA)
        x, y = pts.min(axis=0)
        cv2.putText(image, f"ID {mid}", (int(x), max(22, int(y)-9)),
                    cv2.FONT_HERSHEY_SIMPLEX, .6, (20, 20, 20), 2, cv2.LINE_AA)
    cv2.rectangle(image, (0, 0), (image.shape[1], 53), (30, 27, 23), -1)
    cv2.putText(image, status, (16, 35), cv2.FONT_HERSHEY_SIMPLEX, .8, color, 2, cv2.LINE_AA)
    cv2.putText(image, f"Expected {expected}    Read {detected if detected is not None else '--'}",
                (326, 34), cv2.FONT_HERSHEY_SIMPLEX, .65, (255, 255, 255), 1, cv2.LINE_AA)
    return {"expected": expected, "detected": detected, "status": status, "frames": votes}, image


def main(folder, expected):
    frames = []
    for i in range(3):
        data = (folder / f"frame_{i}.png").read_bytes()
        frame = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError("Invalid camera image")
        frames.append(frame)
    result, image = inspect(frames, expected)
    (folder / "result.png").write_bytes(cv2.imencode(".png", image)[1].tobytes())
    (folder / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]))
