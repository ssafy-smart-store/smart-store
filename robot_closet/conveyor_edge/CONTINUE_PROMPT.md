# 다음 컨텍스트에 복사할 프롬프트

~~~
SSAFY 스마트스토어 컨베이어 프로젝트를 이어서 작업해줘.
저장소 https://github.com/ssafy-smart-store/smart-store
제출용은 feat/conveyor-edge-submission, 기준은 feat/ondo-personal-closet의 e38b8fd야.
제출용 설치는 robot_closet/conveyor_edge/README.md부터 읽어줘.

현장 시험은 따로 백업한 conveyor-field-tests.bundle에서 복원해.
저장소에서 git fetch <번들 경로> refs/heads/work/conveyor-field-tests:refs/heads/work/conveyor-field-tests 를 실행하고 해당 브랜치로 전환해.
robot_closet/conveyor_edge/HANDOFF.md에서 Pi 연결, CCTV 녹화와 현장 시험 절차를 확인해.
새 환경에서는 프로젝트 Python/Node 의존성과 모델, 현장 설정을 복원하고 Pi SSH 공개키 지문을 확인해.

목표 800Hz에서 ID 2 왼쪽 낙하와 자동 정지를 확인했어.
빈 벨트 4,000펄스와 서보 좌우 이동 후 중앙 복귀도 현장에서 확인했어.
서보 보정값은 왼쪽 1300µs, 중앙 1500µs, 오른쪽 1700µs야.
카메라 없이 빈 벨트와 서보를 점검할 때는 combined-check.cmd를 사용해.

남은 시험은 ID 2 왼쪽 낙하 → 벨트 정지 → 날개 전환 → ID 3 오른쪽 낙하 → 최종 자동 정지야.
Pi SSH와 CCTV, 현장 방호 및 독립 차단 장치를 먼저 확인해.
ID 2를 앞에, ID 3을 뒤에 배치하고, 프로젝트 Python으로 field/record_cctv.py pair를 실행해 녹화를 시작해.
별도 창에서 auto-exit.cmd pair를 실행하고 현장 담당자가 arm을 한 번 입력해.
실제 낙하 방향과 정지 원인을 확인하고 시간, 펄스 수, MP4 경로를 남겨줘.

main 직접 수정과 Codex 공동 작성자 표기는 피해줘.
현장 시험 코드, 영상과 인증 정보는 로컬에 보관하고 제출용 브랜치를 별도로 유지해.
~~~
