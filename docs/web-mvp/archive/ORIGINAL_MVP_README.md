# Smart Store MVP — Front + Back

이 문서는 초기 MVP 배포본의 기록입니다. 현재 저장소의 실행 절차는 [웹·백엔드 문서 안내](../README.md)를 참고하세요.

ArUco 기반 이기종 로봇 협업 스토어의 4일 프로젝트.
1~8단계에서 계획한 웹/백엔드 MVP를 하나의 프로젝트로 구성했다.

## 실행 방법

**Node.js 24 이상**과 npm 필요. macOS / Ubuntu 기준.

압축 해제 후 두 터미널에서 실행.

### 터미널 1 — Back

```bash
cd smart-store-mvp/smart-store-backend
npm ci
cp .env.example .env
npm start
```

### 터미널 2 — Front

```bash
cd smart-store-mvp/smart-store-frontend
npm ci
cp .env.example .env
npm run dev
```

Windows PowerShell에서 환경 파일 복사는 `Copy-Item .env.example .env`를 사용한다.

| 기능 | URL |
|---|---|
| 고객 화면 | http://localhost:5173/ |
| 고객 주문 조회 | http://localhost:5173/#orders |
| 관리자 화면 | http://localhost:5173/admin |
| Back 상태 | http://localhost:3000/api/health |

기본 모드는 MOCK이다. 주문을 등록하면 7단계 공정을 가상 실행한다. 상품 하나마다 약 7초 소요 (기본 설정).

## 통합 시연

1. 고객 화면에서 상품 A, B를 장바구니에 담고 수량을 조절한다.
2. 주문하기 클릭 → Back의 SQLite에 주문 및 공정 목록 등록.
3. 고객 주문 조회 화면에서 진행률을 확인한다.
4. 관리자 화면에서 주문, 각 로봇 작업, ArUco 검수 결과를 확인한다.
5. 오류 시연은 주문하기 전에 아래 명령을 한 번 실행한다.

```bash
curl -X POST http://127.0.0.1:3000/api/dev/mock/fault \
  -H "Content-Type: application/json" \
  -d '{"command":"inspect","type":"MISMATCH"}'
```

이후 주문이 오류 바구니에 분류되면 관리자 주문 상세에서 재처리 → 재처리 확인 버튼으로 MOCK 공정을 재개한다.
처리 중 정지 요청 버튼으로 소프트웨어 정지를 시연할 수 있다.

## 개발 구조

```
smart-store-mvp/
├── smart-store-backend/    Node.js + Express + SQLite
├── smart-store-frontend/   Vue.js + Vite
├── README.md              실행 및 시연
└── TEST_RESULTS.md        검증 결과
```

Backend 인터페이스 상세: smart-store-backend/docs/API_SPEC.md
Front 설명: smart-store-frontend/README.md

Front는 기존 Back API 정의를 변경하지 않고 연동한다.
Vite의 /api, /ws 프록시를 사용하므로 동일한 Front 포트에서 고객/관리자 화면에 접속한다.

## 실제 장비 작업으로 이어갈 때

- 임시 상품 A/B/C, marker_id 10/11/12는 실제 상품/마커 모델로 교체한다.
- Python ROS2 Gateway를 별도 구현하고 각 장비의 Action/Service/Topic을 연결한다.
- 실제 Nav2 지도 좌표와 집기/하역 위치를 확정하고 안전하게 교정한다.
- REAL 모드에서는 인증 토큰, 장비 안전 상태 검증, 통신 장애 처리 및 복구 정책이 필요하다.
- 관리자 정지 요청은 물리 비상정지가 아니다.
- 실물 장비, 실제 인증/결제, 외부 공개 배포는 이번 MVP에 포함하지 않는다.
