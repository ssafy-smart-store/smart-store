"""Check the Pi runtime and install missing vision packages in its own venv."""
from pathlib import Path
import subprocess
import sys

CHECK = ("import cv2,numpy; a=cv2.aruco; d=a.getPredefinedDictionary(a.DICT_4X4_50); "
         "a.ArucoDetector(d); assert hasattr(d,'getDistanceToId'); "
         "print('OpenCV',cv2.__version__,'NumPy',numpy.__version__)")


def provision():
    import platform
    import shutil
    root = Path.home()/".local/share/smart-store-conveyor/venv"
    python = root/"bin/python"
    print("Pi",platform.machine(),sys.version.split()[0],flush=True)
    for interpreter in (python,Path(sys.executable)):
        if interpreter.exists() and subprocess.run([interpreter,"-c",CHECK]).returncode == 0:
            print("READY",interpreter,flush=True)
            return
    if not python.exists():
        if root.exists():
            raise SystemExit("Incomplete project environment found, leaving it intact.")
        if shutil.disk_usage(Path.home()).free < 400*1024**2:
            raise SystemExit("Insufficient disk space")
        subprocess.run([sys.executable,"-m","venv","--system-site-packages",root],check=True)
    subprocess.run([python,"-m","pip","--isolated","install","--disable-pip-version-check",
                    "--no-input","--only-binary=:all:","--progress-bar","off",
                    "--index-url","https://pypi.org/simple","--timeout","45",
                    "opencv-python-headless>=4.10,<5"],check=True)
    subprocess.run([python,"-c",CHECK],check=True)
    print("READY",python,flush=True)


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
        from pair import HOST, KNOWN, validate_host
        validate_host()
        if not KNOWN.is_file():
            raise SystemExit("Run pair.cmd first")
        cmd = ["ssh","-T","-o","StrictHostKeyChecking=yes","-o","HostKeyAlgorithms=ssh-ed25519",
               "-o","UpdateHostKeys=no","-o","GlobalKnownHostsFile=none",
               "-o",f'UserKnownHostsFile="{KNOWN.as_posix()}"',"-o","ConnectTimeout=10",
               "-o","ServerAliveInterval=10","-o","ServerAliveCountMax=6",
               "ssafy@"+HOST,"python3 -u - 2>&1"]
        with (KNOWN.parent/"pi-setup.log").open("wb") as log:
            with subprocess.Popen(cmd, stdin=subprocess.PIPE,stdout=subprocess.PIPE) as child:
                child.stdin.write(Path(__file__).read_bytes())
                child.stdin.close()
                for line in child.stdout:
                    log.write(line)
                    log.flush()
                    print(line.decode(errors="replace").rstrip(),flush=True)
        raise SystemExit(child.returncode)
    else:
        provision()
