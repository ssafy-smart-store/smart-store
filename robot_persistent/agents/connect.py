"""Start the configured agent on the device that owns the status file."""
import json
import os
from pathlib import Path
import sys

from agent import main

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("python3 connect.py /path/to/status.json")
    root = Path(__file__).resolve().parent
    profile = json.loads((root / "device.json").read_text(encoding="utf-8"))
    os.environ["DEVICE_TOKEN"] = profile["token"]
    sys.argv = [sys.argv[0], profile["robot"], "--host", profile["host"],
                "--port", "5222", "--ca", str(root / "server.crt"),
                "--status-file", sys.argv[1]]
    main()
