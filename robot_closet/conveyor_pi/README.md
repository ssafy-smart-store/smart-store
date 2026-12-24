# 라즈베리파이 연결과 카메라 환경

Pi와 노트북을 같은 내부망에 연결한다. Windows PowerShell에서 Pi의 IPv4 주소를 설정하고 저장소 루트에서 아래 절차를 실행한다.

```powershell
$env:SMART_STORE_CONVEYOR_PI_HOST = '<Pi IPv4 주소>'
Set-Location .\robot_closet\conveyor_pi
.\pair.cmd
..\..\.venv\Scripts\python.exe -X utf8 -B .\edge\prepare.py
```

`pair.cmd`에는 별도로 확인한 SSH ED25519 공개키의 SHA-256 지문을 입력한다. 이미 신뢰하는 장비 세션에서는 `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`로 지문을 확인할 수 있다. 등록한 값은 프로젝트의 `runtime/known_hosts`에 저장된다.

독립 컨베이어 서비스는 Pi 사용자 가상환경 `~/.local/share/smart-store-conveyor/venv`를 사용한다. 가상환경에 Python OpenCV, NumPy, gpiod 2.x가 있어야 한다. 설치 및 관리자 웹 실행은 [컨베이어 README](../conveyor_edge/README.md)를 참고한다.
