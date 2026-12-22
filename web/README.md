# Smart Store Frontend (Vue 3 + Vite)

**`web/`에서 `npm run dev`를 한 번만 실행하면 고객과 관리자 화면에 모두 접속할 수 있다.** 두 화면은 같은 프론트엔드 서버를 사용하며 접속 주소가 다르다.

상품 조회와 주문, 재고 관리까지 사용하려면 **터미널 2개**에서 서버를 하나씩 실행한다.

| 터미널 | 폴더 | 역할 | 기본 포트 |
|---|---|---|---|
| 1 | `backend/` | API와 실시간 상태 업데이트 | 3000 |
| 2 | `web/` | 고객·관리자 화면 제공 | 5173 |

## 처음 실행할 때

Node.js 24 이상과 npm이 필요하다. 팀 기준 버전은 Node.js 24다.
각 터미널을 저장소 루트(`smart-store/`)에서 열고 실행한다. 이미 해당 폴더에 있다면 첫 줄의 `cd`는 생략한다.

**`cp .env.example .env`는 각 폴더에서 최초 1회만 실행한다.** 이미 `.env`가 있다면 기존 설정을 덮어쓰지 않도록 이 줄을 건너뛴다.

### 1. 터미널 1에서 백엔드 실행

```bash
cd backend
npm ci
cp .env.example .env  # 최초 1회만
npm start
```

실제 로봇 없이 시연하려면 `backend/.env`의 `ROBOT_MODE=MOCK`을 사용한다. 예제 파일의 기본값이다.

### 2. 터미널 2에서 프론트엔드 실행

터미널 1은 실행 중인 상태로 두고 새 터미널을 연다.

```bash
cd web
npm ci
cp .env.example .env  # 최초 1회만
npm run dev
```

### 3. 브라우저에서 화면 열기

두 서버를 실행한 상태에서 [고객 화면](http://127.0.0.1:5173/)과 [관리자 화면](http://127.0.0.1:5173/admin)을 각각 새 탭에 열면 동시에 확인할 수 있다.
Vite가 다른 포트를 표시하면 터미널에 나온 주소를 사용하고, 관리자 화면은 그 주소 뒤에 `/admin`을 붙인다.

## 다시 실행할 때

평소에는 저장소 루트에서 터미널 2개를 열고 아래 명령만 실행한다.
팀원이 패키지를 추가하는 등 `package-lock.json`이 변경됐다면 해당 폴더에서 서버를 시작하기 전에 `npm ci`를 다시 실행한다.

**터미널 1 · 백엔드**

```bash
cd backend
npm start
```

**터미널 2 · 프론트엔드**

```bash
cd web
npm run dev
```

서버를 종료하려면 각 터미널에서 `Ctrl+C`를 누른다.

## 화면별 접속 주소

| URL | 화면 |
|---|---|
| http://127.0.0.1:5173/ | 고객 상품 선택·장바구니·주문 |
| http://127.0.0.1:5173/#orders | 고객 주문 도착 여부 조회 |
| http://127.0.0.1:5173/admin | 관리자 공정 현황 |
| http://127.0.0.1:5173/admin#robots | 로봇 상태·개별 정지·재처리 |
| http://127.0.0.1:5173/admin#orders | 주문 관리 |
| http://127.0.0.1:5173/admin#inventory | 재고 현황 |

## 화면은 열리는데 데이터가 보이지 않을 때

터미널 1에서 백엔드가 실행 중인지 확인한다.

Windows에서는 [저장소의 PowerShell 실행 절차](../README.md#windows-powershell에서-실행)를 따른다.

Vite는 `/api`와 `/ws`를 기본 `http://127.0.0.1:3000`으로 프록시한다.
변경하려면 `.env`의 `VITE_BACKEND_TARGET`을 지정한다.

## 화면

고객은 주문 상품 전체의 수령 가능 여부를 확인한다. 일부 상품만 도착하면 계속 이송 중으로 표시한다.
관리자는 공정 현황, 장비 상태, 주문 관리, 재고 현황을 개별 메뉴에서 확인한다.
장비별 정지와 재처리, MOCK Home 복구 표시를 제공하며 오류 재현 버튼은 표시하지 않는다.
카메라 서비스를 설정하면 RealSense 컬러 영상을 공용 영역이나 장비별 CCTV 카드에 표시하고, USB 컬러 카메라를 SO-ARM 카드에 연결할 수 있다. RealSense의 중앙 거리값은 별도 API로 제공한다. [카메라 실행 가이드](../docs/web-mvp/guides/REALSENSE_INTEGRATION.md)
인증·결제가 없는 로컬 시연용 화면이다.

## 검증

`backend/`와 `web/`에서 각각 `npm ci`를 완료한 뒤 실행한다.

```bash
npm run test:unit
npm run build
npx playwright install chromium
npm test
```

PowerShell에서는 위 명령의 `npm`과 `npx`를 각각 `npm.cmd`와 `npx.cmd`로 실행한다.
프런트엔드나 백엔드 변경을 푸시하면 [Windows GitHub Actions 검사](../.github/workflows/windows-web.yml)가 백엔드 테스트, 프런트엔드 빌드, Chromium 통합 테스트를 실행한다.

브라우저 통합 테스트는 인메모리 DB의 MOCK Backend(3010)와 단일 Vite 서버(5173)를 실행한다.
기존 3010/5173 서버를 종료한 후 실행한다.
테스트에서만 `ENABLE_MOCK_FAULTS=true`를 사용한다.
기존 Chromium을 사용하려면 `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`를 지정한다.
API 명세는 `../backend/docs/API_SPEC.md`를 참고한다.
