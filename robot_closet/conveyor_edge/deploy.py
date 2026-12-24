"""Install an isolated Pi user service. Secrets stay in the ignored runtime directory."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
OLD=ROOT.parent/"conveyor_pi"
sys.path.insert(0,str(OLD))
from pair import HOST,KNOWN,validate_host
from people.person_guard import BOX_DIGEST,BOX_MODEL,MODEL,SHA256,PALM,PALM_HASH

validate_host()
runtime=ROOT/"runtime"
runtime.mkdir(exist_ok=True)
if not KNOWN.is_file():
    raise SystemExit("Pair the Pi first")
ssh=["ssh","-T","-o","StrictHostKeyChecking=yes","-o","HostKeyAlgorithms=ssh-ed25519",
     "-o",f'UserKnownHostsFile="{KNOWN.as_posix()}"',"-o","GlobalKnownHostsFile=none",
     "-o","UpdateHostKeys=no","-o","ConnectTimeout=10","-o","ServerAliveInterval=10",
     "-o","ServerAliveCountMax=6","ssafy@"+HOST]
if len(sys.argv)>1:
    action=sys.argv[1]
    cmd={"virtual":"systemctl --user start conveyor-edge.service",
         "physical":"systemctl --user start conveyor-edge-local.service",
         "status":"systemctl --user status conveyor-edge.service conveyor-edge-local.service --no-pager",
         "stop":"systemctl --user stop conveyor-edge-local.service conveyor-edge.service"}[action]
    raise SystemExit(subprocess.call([*ssh,cmd]))
if (runtime/"field-active.json").exists():
    raise SystemExit("현장 콘솔을 종료한 뒤 설치하세요.")
models=runtime/"models"
models.mkdir(exist_ok=True)
assets={}
if (models/BOX_MODEL).is_file():
    assets[BOX_DIGEST]=base64.b64encode((models/BOX_DIGEST).read_bytes()).decode()
    yolov8=(BOX_MODEL,(models/BOX_DIGEST).read_text(encoding="ascii").strip())
else:
    yolov8=(MODEL,SHA256)
for name,digest in (yolov8,(PALM,PALM_HASH)):
    path=models/name
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
        raise SystemExit(f"{name} 파일 확인 필요 · people/README.md 참조")
    assets[name]=base64.b64encode(path.read_bytes()).decode()
sources={path.name:path.read_text(encoding="utf8") for path in
         (ROOT/"control.py",ROOT/"device.py",ROOT/"people/person_guard.py",ROOT/"sorting/virtual_sort.py",ROOT/"field/speed/exit_watch.py",
          ROOT/"automatic/virtual_cycle.py",ROOT.parents[1]/"ros2_ws/src/store_robots/store_robots/motion.py",
          OLD/"pi_agent.py",OLD/"marker_vision.py",OLD/"side_trial.py")}
script=(ROOT/"provision.py").read_text(encoding="utf8")+f"\ninstall({sources!r},{HOST!r},{assets!r})\n"
with (runtime/"deploy.log").open("w",encoding="utf8") as log:
    child=subprocess.Popen([*ssh,"python3 -u - 2>&1"],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    child.stdin.write(script.encode())
    child.stdin.close()
    configured=False
    for raw in child.stdout:
        line=raw.decode(errors="replace").rstrip()
        if line.startswith("CONFIG "):
            config=json.loads(line[7:])
            tmp=runtime/"device.tmp"
            tmp.write_text(json.dumps(config),encoding="utf8")
            tmp.replace(runtime/"device.json")
            configured=True
            line="READY: HTTPS configured. Virtual motor only."
        print(line,flush=True)
        print(line,file=log,flush=True)
    raise SystemExit(child.wait() or int(not configured))
