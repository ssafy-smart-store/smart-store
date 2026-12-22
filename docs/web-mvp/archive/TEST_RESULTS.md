# 1~8단계 MVP 검증 결과

실행 환경: Node.js 24.24.0, npm, 로컬 인메모리 SQLite, Chromium headless.
실제 로봇 미연결, MOCK 기반 검증이며 REAL Gateway 인터페이스는 가상 HTTP Gateway를 사용.

## 개발 단계

| 단계 | 작업 | 결과 |
|---|---|---|
| 1 | Node.js/Express 초기화 | 완료 |
| 2 | SQLite DB 구성 및 임시 상품 | 완료 |
| 3 | REST API | 완료 |
| 4 | FSM 및 Mock 로봇 작업 | 완료 |
| 5 | Back API 테스트 | 7/7 통과 |
| 6 | 고객 Vue Front | 완료 |
| 7 | 관리자 Vue Front | 완료 |
| 8 | Front-Back 브라우저 통합 테스트 | 4/4 통과 |

## Backend

`npm test`: 7 passed (0 failed)

- 상품/주문/수량별 공정/재고 정상 처리
- 유효성 검사, 재고 부족, 주문 원자성
- ArUco 불일치 오류 바구니 분류, 대기열 정지, 재처리
- 작업 중 정지 후 재처리
- WebSocket 관리자 주문 상태 및 고객 주문별 이벤트
- 장비 결과 API는 MOCK에서 차단
- REAL Gateway HTTP 명령 및 인증된 비동기/중복 결과 처리 (가상 Gateway)

## Frontend

`npm run build`: 성공

`npm test`: 4 passed (0 failed)

- 상품 장바구니 수량 조절/새로고침 후 유지, 주문 생성 및 고객/관리자 실시간 진행 표시와 정상 검수
- ArUco 불일치 시 관리자 오류 표시 및 재처리 후 정상 완료
- 관리자 소프트웨어 정지 요청 및 재처리, 모바일 고객/관리자 화면 가로 오버플로 검사
- WebSocket 연결 불가 시 고객 REST polling으로 정상 완료 상태 갱신

[screenshots 폴더](screenshots/)에 브라우저 통합 테스트에서 캡처한 고객/관리자 데스크톱 및 모바일 화면이 포함되어 있다.

## 한계

이 결과는 소프트웨어 통합 검증이다. ROS2 Gateway 실장, 실제 로봇 작업 및 비상정지, 실제 상품 검출 성능, 물리 장치 연동은 검증하지 않았다. 인증, 실제 결제 및 서비스 배포 보안은 MVP 범위 밖이다.
