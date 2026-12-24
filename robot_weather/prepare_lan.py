"""Build the laptop config and one read-only status agent per external device."""
import argparse
import ipaddress
import json
from pathlib import Path
import secrets
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
AGENTS = ROOT / "agents"


def prepare(dest, host, devices):
    address = ipaddress.IPv4Address(host)
    if not (address.is_private or address.is_loopback) or address.is_unspecified:
        raise ValueError("노트북의 공유기 내부 IPv4 주소를 사용하세요.")
    openssl = shutil.which("openssl") or "C:/Program Files/Git/usr/bin/openssl.exe"
    dest.mkdir()
    config = dest / "openssl.cnf"
    config.write_text("[req]\ndistinguished_name=dn\n[dn]\n", encoding="ascii")
    subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:3072", "-nodes",
                    "-days", "180", "-subj", "/CN=SmartStore",
                    "-addext", "subjectAltName=IP:" + str(address),
                    "-config", "openssl.cnf", "-keyout", "server.key", "-out", "server.crt"],
                   cwd=dest, check=True, stderr=subprocess.PIPE)
    lines = ["DEVICE_HOST=" + str(address), "EXTERNAL_DEVICES=" + ",".join(devices),
             "DEVICE_KEY=local/server.key", "DEVICE_CERT=local/server.crt"]
    for device in devices:
        folder = dest / device
        folder.mkdir()
        for name in ("agent.py", "adapters.py", "devices.json", "connect.py"):
            shutil.copyfile(AGENTS / name, folder / name)
        shutil.copyfile(dest / "server.crt", folder / "server.crt")
        token = secrets.token_urlsafe(32)
        lines.append(f"TOKEN_{device.upper()}={token}")
        profile = dict(host=str(address), robot=device, token=token)
        (folder / "device.json").write_text(json.dumps(profile), encoding="utf-8")
    (dest / "server.env").write_text("\n".join(lines)+"\n", encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("host")
    parser.add_argument("devices", nargs="+", choices=json.loads((AGENTS/"devices.json").read_text(encoding="utf-8")))
    args = parser.parse_args()
    if (ROOT / "local").exists():
        parser.error("local 폴더가 이미 있습니다. 기존 설정을 백업한 후 새로 생성해 주세요.")
    prepare(ROOT / "local", args.host, list(dict.fromkeys(args.devices)))
