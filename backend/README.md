# Smart Store Backend (4일 MVP)

ArUco 마커 기반 이기종 로봇 협업 스토어의 주문/공정 제어 서버.
오늘은 고객 Front와 관리자 Front가 실제 로봇 없이 개발할 수 있도록 MOCK 모드를 기본 제공한다.

## 실행 방법

Node.js 24 이상 및 npm이 필요하다. 이 프로젝트는 Node.js 내장 `node:sqlite`를 사용한다.
처음 실행할 때 SQLite 파일과 임시 상품 3개가 자동 생성된다.

```bash
cd backend
npm ci
cp .env.example .env
npm start
```

Windows에서는 [저장소의 PowerShell 실행 절차](../README.md#windows-powershell에서-실행)를 따른다. 백엔드 테스트는 PowerShell에서 `npm.cmd test`로 실행한다.

기본 서버: http://127.0.0.1:3000
DB: data/store.sqlite
개발 중 자동 재시작: `npm run dev`
테스트: `npm test`

## 빠른 정상 주문 테스트

```bash
curl http://127.0.0.1:3000/api/health
curl http://127.0.0.1:3000/api/products
curl -X POST http://127.0.0.1:3000/api/orders \
  -H 'Content-Type: application/json' \
  -d '{"customer_id":"guest-001","items":[{"product_id":1,"quantity":2}]}'
curl http://127.0.0.1:3000/api/admin/orders
```

생성된 order_id를 아래 URL에 넣는다.

```bash
curl http://127.0.0.1:3000/api/orders/1
curl http://127.0.0.1:3000/api/admin/orders/1
curl http://127.0.0.1:3000/api/admin/robots
```

기본 MOCK_DELAY_MS=1000으로 한 상품 공정 7단계가 약 7초 걸린다.
여러 상품을 하나씩 처리하므로 수량 2개의 정상 주문은 약 14초가 걸린다.

## 폴더 구조

```
backend/
├─ src/
│  ├─ server.js        # 실행 진입점
│  ├─ app.js           # Express REST API 및 WebSocket
│  ├─ config.js        # 모드, 포트, DB, Gateway 환경 설정
│  ├─ db.js            # SQLite 스키마, 임시 상품, 주문 트랜잭션
│  └─ orchestrator.js  # FSM, 작업 큐, MOCK 및 HTTP Gateway
├─ tests/
│  └─ api.test.js      # API 및 가상 Gateway 통합 테스트
├─ docs/
│  └─ API_SPEC.md      # Front/로봇 팀의 연동 명세
├─ data/
├─ .env.example
├─ package.json
└─ package-lock.json
```

## 설계 원칙

- 고객은 상품 ID와 수량만 선택한다. 서버가 상품 가격, 마커 ID와 진열 위치를 DB에서 조회한다.
- 주문 접수 시 재고를 예약(가용 재고 차감)하며, 고객 요청의 가격을 신뢰하지 않는다.
- 주문 생성과 재고 차감, 공정 작업 생성은 하나의 DB 트랜잭션이다.
- 하나의 주문/상품 단위 공정만 실행한다. Nav2 도착, Picking, 하역 등 성공 결과 확인 뒤 다음 작업을 실행한다.
- 검출 마커 ID를 Back에서 기대 마커 ID와 대조하고 분류 명령을 별도로 전달한다.
- 오류/정지 상태에서는 작업 큐를 일시 중지한다. MOCK 재처리 요청 후 다시 진행한다.
- 서버 재시작 시 실행 중이던 작업은 실패 처리한다. 실제 로봇 작업을 자동 재전송하지 않는다.
- 실물 상품 손실/반품/폐기/취소 재고 복구는 별도 운영 절차가 필요하다. MOCK 재처리는 재고를 다시 차감하지 않는다.
- 고객과 관리자의 화면/API는 아직 인증 없는 로컬 데모용이며 실제 서비스/외부 네트워크에 노출하지 않는다.

## REAL 연동 유의사항

Back에는 REAL HTTP Gateway 요청 및 결과 수신 로직이 들어 있지만 Python ROS2 Gateway와 장비 드라이버는 인접한 `ros2_ws/`에서 관리한다. 실제 장비 통합은 해당 팀의 별도 검증이 필요하다.
테스트는 가상 HTTP Gateway로 계약을 검증했으며 실제 장비가 연결된 검증은 아니다.
임시 Nav2 좌표, SO-101 위치 및 Dobot 위치는 실제 맵/장비 환경에서 안전하게 교정한 뒤 사용한다.
REAL 모드에서 자동 재시도는 금지되어 있다. 실물 상태를 확인하고 복구 절차를 별도로 구현해야 한다.
API stop은 소프트웨어 정지 요청이며 실제 안전 정지/비상정지 기능을 대체하지 않는다.
실제 장비를 운용하기 전에는 제어자 감독하에 장비 안전장치와 물리 비상정지를 마련하고 정지 확인 및 통신 장애 처리를 검증한다.

상세 인터페이스와 예제는 docs/API_SPEC.md 참고.

## 최종 배포용 소스 설정

ENABLE_MOCK_FAULTS 기본값 false. 정상 실행에서는 /api/dev/mock/fault 및 /api/admin/robots/:robot/mock-fault가 차단됩니다. 단위 테스트 및 브라우저 통합 테스트만 명시적으로 켭니다. ROBOT_MODE=REAL에서는 해당 설정을 true로 하더라도 가상 장애 주입이 허용되지 않습니다. MOCK 가상 공정 자체는 하드웨어 없이 개발할 수 있도록 유지합니다.
