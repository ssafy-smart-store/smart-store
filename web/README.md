# Smart Store Frontend (Vue 3 + Vite)

고객 상품 주문 화면과 관리자 공정 모니터링 화면을 하나의 Vue 프로젝트로 구현했다.
별도 Vue Router 없이 URL 경로에 따라 화면을 선택한다.

| URL | 화면 |
|---|---|
| http://localhost:5173/ | 고객 상품 목록, 장바구니, 주문 |
| http://localhost:5173/#orders | 고객 주문 조회 |
| http://localhost:5173/admin | 관리자 주문/로봇 현황 |

## 실행

Node.js 24 이상을 기준으로 개발했다. 먼저 옆 폴더 smart-store-backend의 서버를 실행한 뒤 이 폴더에서:

```bash
npm ci
cp .env.example .env
npm run dev
```

기본 Backend 주소는 http://127.0.0.1:3000이다. 필요한 경우 .env의 VITE_BACKEND_TARGET을 수정한다.
Vite는 /api와 /ws를 Back으로 프록시한다. 로컬 실행을 위한 설계이며 실제 배포 시 SPA fallback 및 API/WebSocket 역방향 프록시가 필요하다.

## 주요 구성

```
smart-store-frontend/
├── src/
│   ├── views/
│   │   ├── Customer.vue      # 상품, 장바구니, 주문 조회
│   │   └── Admin.vue         # 주문/공정, 로봇 상태, 정지/재처리
│   ├── components/
│   │   ├── ProductVisual.vue # 임시 상품 이미지
│   │   └── Status.vue        # 상태 배지
│   ├── App.vue               # 화면 경로 구분
│   ├── api.js                # REST API 및 WebSocket 주소
│   ├── useLive.js            # WS 연결/재연결
│   ├── format.js             # 표시용 데이터 변환
│   ├── styles.css            # 반응형 스타일
│   └── main.js
├── tests/flows.spec.js       # 브라우저 통합 테스트
├── playwright.config.js
├── vite.config.js
├── package.json
└── .env.example
```

## 고객 기능

- DB 상품 목록, 상품명 검색, 재고/가격 표시
- 장바구니 상품 추가/삭제/수량 조절, 합계
- localStorage 기반 장바구니와 고객 게스트 ID, 최근 조회 주문 유지
- 주문 API 연동 및 접수 후 자동으로 주문 조회 화면 이동
- 주문별 공정 진행률 및 정상 출고 수량 확인
- WebSocket 실시간 갱신, 연결이 끊기면 2초 REST polling

상품 종류가 아직 미확정이므로 중립적인 임시 패키지 아이콘으로 표시한다. 상품 이미지와 이름은 실제 도메인 결정 후 교체해야 한다.

## 관리자 기능

- 주문 상태 집계 및 검색/상태 필터
- TurtleBot3, SO-101, Dobot, 컨베이어의 Back 기록상 작업 상태
- 주문 상품, 마커 ID, 순차 작업과 진행률 확인
- ArUco 검수 결과 (기대 마커/검출 마커, 정상/불일치)
- 확인 대화상자를 통한 정지 요청 및 MOCK 재처리
- 실시간 WebSocket 수신 및 REST 재조회

REAL 모드에서는 안전 복구 절차가 미구현이므로 재처리 비활성화.
장비 상태는 물리 안전 상태가 아니며 실제 비상정지를 대체하지 않는다.

## 테스트 및 빌드

```bash
npm run build
```

Backend도 npm ci를 수행한 상태에서:

```bash
npx playwright install chromium
npm test
```

통합 테스트는 격리된 인메모리 SQLite MOCK Backend(3010번)와 Vite(5173번)를 실행한다.
일반 개발용 Vite 서버가 이미 실행 중이라면 종료한 후 테스트한다.
기존 브라우저 바이너리가 있다면 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH 환경 변수로 경로를 전달할 수 있다.
실제 로봇이나 실물 상품은 테스트에 사용하지 않는다.

## 제한 사항

- 인증/결제 없는 로컬 시연 MVP다. 고객 주문 ID 조회 및 관리자 화면도 인증되지 않으므로 외부 공개 금지.
- 주문 POST 결과가 불명확한 경우 자동 재주문하지 않는다. 관리자 확인 후 재주문 가능하다.
- Backend의 주문 중복 방지 토큰은 아직 미구현이다.
- Python ROS2 Gateway와 실제 장비 통합은 별도 단계다.
