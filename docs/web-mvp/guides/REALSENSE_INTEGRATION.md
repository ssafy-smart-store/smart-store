# RealSense D435i를 Smart Store 웹 화면에 연결하기

USB로 연결한 **Intel RealSense D435i**의 컬러 영상을 관리자 화면의 **로봇 작업 상태** 메뉴에서 볼 수 있다. 깊이 센서가 측정한 중앙 거리값은 별도 API로 제공한다. 장비가 정해지면 해당 장비의 통신 방식에 맞춰 연결한다.

## 1. 현재 상태

| 항목 | 확인 결과 |
| --- | --- |
| USB 연결 | 이 Ubuntu PC에서 RealSense D435i를 인식했다. USB 연결 속도는 5 Gbps로 확인했다. |
| Python 카메라 도구 | `pyrealsense2` 2.59.2가 설치돼 있고 카메라 한 대를 찾았다. |
| 실제 프레임 수신 | D435i에서 컬러와 깊이 프레임을 동시에 640×480으로 받았다. |
| 관리자 화면 | 한 대의 D435i를 공용 카메라로 표시한다. |
| 웹 백엔드 | 주문과 로봇 상태를 WebSocket으로 전송하며, 영상은 별도의 HTTP 주소로 전달한다. |

[관리자 화면 코드](../../../web/src/views/Admin.vue) · [백엔드 코드](../../../backend/src/app.js)

## 2. 영상이 웹 화면까지 가는 과정

```text
RealSense D435i (USB)
    ↓ 컬러 사진과 깊이 데이터가 연속으로 들어옴
Python 카메라 서비스 (카메라가 꽂힌 Ubuntu PC)
    ↓ 컬러 영상과 중앙 거리값을 제공
Express 백엔드 (기본 포트 3000)
    ├─ 컬러 영상 → Vue 관리자 화면 (기본 포트 5173)
    └─ 중앙 거리값 → 거리 API
```

- **컬러 영상(RGB)**은 일반 웹캠처럼 보이는 영상이다.
- **깊이 데이터(Depth)**에는 센서로부터 각 지점까지의 거리값이 들어 있다. 카메라 서비스는 이 데이터에서 중앙 지점의 거리를 읽는다.
- **프레임**은 영상 한 장이다. JPEG 이미지 여러 장을 하나의 HTTP 연결로 계속 보내는 방식을 **MJPEG**라고 한다. 브라우저는 이 연결을 `<img>`로 열어 움직이는 영상을 보여줄 수 있다. 숫자 거리값은 별도의 API에서 읽는다.

첫 시연은 카메라와 웹 서버, 브라우저를 같은 PC에서 실행하는 구성으로 잡는다. 실제 카메라를 쓰면서도 주문과 로봇 공정은 `MOCK`(가상 모드)으로 실행할 수 있으므로 카메라만 따로 검증할 수 있다.

## 3. 카메라를 단독으로 확인하기

1. Ubuntu 터미널에서 `realsense-viewer`를 열고 왼쪽에 **Intel RealSense D435i**가 보이는지 확인한다.
2. **Stereo Module**의 **Depth**와 **RGB Camera** 스트림을 켠다. 카메라 앞에서 손을 움직여 두 영상이 함께 바뀌는지 확인한다.
3. Viewer의 두 스트림을 끄고 창을 닫는다. 카메라를 쓰는 다른 프로그램이 있다면 그 프로그램에서도 스트림을 종료한다.
4. 같은 PC의 터미널에서 아래 진단 명령을 실행한다. Python이 카메라를 직접 열고, 두 영상의 크기를 출력한 뒤 장치를 반환한다.

```bash
python3 - <<'PY'
import pyrealsense2 as rs

pipeline = rs.pipeline()
config = rs.config()
config.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 30)
config.enable_stream(rs.stream.depth, 640, 480, rs.format.z16, 30)
pipeline.start(config)
try:
    for _ in range(15):
        frames = pipeline.wait_for_frames(3000)
    for name, frame in (
        ("RGB", frames.get_color_frame()),
        ("Depth", frames.get_depth_frame()),
    ):
        if not frame:
            raise RuntimeError(f"{name} 프레임을 받지 못했습니다.")
        print(f"{name}: {frame.get_width()}x{frame.get_height()}")
finally:
    pipeline.stop()
PY
```

`RGB: 640x480`과 `Depth: 640x480`이 모두 나오면 Python에서 두 영상을 읽을 준비가 된 것이다. 명령은 최대 3초 동안 다음 프레임을 기다린다. 오류가 나오면 아래 문제 해결 표에서 해당 항목을 먼저 확인한다.

## 4. 연결 기능의 동작

### 4-1. Python에서 카메라 읽기

카메라 서비스는 USB가 연결된 PC에서 실행하는 프로그램이다. 서비스 한 개가 컬러와 깊이 프레임을 함께 읽고 가장 최근 프레임을 공유한다. 브라우저 탭을 두 개 열어도 카메라는 한 번만 연다.

- 컬러 프레임은 JPEG로 변환해 웹에 전송한다. 전송량을 줄이기 위해 초당 최대 15장을 보낸다.
- 중앙 거리는 깊이 프레임의 중앙 지점에서 읽어 미터 단위로 제공한다. 센서에서 유효한 값을 얻지 못하면 거리 API가 `null`을 반환한다. 컬러 영상 위에서 같은 위치를 표시하려면 두 센서의 영상 좌표를 맞추는 작업이 필요하다.
- 장치 연결이 끊기면 마지막 프레임을 새 영상처럼 계속 보내지 않도록 연결 상태를 갱신하고, 같은 서비스가 USB를 다시 열 수 있게 준비한다. 종료할 때는 카메라를 반환한다.

### 4-2. Express에서 브라우저로 전달하기

아래 주소는 브라우저가 이미 사용하는 Vite의 `/api` 연결을 통해 접근한다.

| 주소 | 응답 내용 |
| --- | --- |
| `GET /api/admin/camera/status` | 카메라 사용 설정, 연결 상태, 최근 프레임 수신 시각 |
| `GET /api/admin/camera/rgb.mjpg` | 실시간 컬러 영상 |
| `GET /api/admin/camera/distance` | 중앙 거리 `distance_m`(미터)와 측정 시각 `captured_at`. 측정 불가 시 거리값은 `null`. |

Express는 Python 서비스의 영상 응답을 프레임이 들어오는 대로 전달한다. 사용자가 페이지를 떠나면 그 브라우저의 영상 연결을 정리한다. 상태와 거리만 일반 JSON 요청으로 처리한다. 현재 프로젝트는 인증 없는 로컬 시연용이므로 첫 연동에서는 이 PC 안에서 접속하는 기본 주소를 사용한다. [Vite 설정](../../../web/vite.config.js) · [기존 백엔드 실행 안내](../../../backend/README.md)

### 4-3. Vue 관리자 화면에 표시하기

**로봇 작업 상태** 메뉴에서 배정된 장비의 CCTV 카드에 컬러 영상을 표시한다. 장비를 지정하지 않은 경우에는 메뉴 상단의 공용 카메라에 표시한다. 프레임이 끊기면 `연결 끊김`으로 표시하고, 프레임이 돌아오면 영상을 다시 연다. 이 메뉴에서 나가면 해당 브라우저의 영상 연결을 닫는다.

### 팀원이 저장소를 내려받은 뒤 카메라 배정하기

**카메라 배정**은 어느 카메라의 영상을 어느 장비 카드에 표시할지 정하는 설정이다. 카메라의 출고 시리얼 번호를 그대로 사용하므로, 같은 USB 카메라를 다른 포트에 꽂아도 기존 장비 카드에서 영상을 볼 수 있다.

팀원이 `git pull`하면 영상 연결 코드와 가이드를 받는다. `backend/.env`와 `backend/camera/.env.json`은 각 PC에서 관리하고 Git에 포함되지 않는다. 이미 설정된 PC에서는 기존 파일을 사용한다. 새 PC에서는 `backend/.env.example`을 참고해 `backend/.env`를 만들고, `backend/camera/.env.json`에는 실제 연결한 카메라의 값을 저장한다.

| 표시할 카드 | `backend/camera/.env.json` 항목 | 이 실습 PC에서 사용한 값 |
| --- | --- | --- |
| 컨베이어 | `serial` | RealSense 시리얼 번호 `244622072444` |
| SO-ARM | `so101_device` | Innomaker 시리얼 번호 `SN0001`이 포함된 `/dev/v4l/by-id`의 영상 장치 경로 |
| Dobot | `dobot_serial` | 두 번째 RealSense 시리얼 번호 `242322073707` |
| 터틀봇 | `turtlebot_url` | 라즈베리파이 영상 주소 `http://192.168.110.174:8080/stream.mjpg` |

컨베이어 카드에 표시하려면 `backend/.env`에 `CAMERA_POSITION=conveyor`를 설정한다. 카메라별 입력값을 확인하는 방법과 서비스 실행 명령은 아래 절차를 따른다.

### 카메라를 지정된 장비 카드에 표시하기

1. RealSense Viewer의 장치 정보에서 카메라의 시리얼 번호를 확인하고 Viewer를 닫는다. Ubuntu의 USB 장치 목록에 표시되는 시리얼 번호와 다를 수 있으므로 RealSense Viewer에 표시되는 번호를 사용한다.
2. `backend/camera/.env.json`에 아래 형식으로 시리얼 번호를 저장한다. 숫자도 큰따옴표로 감싸 문자열로 저장한다. 카메라 서비스를 실행하면 이 파일을 읽어 해당 카메라를 선택한다.

   ```json
   {"serial": "여기에 시리얼 번호 입력"}
   ```

3. `backend/.env`에 카메라 서비스 주소와 표시할 장비를 설정한다. 장비 ID는 `turtlebot3`, `so101`, `conveyor`, `dobot` 중 하나다.

   ```dotenv
   CAMERA_SERVICE_URL=http://127.0.0.1:8001
   CAMERA_POSITION=conveyor
   ```

4. 카메라 서비스와 백엔드를 다시 실행한다.

### SO-ARM에 USB 컬러 카메라 추가하기

Innomaker U20CAM 같은 일반 USB 컬러 카메라는 Linux의 `/dev/v4l/by-id`에서 시리얼 번호가 포함된 영상 장치 경로를 확인한다. `backend/camera/.env.json`의 `so101_device`에 그 경로를 추가하면 SO-ARM 카드에서 컬러 영상을 볼 수 있다. 현재 PC의 설정은 다음과 같다.

```json
{
  "serial": "244622072444",
  "so101_device": "/dev/v4l/by-id/usb-Innomaker_Innomaker-U20CAM-720P_SN0001-video-index0"
}
```

RealSense를 컨베이어 카드에 표시하려면 `CAMERA_POSITION=conveyor`를 적용한다. 두 카메라의 영상 주소는 각각 `/api/admin/camera/rgb.mjpg`와 `/api/admin/camera/so101/rgb.mjpg`다. 거리값은 RealSense에서만 제공한다.

### Dobot에 별도 RealSense 카메라 연결하기

두 번째 RealSense의 시리얼 번호를 `backend/camera/.env.json`의 `dobot_serial`에 문자열로 추가한다. 현재 PC의 Dobot 카메라는 `242322073707`이다. 기존 `serial` 값은 컨베이어 카메라에 사용한다.

Smart Store PC의 별도 터미널에서 아래 명령을 실행하고, `backend/.env`에 `DOBOT_CAMERA_SERVICE_URL=http://127.0.0.1:8002`를 추가한 뒤 백엔드를 다시 시작한다. 관리자 화면의 **Dobot** 카드에서 컬러 영상을 확인할 수 있다.

```bash
cd /home/ssafy/smart-store
python3 backend/camera/realsense_stream.py --dobot --port 8002
```

### 관제 PC에서 로봇과 함께 쓰기 (ROS 토픽 · 작업 중 카메라 양보)

카메라 한 대는 한 프로그램만 열 수 있다. 실제 로봇을 돌리는 관제 PC에서는 Dobot 비전(`realsense2_camera`)과 SO-101 ACT(`lerobot-rollout`)가 카메라를 쓰므로, 카메라 서비스가 직접 열면 로봇 작업이 실패한다. 이때는 `backend/camera/.env.json`을 아래처럼 쓴다.

```json
{
  "dobot_topic": "/dobot/camera/color/image_raw",
  "so101_device": "/dev/v4l/by-path/<act/env.sh의 FRONT_CAM과 같은 경로>",
  "so101_worker_url": "http://127.0.0.1:8100",
  "turtlebot_url": "http://192.168.110.174:8080/stream.mjpg"
}
```

| 항목 | 동작 |
| --- | --- |
| `dobot_topic` | RealSense를 열지 않고 ROS 토픽을 받아 Dobot 카드에 표시한다. `store_robots.launch.py dobot_vision:=true`가 이 토픽을 낸다. |
| `conveyor_topic` | 컨베이어 카메라도 ROS로 띄우면 `serial` 대신 이 항목에 토픽을 적는다. |
| `so101_worker_url` | SO-101 worker가 집기 작업 중(`RUNNING`)이면 카메라를 놓고 카드에 `작업 중`을 표시한다. 작업이 끝나면 영상이 다시 나온다. |

- SO-101 카메라 두 대는 시리얼이 같아서 `/dev/v4l/by-id`로 구분되지 않는다. USB 포트 위치(`/dev/v4l/by-path`)를 쓴다.
- 토픽을 쓰면 ROS Python이 필요하다. 시스템 Python으로 실행한다.

  ```bash
  conda deactivate; source /opt/ros/humble/setup.bash
  python3 backend/camera/realsense_stream.py
  ```

- `backend/.env`에는 두 주소를 같은 서비스로 둔다: `CAMERA_SERVICE_URL=http://127.0.0.1:8001`, `DOBOT_CAMERA_SERVICE_URL=http://127.0.0.1:8001`.

### 터틀봇 라즈베리파이 영상 연결하기

라즈베리파이 접속, FFmpeg 명령, `turtlebot_url` 설정은 [터틀봇 카메라 실행 가이드](TURTLEBOT_CAMERA_GUIDE.md)를 참고한다. Smart Store 카메라 서비스가 라즈베리파이에 한 번 연결해 최신 프레임을 여러 관리자 탭에 공유하며, 연결이 끊기면 다시 접속을 시도한다.

## 5. 실행 순서

1. 카메라가 연결된 PC에서 Viewer를 닫고, 첫 번째 터미널에서 **Python 카메라 서비스**를 실행한다.

   ```bash
   cd /home/ssafy/smart-store
   python3 backend/camera/realsense_stream.py
   ```

   Python 패키지가 없는 Ubuntu PC에서는 Python 3.10 이상을 사용하고, 가상 환경을 만든 뒤 패키지를 설치한다. 아래 명령은 최초 설정용이다. 다음에 실행할 때는 같은 가상 환경을 활성화한 뒤 서비스 명령을 실행한다.

   ```bash
   python3 -m venv "$HOME/.venvs/smart-store-camera"
   source "$HOME/.venvs/smart-store-camera/bin/activate"
   python -m pip install -r backend/camera/requirements.txt
   python backend/camera/realsense_stream.py
   ```
2. 두 번째 터미널에서 **Express 백엔드**를 실행한다. 아래 명령은 카메라 시연 중 생성하는 주문 데이터를 메모리에 보관하므로 서버를 종료하면 시연 데이터가 사라진다.

   ```bash
   cd /home/ssafy/smart-store/backend
   node -v
   # 의존성을 처음 설치하거나 갱신하는 경우 npm ci
   ROBOT_MODE=MOCK DB_PATH=:memory: CAMERA_SERVICE_URL=http://127.0.0.1:8001 npm start
   ```

3. 세 번째 터미널에서 **Vue 화면**을 실행한다. 백엔드와 프런트엔드에는 Node.js 24를 사용한다. 기존 `.env`에 별도 포트가 설정돼 있으면 프런트의 `VITE_BACKEND_TARGET`이 해당 백엔드를 가리키는지 확인한다.

   ```bash
   cd /home/ssafy/smart-store/web
   # 의존성을 처음 설치하거나 갱신하는 경우 npm ci
   npm run dev
   ```

4. 기본 포트를 쓰는 경우 [백엔드 상태](http://127.0.0.1:3000/api/health)에서 `"status":"ok"`를 확인한다. 이어 [관리자 로봇 작업 상태](http://127.0.0.1:5173/admin#robots)를 열어 영상을 확인한다.
5. 시연을 마치면 각 터미널에서 `Ctrl+C`로 종료한다. Python 서비스를 종료한 뒤 Viewer에서 카메라 영상을 다시 열 수 있다.

## 6. 완료 확인

이 PC에서 USB 케이블을 뺐다가 같은 포트에 다시 꽂았을 때 새로고침 없이 스트리밍과 거리 측정이 돌아오는 것을 확인했다.

- [ ] 카메라 앞에서 손을 움직이면 관리자 화면의 컬러 영상이 바로 따라온다.
- [ ] 카메라 정면에 물체를 놓고 가까이 가져오면 거리 API 응답의 `distance_m`이 줄어든다. 평평한 물체를 자로 확인한 위치에 놓아 값의 단위와 대략적인 크기를 확인한다.
- [ ] 브라우저 탭 두 개에서 영상을 동시에 볼 수 있다.
- [ ] USB를 빼면 화면에 연결 끊김이 표시된다. 다시 꽂으면 컬러 영상과 거리 API 응답이 돌아온다.
- [ ] 카메라 서비스가 꺼져 있어도 관리자 화면을 열 수 있다. [고객 화면](http://127.0.0.1:5173/)에서 넣은 가상 주문의 상태가 [관리자 주문 화면](http://127.0.0.1:5173/admin#orders)에 갱신된다.

## 막혔을 때 확인할 곳

| 보이는 증상 | 먼저 확인할 것 |
| --- | --- |
| Viewer에서도 카메라가 안 보인다 | USB를 다시 꽂고 카메라에 데이터 전송이 가능한 케이블을 사용했는지 확인한다. 허브를 사용 중이면 PC의 USB 3 포트에 직접 연결해 본다. |
| `Device or resource busy` | Viewer의 RGB와 Depth 스트림을 끈 뒤 창을 닫는다. 다른 카메라 서비스가 실행 중인지 확인하고 진단을 다시 실행한다. |
| `ModuleNotFoundError: No module named 'pyrealsense2'` | 현재 터미널의 `python3`가 SDK를 설치한 Python 환경인지 확인한다. 가상 환경이나 Conda를 쓰면 다른 Python이 실행될 수 있다. |
| Python 진단은 되지만 웹 영상이 비어 있다 | Python 서비스 로그에 프레임이 들어오는지 확인하고, 이후 Express 상태 주소를 거쳐 마지막으로 Vue 화면을 확인한다. 차례대로 보면 어느 구간에서 끊겼는지 알 수 있다. |
| 영상이 늦게 따라온다 | 전송 프레임 수와 이미지 크기를 낮춰 본다. 시간이 갈수록 지연이 쌓이면 카메라 서비스가 최신 프레임을 보내고 있는지 확인한다. |
| 거리 API가 `null`을 반환한다 | 카메라 정면에 평평하고 불투명한 물체를 놓고 다시 본다. 투명하거나 반사가 심한 물체는 깊이값을 얻기 어려울 수 있다. |
