"""Enroll the conveyor Pi only after matching an independently verified fingerprint."""
import base64
from ipaddress import IPv4Address
import os
from hashlib import sha256
from pathlib import Path
import re
import shutil
import subprocess

HOST = os.environ.get("SMART_STORE_CONVEYOR_PI_HOST", "").strip()
KNOWN = Path(__file__).resolve().parent / "runtime" / "known_hosts"


def validate_host():
    try:
        IPv4Address(HOST)
    except ValueError as exc:
        raise SystemExit("Set SMART_STORE_CONVEYOR_PI_HOST to the Pi IPv4 address.") from exc


def verified_entry(lines, expected):
    for line in lines.splitlines():
        fields = line.split()
        if len(fields) < 3 or fields[:2] != [HOST, "ssh-ed25519"]:
            continue
        blob = base64.b64decode(fields[2], validate=True)
        if len(blob) != 51 or not blob.startswith(b"\0\0\0\x0bssh-ed25519\0\0\0\x20"):
            continue
        actual = "SHA256:" + base64.b64encode(sha256(blob).digest()).decode().rstrip("=")
        if actual == expected:
            return " ".join(fields[:3]) + "\n"
    raise ValueError("지문이 일치하지 않거나 키를 받지 못했습니다. 기존 설정을 유지합니다.")


def read_host_key():
    programs = [shutil.which("ssh-keyscan")]
    git = shutil.which("git")
    if git:
        bundled = Path(git).resolve().parents[1] / "usr/bin/ssh-keyscan.exe"
        if bundled.is_file():
            programs.insert(0, str(bundled))
    for program in filter(None, programs):
        keys = subprocess.run([program, "-T", "5", "-t", "ed25519", HOST],
                              capture_output=True, timeout=10, text=True)
        if keys.stdout.strip():
            return keys.stdout
    raise ValueError("공개 키를 받지 못했습니다. Pi의 SSH 연결과 ssh-keyscan 설치를 확인하세요.")


def main():
    validate_host()
    print("기존에 Pi를 확인하고 연결한 PC에서 저장된 ED25519 지문을 조회하세요.")
    print(f"ssh-keygen -F {HOST} -l")
    print("이미 인증된 Pi 세션에서는 ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub")
    expected = input("확인한 SHA256: 값만 입력하세요. 취소는 Enter > ").strip()
    if not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", expected):
        raise ValueError("유효한 SHA256 지문이 필요합니다.")
    entry = verified_entry(read_host_key(), expected)
    KNOWN.parent.mkdir(exist_ok=True)
    if KNOWN.exists():
        if KNOWN.read_text(encoding="ascii").strip() != entry.strip():
            raise ValueError("이 프로젝트에 다른 키가 등록되어 있습니다. 장비 교체 여부를 확인하세요.")
    else:
        with KNOWN.open("x", encoding="ascii", newline="\n") as f:
            f.write(entry)
    print("컨베이어 전용 SSH 지문 확인 완료. start.cmd로 영상을 확인하세요.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        raise SystemExit(str(e))
