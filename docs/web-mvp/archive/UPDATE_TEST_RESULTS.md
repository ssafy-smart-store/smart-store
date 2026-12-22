# 웹·Back 통합 업데이트 검증 (2026-12-20)

## 반영 구조

- `customer-frontend` → `web/` 고객 화면(`/`).
- `admin-frontend` → `web/` 관리자 화면(`/admin`).
- `smart-store-backend` → `backend/`.
- 단일 Vite 서버(5173)와 기존 프론트엔드 패키지 이름 유지.
- 공통 API·포맷 함수는 관리자 최신 버전을 사용하고 고객 전용 도착 상태 로직과 CSS를 추가.
- 관리자 로고 링크는 `/admin`으로 조정.
- Playwright는 `../backend`와 단일 `web` 서버를 사용하도록 경로 수정.
- `.env`, SQLite DB, 의존성 및 기존 ROS2·ACT·RoboDK 소스는 복사 대상에서 제외.
- API 계약의 추가 내용은 `backend/docs/API_SPEC.md`에서 확인.

## 이번 검증

Node.js v24.24.0에서 임시 통합 작업본을 검증했다.

| 검증 | 결과 |
|---|---|
| `cd web && npm run build` | 통과 |
| `cd web && npm run test:unit` | 3개 통과 |
| `cd web && npm test -- --list` | 통합 테스트 8개 인식 |
| Backend·Web JavaScript 구문 검사 | 통과 |
| `cd backend && npm test` | 21개 모두 서버 시작 시 `listen EPERM: operation not permitted 127.0.0.1` 발생; 기능 검증 불가 |
| 브라우저 통합 테스트 | 서버 포트 제한으로 실행하지 못함 |

포트 사용이 가능한 로컬 터미널에서 적용 후 다음 검증을 완료해야 한다.

```bash
cd backend && npm ci && npm test
cd ../web && npm ci
npm run test:unit
npm run build
npx playwright install chromium
npm test
```

[초기 검증 결과](TEST_RESULTS.md)와 [화면 캡처](screenshots/)는 이전 버전의 기록이다.
실제 로봇 연동 검증은 이번 업데이트 범위에 포함되지 않는다.
