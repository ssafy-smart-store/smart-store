# Smart Store Frontend (Vue 3 + Vite)

고객·관리자 화면을 하나의 `web/` 프로젝트에서 실행한다.

| URL | 화면 |
|---|---|
| http://127.0.0.1:5173/ | 고객 상품 선택·장바구니·주문 |
| http://127.0.0.1:5173/#orders | 고객 주문 도착 여부 조회 |
| http://127.0.0.1:5173/admin | 관리자 공정 현황 |
| http://127.0.0.1:5173/admin#robots | 로봇 상태·개별 정지·재처리 |
| http://127.0.0.1:5173/admin#orders | 주문 관리 |
| http://127.0.0.1:5173/admin#inventory | 재고 현황 |

## 실행

Node.js 24와 npm이 필요하다. 저장소 루트에서 `nvm use` 후 실행한다.
먼저 `backend/`에서 의존성을 설치하고 서버를 실행한다.
다음으로 `web/`에서 다음 명령을 실행한다. 기존 `.env`는 보존한다.

```bash
npm ci
# 최초 실행 시에만: cp .env.example .env
npm run dev
```

Vite는 `/api`와 `/ws`를 기본 `http://127.0.0.1:3000`으로 프록시한다.
변경하려면 `.env`의 `VITE_BACKEND_TARGET`을 지정한다.

## 화면

고객은 주문 상품 전체의 수령 가능 여부를 확인한다. 일부 상품만 도착하면 계속 이송 중으로 표시한다.
관리자는 공정 현황, 장비 상태, 주문 관리, 재고 현황을 개별 메뉴에서 확인한다.
장비별 정지와 재처리, MOCK Home 복구 표시를 제공하며 오류 재현 버튼은 표시하지 않는다.
CCTV는 연결 대기 표시이며 실제 스트리밍 연동은 별도다.
인증·결제가 없는 로컬 시연용 화면이다.

## 검증

`backend/`와 `web/`에서 각각 `npm ci`를 완료한 뒤 실행한다.

```bash
npm run test:unit
npm run build
npx playwright install chromium
npm test
```

브라우저 통합 테스트는 인메모리 DB의 MOCK Backend(3010)와 단일 Vite 서버(5173)를 실행한다.
기존 3010/5173 서버를 종료한 후 실행한다.
테스트에서만 `ENABLE_MOCK_FAULTS=true`를 사용한다.
기존 Chromium을 사용하려면 `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`를 지정한다.
API 명세는 `../backend/docs/API_SPEC.md`를 참고한다.
