import argparse
import json
import os
import socket
import ssl
import sys
import threading
import time
from pathlib import Path

from adapters import StatusFile, VirtualDevice

DEVICES = json.loads(Path(__file__).with_name("devices.json").read_text(encoding="utf-8"))
stop = threading.Event()


def simulator_input(device):
    for line in sys.stdin:
        mode = line.strip()
        if mode == "drop_done":
            device.drop_done = True
            continue
        if mode in ("normal", "busy", "fault", "silent", "no_heartbeat"):
            device.mode = mode
    stop.set()


def serve(sock, args, device):
    def send(**message):
        sock.sendall((json.dumps(message) + "\n").encode())

    send(type="HELLO", robot=args.robot, token=os.environ["DEVICE_TOKEN"],
         source="virtual" if args.virtual else "external", pid=os.getpid())
    sock.settimeout(0.15)
    next_beat = 0
    previous = None
    buffer = b""
    while not stop.is_set():
        now = time.monotonic()
        mode = getattr(device, "mode", "external")
        if now >= next_beat or previous != mode:
            next_beat = now + 1
            previous = mode
            if mode != "no_heartbeat":
                state, checks = device.read()
                send(type="HEARTBEAT", state=state, checks=checks, mode=mode)
        try:
            data = sock.recv(4096)
        except socket.timeout:
            continue
        if not data:
            return
        buffer += data
        if len(buffer) > 16384:
            return
        while b"\n" in buffer:
            line, buffer = buffer.split(b"\n", 1)
            request = json.loads(line)
            if getattr(device, "mode", "") in ("silent", "no_heartbeat"):
                continue
            if request.get("type") in ("STAGE_START", "STAGE_DONE"):
                if request["type"] == "STAGE_DONE" and getattr(device, "drop_done", False):
                    device.drop_done = False
                    continue
                # 시뮬레이션 공정 알림에만 응답한다.
                send(type=request["type"] + "_ACK", command_id=request["command_id"],
                     request_id=request["request_id"], order_id=request["order_id"],
                     command=request["command"], task_id=request["task_id"])
                continue
            if request.get("type") != "CHECK_READY":
                continue
            state, checks = device.read()
            ready = state == "IDLE" and all(value is True for value in checks.values())
            send(type="CHECK_RESULT", request_id=request["request_id"],
                 ready=ready, state=state, checks=checks)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("robot", choices=DEVICES)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5241)
    parser.add_argument("--ca")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--virtual", action="store_true")
    source.add_argument("--status-file")
    args = parser.parse_args()
    if not os.getenv("DEVICE_TOKEN"):
        parser.error("DEVICE_TOKEN 환경 변수가 필요합니다.")
    if args.host != "127.0.0.1" and not args.ca:
        parser.error("공유기 연결에는 --ca 인증서가 필요합니다.")
    context = ssl.create_default_context(cafile=args.ca) if args.ca else None
    checks = DEVICES[args.robot]["checks"]
    if args.virtual:
        device = VirtualDevice(checks)
        threading.Thread(target=simulator_input, args=(device,), daemon=True).start()
    else:
        device = StatusFile(checks, args.status_file)

    while not stop.is_set():
        try:
            with socket.create_connection((args.host, args.port), timeout=3) as sock:
                if context:
                    with context.wrap_socket(sock, server_hostname=args.host) as secure:
                        serve(secure, args, device)
                else:
                    serve(sock, args, device)
        except (OSError, ValueError, KeyError) as exc:
            print(args.robot, exc, file=sys.stderr)
        stop.wait(1)


if __name__ == "__main__":
    main()
