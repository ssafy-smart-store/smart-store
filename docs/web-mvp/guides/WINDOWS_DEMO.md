# Smart Store Windows 시연 가이드

이 문서는 Windows PC 한 대에서 고객 화면과 관리자 화면을 띄우고, 주문 한 건이 완료되는지 확인하는 방법을 안내합니다. 예제는 `MOCK` 모드를 사용합니다. 이 모드에서는 연결된 로봇 없이도 프로그램이 로봇 작업을 흉내 냅니다. 실물 로봇으로 시연할 때는 [ROS Gateway 연동 방법](../../../README.md#실행-ros-gateway-연동)을 사용합니다.

- **백엔드(`backend`)**는 주문을 받고 상품 재고와 주문 진행 상태를 저장하는 프로그램입니다. 먼저 실행합니다.
- **프런트엔드(`web`)**는 브라우저에 고객 화면과 관리자 화면을 보여 주는 프로그램입니다. 백엔드를 켠 뒤 실행합니다.

## 1. 준비하기

1. [Node.js 다운로드 페이지](https://nodejs.org/en/download)에서 **Node.js 24 LTS의 Windows 설치 파일**을 받아 설치합니다. 설치한 뒤 이미 열려 있던 터미널은 닫고 다시 엽니다.
2. 팀에서 받은 최신 `smart-store` 폴더를 준비합니다. 파일 탐색기로 열었을 때 그 안에 `backend`와 `web` 폴더가 나란히 있으면 올바른 위치입니다. Mac에서 쓰던 `node_modules` 폴더는 건너뛰고, 아래 설치 명령으로 Windows에 필요한 파일을 받습니다. 첫 설치에는 인터넷 연결이 필요합니다.
3. 아래의 **PowerShell**과 **Git Bash** 중 하나를 고릅니다. 같은 종류의 터미널을 **두 개** 열고, 두 창 모두 `smart-store` 폴더에서 시작합니다. PowerShell은 파일 탐색기에서 해당 폴더를 연 뒤 주소창에 `powershell`을 입력하면 열립니다. Git Bash는 [Git for Windows](https://gitforwindows.org/)를 설치한 뒤 해당 폴더에서 마우스 오른쪽 버튼을 눌러 **Open Git Bash here** 또는 **Git Bash Here**를 선택합니다. Windows 11에서는 **더 많은 옵션 표시**를 눌러 메뉴를 찾을 수 있습니다.
4. 첫 번째 터미널에 `node -v`를 입력합니다. `v24.`로 시작하면 아래 단계로 넘어갑니다.

`npm ci`는 프로젝트에 필요한 패키지를 설치합니다. 처음 설치할 때와 패키지 목록이 바뀌었을 때 실행합니다. `.env`는 실행 설정 파일이며, 아래 명령은 파일이 없을 때만 예제 설정을 복사합니다. 기존 `backend/.env`가 있다면 백엔드를 시작하기 전에 메모장으로 열어 `ROBOT_MODE=MOCK`인지 확인합니다.

## 2-A. PowerShell에서 실행

명령은 한 줄씩 실행합니다. PowerShell에서는 `npm.cmd`를 사용하면 `npm.ps1`이 실행 정책에 막히는 경우에도 npm을 실행할 수 있습니다.

**첫 번째 창에서 백엔드 실행**

```powershell
Set-Location backend
npm.cmd ci
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm.cmd start
```

`Smart Store API: http://127.0.0.1:3000 (MOCK)`가 나오면 백엔드가 켜진 것입니다. 이 창을 열어 둡니다.

**두 번째 창에서 프런트엔드 실행**

```powershell
Set-Location web
npm.cmd ci
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm.cmd run dev
```

`http://127.0.0.1:5173/` 주소가 나오면 프런트엔드가 켜진 것입니다. 브라우저에서 시연하는 동안 두 창을 모두 열어 둡니다.

## 2-B. Git Bash에서 실행

명령은 한 줄씩 실행합니다. Git Bash에서는 `npm`으로 실행하고, `cp`로 설정 파일을 복사합니다.

**첫 번째 창에서 백엔드 실행**

```bash
cd backend
npm ci
if [ ! -f .env ]; then cp .env.example .env; fi
npm start
```

`Smart Store API: http://127.0.0.1:3000 (MOCK)`가 나오면 첫 번째 창을 열어 둡니다.

**두 번째 창에서 프런트엔드 실행**

```bash
cd web
npm ci
if [ ! -f .env ]; then cp .env.example .env; fi
npm run dev
```

`http://127.0.0.1:5173/` 주소가 나오면 브라우저를 엽니다. 시연 중에는 두 창을 모두 열어 둡니다.

## 3. 주문 한 건으로 확인하기

1. 브라우저에서 [백엔드 상태](http://127.0.0.1:3000/api/health)를 엽니다. 화면에 `"status":"ok"`와 `"robot_mode":"MOCK"`가 보이면 주문을 받을 준비가 된 것입니다.
2. [고객 화면](http://127.0.0.1:5173/)에서 상품 A를 한 개 담고 **주문하기**를 누릅니다. **주문이 접수되었습니다.** 안내와 주문 번호가 표시됩니다.
3. 다른 브라우저 탭에서 [관리자 주문 관리](http://127.0.0.1:5173/admin#orders)를 엽니다. 같은 주문 번호를 눌러 상태가 **완료**로 바뀌는지 확인합니다. 고객 화면에서도 **상품 도착**을 확인합니다. 기본 설정에서 상품 한 개의 전체 처리에는 약 7초가 걸립니다.
4. 시연을 끝낼 때는 두 터미널에서 각각 `Ctrl+C`를 눌러 프로그램을 종료합니다.

### 실행 중 문제가 보이면

| 보이는 증상 | 확인할 내용 |
| --- | --- |
| `node` 명령을 찾을 수 없거나 버전이 `v24.`로 시작하지 않음 | Node.js 24 LTS 설치 후 터미널을 새로 열고 `node -v`를 다시 실행합니다. |
| PowerShell에서 `npm.ps1`을 실행할 수 없다는 오류 | 위 PowerShell 예제대로 `npm.cmd`를 사용합니다. |
| `npm ci`가 패키지 다운로드 중 실패함 | 인터넷 연결을 확인하고 `npm ci` 또는 `npm.cmd ci`가 성공한 뒤 다음 명령으로 넘어갑니다. |
| 백엔드가 `REAL`로 표시되거나 화면에서 상품을 불러오지 못함 | 백엔드 상태 주소부터 확인합니다. 로봇 없이 시연할 때는 `backend/.env`의 `ROBOT_MODE=MOCK`과 `web/.env`의 `VITE_BACKEND_TARGET=http://127.0.0.1:3000`을 확인합니다. 파일을 수정한 뒤 해당 프로그램을 다시 실행합니다. |
| 포트가 이미 사용 중이라는 오류 | 예전에 열어 둔 Smart Store가 있는지 확인합니다. 같은 프로그램이 이미 켜져 있으면 기존 창을 사용하거나, 그 창에서 `Ctrl+C`로 종료한 뒤 다시 실행합니다. 기본 포트는 백엔드가 `3000`, 프런트엔드가 `5173`입니다. |
