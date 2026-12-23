"""Executed on the paired Pi through a single authenticated SSH session."""
from pathlib import Path
import base64
import tempfile
import json
import os
import secrets
import subprocess
import sys
import time

os.umask(0o077)
root = Path.home()/".local/share/smart-store-edge"
data = root/"data"
app = root/"app"
for directory in (data,app):
    directory.mkdir(parents=True,exist_ok=True)
py = Path.home()/".local/share/smart-store-conveyor/venv/bin/python"


def run(*cmd,**kw):
    return subprocess.run([str(x) for x in cmd],check=True,**kw)


def service(*args,**kw):
    return run("systemctl","--user",*args,**kw)


def install(sources,host,assets):
    if subprocess.call(["systemctl","--user","is-active","--quiet","conveyor-edge-local"])==0:
        raise RuntimeError("Stop hardware mode at the site before deploying")
    if not py.exists():
        raise RuntimeError("Install the conveyor camera venv first")
    run(py,"-c","import cv2,numpy,gpiod;print('OpenCV',cv2.__version__,flush=True)")
    deps = root/"deps"
    env = dict(os.environ,PYTHONPATH=str(deps))
    check = [py,"-c","import fastapi,uvicorn,pydantic;assert pydantic.VERSION.startswith('2.')"]
    if subprocess.call(check,env=env,stderr=subprocess.DEVNULL):
        run(py,"-m","pip","--isolated","install","--disable-pip-version-check","--no-input",
            "--progress-bar","off","--target",deps,"--upgrade","--only-binary=:all:",
            "--index-url","https://pypi.org/simple","--timeout","25","--retries","2",
            "fastapi>=0.115,<1","uvicorn>=0.30,<1","pydantic>=2,<3")
    run(*check,env=env)
    print("Pi",Path("/proc/device-tree/model").read_text().rstrip("\x00"),os.cpu_count(),"cores",
          Path("/proc/meminfo").read_text().splitlines()[0])
    with tempfile.TemporaryDirectory(dir=data) as tmp:
        folder=Path(tmp)
        (folder/"person_guard.py").write_text(sources["person_guard.py"])
        for name,content in assets.items():
            (folder/name).write_bytes(base64.b64decode(content,validate=True))
        run(py,"-B","-c","from person_guard import Detector, MODEL; Detector(MODEL)",
            cwd=folder,env=env)
        for model in ("parts.onnx","palm.onnx","parts-box.onnx","parts-box.sha256"):
            if (folder/model).exists():
                (folder/model).replace(data/model)
    if not (data/"cert.pem").exists():
        run("openssl","req","-x509","-newkey","rsa:3072","-nodes","-days","365",
            "-subj","/CN=smart-store-edge","-addext","subjectAltName=IP:"+host,
            "-keyout",data/"key.pem","-out",data/"cert.pem",stderr=subprocess.DEVNULL)
    if not (data/"token").exists():
        (data/"token").write_text(secrets.token_urlsafe(36))
    for name,src in sources.items():
        compile(src,name,"exec")
        (app/(name+".new")).write_text(src)
    for name in sources:
        (app/(name+".new")).replace(app/name)
    run(py,"-B","-c","import device",env=env,cwd=app)
    units=Path.home()/".config/systemd/user"
    units.mkdir(parents=True,exist_ok=True)
    for name,real in [("conveyor-edge",False),("conveyor-edge-local",True)]:
        other = "conveyor-edge" if real else "conveyor-edge-local"
        restart = "no" if real else "on-failure"
        unit=f"""[Unit]
Description=Smart Store Conveyor {name}
Conflicts={other}.service
[Service]
Type=simple
WorkingDirectory={app}
Environment=PYTHONPATH={deps}
Environment=OPENBLAS_NUM_THREADS=1
Environment=EDGE_LOCAL_PHYSICAL={int(real)}
ExecStart={py} -B -u {app}/device.py
Restart={restart}
RestartSec=5
TimeoutStopSec=10
UMask=0077
NoNewPrivileges=true
"""
        if not real:
            unit+="[Install]\nWantedBy=default.target\n"
        (units/(name+".service")).write_text(unit)
    service("daemon-reload")
    if subprocess.call(["systemctl","--user","is-active","--quiet","conveyor-edge-local"] )==0:
        raise RuntimeError("Local hardware mode already active, stop it at the site first")
    linger=["loginctl","show-user",str(os.getuid()),"--property=Linger","--value"]
    if subprocess.check_output(linger,text=True).strip()!="yes":
        subprocess.run(["loginctl","--no-ask-password","enable-linger",os.environ["USER"]],timeout=8)
    print("Linger:",subprocess.check_output(linger,text=True).strip(),flush=True)
    service("enable","conveyor-edge.service")
    service("restart","conveyor-edge.service")
    time.sleep(3)
    service("is-active","conveyor-edge.service")
    service("is-active","conveyor-edge.service")
    print("CONFIG "+json.dumps(dict(host=host,cert=(data/"cert.pem").read_text(),token=(data/"token").read_text())),flush=True)
