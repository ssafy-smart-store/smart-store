import json
import time
from pathlib import Path


class VirtualDevice:
    def __init__(self, checks):
        self.checks = checks
        self.mode = "normal"

    def read(self):
        values = dict.fromkeys(self.checks, True)
        if self.mode == "busy":
            return "BUSY", values
        if self.mode == "fault":
            values[list(values)[-1]] = False
        return "IDLE", values


class StatusFile:
    """현장 제어기가 주기적으로 교체하는 상태 파일만 읽는다."""

    def __init__(self, checks, path):
        self.checks = checks
        self.path = Path(path)

    def read(self):
        unknown = dict.fromkeys(self.checks, None)
        try:
            with self.path.open(encoding="utf-8") as file:
                data = json.load(file)
            if not 0 <= time.time() - data["timestamp"] <= 3:
                return "STALE", unknown
            state = data["state"]
            if state not in ("BUSY", "IDLE", "FAULT"):
                return "UNKNOWN", unknown
            values = {name: data["checks"].get(name) for name in self.checks}
            return state, {k: v if type(v) is bool else None for k, v in values.items()}
        except (OSError, TypeError, ValueError, KeyError, AttributeError):
            return "UNKNOWN", unknown
