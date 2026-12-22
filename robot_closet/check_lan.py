import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request

from prepare_lan import prepare, ROOT


def api(path="", body=None):
    req = urllib.request.Request("http://127.0.0.1:5250/api/admin/preflight"+path,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=2) as response:
        return json.load(response)


def wait_for(status):
    for _ in range(70):
        try:
            r = next(r for r in api()["robots"] if r["id"] == "conveyor")
            if r["status"] == status:
                print(status, r["result"])
                assert not r["local"]
                return r
        except OSError:
            pass
        time.sleep(.1)
    raise RuntimeError(status)


def check(dest):
    prepare(dest, "127.0.0.1", ["conveyor"])
    env = dict(os.environ)
    for line in (dest/"server.env").read_text().splitlines():
        key, value = line.split("=", 1)
        env[key] = value.replace("local/", dest.as_posix()+"/")
    server = subprocess.Popen([ROOT.parent/".venv/Scripts/node.exe", "backend/src/server.js"],
                              cwd=ROOT, env=env, stdin=subprocess.PIPE)
    agent = None
    try:
        wait_for("OFFLINE")
        folder = dest/"conveyor"
        status = folder/"status.json"
        agent = subprocess.Popen([sys.executable, "connect.py", str(status)], cwd=folder)
        wait_for("UNCHECKED")
        api("/conveyor/check", {})
        assert wait_for("NOT_READY")["result"]["state"] == "UNKNOWN"
        status.write_text(json.dumps(dict(state="IDLE", timestamp=time.time(),
                          checks=dict(controller=True, belt_stopped=True, camera=True))))
        wait_for("UNCHECKED")
        api("/conveyor/check", {})
        wait_for("READY")
        wait_for("UNCHECKED")
        api("/conveyor/check", {})
        assert wait_for("NOT_READY")["result"]["state"] == "STALE"
        agent.terminate()
        agent.wait(5)
        wait_for("OFFLINE")
    finally:
        if agent and agent.poll() is None:
            agent.terminate()
            agent.wait(5)
        server.communicate(b"q\n",timeout=10)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="lan-test-",dir=ROOT) as tmp:
        check(Path(tmp)/"local")
