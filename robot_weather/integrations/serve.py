"""Run the upstream recommendation API on a loopback port owned by this session."""
import socket
import sys
import threading

import uvicorn
from ondo_ai.service import app

with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))

    def monitor():
        sys.stdin.read()
        server.should_exit = True

    threading.Thread(target=monitor, daemon=True).start()
    print(listener.getsockname()[1], flush=True)
    server.run(sockets=[listener])
