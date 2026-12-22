# 터틀봇 카메라를 Smart Store 웹에서 보는 방법

터틀봇에 달린 카메라의 실시간 컬러 영상을 [관리자 화면 → 로봇 작업 상태](http://127.0.0.1:5173/admin#robots)의 **터틀봇 카드**에서 보는 안내서다. 현재 실습 환경에서는 터틀봇 라즈베리파이의 주소가 `192.168.110.174`이고, 카메라는 `/dev/video0`에서 읽는다.

## 어느 컴퓨터에서 무엇을 실행하나요?

| 장소 | 실행할 것 | 하는 일 |
| --- | --- | --- |
| 터틀봇 라즈베리파이 | FFmpeg | 카메라에서 컬러 영상을 읽어 네트워크로 보낸다. |
| Smart Store PC | Python 카메라 서비스 | 라즈베리파이 영상에 한 번 연결해 여러 웹 탭에 공유한다. |
| Smart Store PC | 백엔드와 웹 서버 | 카메라 영상을 관리자 화면의 터틀봇 카드에 표시한다. |

터틀봇 카메라는 카메라 시리얼 번호 대신 **라즈베리파이의 영상 주소**로 등록한다. SO-ARM, 컨베이어, Dobot 카메라의 배정이나 새 PC 설정은 [팀원용 카메라 배정 안내](REALSENSE_INTEGRATION.md#팀원이-저장소를-내려받은-뒤-카메라-배정하기)를 참고한다.

## 1. 처음 한 번 준비하기

### 라즈베리파이에 접속해 카메라 확인하기

터틀봇과 Smart Store PC가 서로 통신할 수 있는 네트워크에 연결됐는지 확인한다. Smart Store PC의 터미널에서 아래 명령을 실행한다. 비밀번호를 묻는다면 터미널에 직접 입력한다. 프롬프트가 `turtlebot4@ubuntu:~$`로 바뀌면 이후 명령은 라즈베리파이에서 실행된다.

```bash
ssh turtlebot4@192.168.110.174
```

라즈베리파이에서 카메라 프레임 한 장을 읽는다. **프레임 수신 성공**이 출력되면 카메라를 읽을 수 있다.

```bash
timeout 8s v4l2-ctl -d /dev/video0 \
  --stream-mmap --stream-count=1 --stream-to=/dev/null \
  && echo "프레임 수신 성공"
```

`ffmpeg -version | head -n 1`로 FFmpeg가 설치되어 있는지 확인한다. `command not found`가 나오면 라즈베리파이에서 아래 명령을 실행한다.

```bash
sudo apt update && sudo apt install ffmpeg
ffmpeg -version | head -n 1
```

### Smart Store PC에 영상 주소 저장하기

Smart Store PC의 저장소에서 `backend/camera/.env.json`을 연다. 처음 만드는 파일이라면 아래 내용을 저장한다. 기존 파일이 있다면 `serial`과 `so101_device` 등 다른 카메라 설정을 보존하고 `turtlebot_url` 항목만 추가하거나 수정한다. 이 파일은 각 PC에 저장하는 설정이므로 저장소를 새로 내려받은 PC에는 직접 만들어야 한다.

```json
{
  "turtlebot_url": "http://192.168.110.174:8080/stream.mjpg"
}
```

라즈베리파이에서 `hostname -I`로 확인한 실습 네트워크 IP가 달라졌다면 SSH 명령, 이 설정의 영상 주소, 아래 FFmpeg 명령의 IP를 함께 바꾼다. 설정을 수정했다면 Smart Store PC의 Python 카메라 서비스를 다시 시작한다.

## 2. 시연할 때 실행하기

### 터틀봇 라즈베리파이 SSH 터미널

아래 명령을 한 번 실행하고 터미널을 열어 둔다. 웹 페이지를 열 때마다 명령을 반복할 필요는 없다.

```bash
ffmpeg -hide_banner -f v4l2 -i /dev/video0 \
  -vf 'fps=10,scale=640:-2' -c:v mjpeg -f mpjpeg \
  -content_type 'multipart/x-mixed-replace;boundary=ffmpeg' \
  -listen 1 http://192.168.110.174:8080/stream.mjpg
```

이 FFmpeg 명령은 한 번에 한 연결을 받는다. 영상 주소를 직접 열어 보았다면 그 탭을 닫고 FFmpeg를 다시 실행한다. 관리자 화면에서는 여러 탭에서 영상을 볼 수 있다.

### Smart Store PC의 터미널 세 개

이미 웹과 카메라 서비스가 실행 중이라면 [관리자 화면](http://127.0.0.1:5173/admin#robots)부터 열어 본다. 처음부터 띄울 때는 아래 명령을 **각각 별도 터미널**에서 실행한다. 저장소가 다른 경로에 있다면 `cd` 뒤의 경로를 바꾼다.

**터미널 1 · 카메라 서비스**

```bash
cd /home/ssafy/smart-store
python3 backend/camera/realsense_stream.py
```

새 PC에서 Python 패키지가 없다는 오류가 나면 [카메라 서비스의 Python 설치 절차](REALSENSE_INTEGRATION.md#5-실행-순서)를 따른다.

**터미널 2 · 백엔드**

```bash
cd /home/ssafy/smart-store/backend
node -v
ROBOT_MODE=MOCK DB_PATH=:memory: CAMERA_SERVICE_URL=http://127.0.0.1:8001 npm start
```

이 명령은 가상 로봇 공정으로 실행하며, 시연 중 만든 주문은 서버를 끄면 사라진다.

**터미널 3 · 웹**

```bash
cd /home/ssafy/smart-store/web
node -v
npm run dev
```

백엔드와 웹의 두 터미널 모두 `node -v`에서 `v24.`로 시작해야 한다. 그보다 낮으면 [Node.js 24 전환 방법](../../../README.md#nodejs-24-확인-ubuntu--macos)을 각 터미널에 적용한다. 처음 의존성을 설치하거나 이전에 낮은 버전으로 설치했다면 해당 폴더에서 Node.js 24로 전환한 뒤 `npm ci`를 실행한다.

### 화면에서 확인하고 종료하기

1. Smart Store PC에서 [관리자 → 로봇 작업 상태](http://127.0.0.1:5173/admin#robots)를 연다.
2. **터틀봇 카드**의 **CCTV · Raspberry Pi**에 `연결됨`이 표시되는지 확인한다. 카메라 앞에서 손을 움직여 실제 영상이 따라오는지 확인한다.
3. 시연이 끝나면 라즈베리파이의 FFmpeg 터미널에서 `Ctrl+C`를 누른다. FFmpeg를 종료하거나 SSH 연결을 닫으면 영상이 끊길 수 있다.

이 실습 PC에서는 라즈베리파이의 실제 영상을 관리자 브라우저 탭 두 개에서 동시에 확인했다.

## 3. 화면이 안 나올 때

| 증상 | 확인할 것 |
| --- | --- |
| SSH 접속이 안 된다 | 터틀봇 전원과 네트워크 연결을 확인한다. 주소가 바뀌었다면 라즈베리파이에서 새 IP를 확인한다. |
| FFmpeg 설치 중 `404 Not Found` | 라즈베리파이에서 `sudo apt update && sudo apt install ffmpeg`를 실행한다. |
| FFmpeg가 실행 중인지 모르겠다 | 라즈베리파이에서 `ps -C ffmpeg -o pid,args`를 실행한다. FFmpeg 명령이 표시되는지 확인한다. |
| 터틀봇 카드에 `연결 끊김`이 뜬다 | FFmpeg가 실행 중인지 확인한다. 직접 연 영상 탭이 있다면 닫고 FFmpeg를 재실행한다. `turtlebot_url`과 FFmpeg의 주소가 같은지도 확인한다. |
| `EADDRINUSE` 또는 포트 사용 중 오류가 난다 | 같은 서버가 이미 실행 중일 수 있다. [관리자 화면](http://127.0.0.1:5173/admin#robots)이나 [백엔드 상태](http://127.0.0.1:3000/api/health)를 먼저 열어 본다. |
| `EBADENGINE`, `bad option`, `Cannot find native binding` 오류가 난다 | 명령을 실행한 터미널에서 Node.js 24를 확인한다. 의존성이 빠졌다면 해당 폴더에서 Node.js 24로 `npm ci`를 다시 실행한다. |

Smart Store PC에서 [터틀봇 카메라 상태](http://127.0.0.1:3000/api/admin/camera/turtlebot3/status)를 열면 연결 상태를 확인할 수 있다. `enabled: true`는 카메라 주소가 등록됐다는 뜻이고, `connected: true`는 최근 영상 프레임을 받았다는 뜻이다.
