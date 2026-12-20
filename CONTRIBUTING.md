# 협업 가이드 (처음 한 번 읽기)

저장소: https://github.com/ssafy-smart-store/smart-store

`main`에는 직접 push할 수 없다. **브랜치에서 작업 → PR → 리뷰 1명 승인 → Merge** 순서로만 합친다.

---

## 1. 처음 한 번만

### 1-1. 초대 수락
GitHub 가입 이메일로 온 초대 메일의 **Join** 클릭
(또는 https://github.com/ssafy-smart-store 접속 → 위쪽 초대 배너에서 수락)

### 1-2. git 사용자 설정
```bash
git config --global user.name "GitHub아이디"
git config --global user.email "GitHub에 등록한 이메일"
```

### 1-3. 토큰 만들기 (push할 때 비밀번호 대신 사용)
1. https://github.com/settings/tokens/new
2. Note: `smart-store`, Expiration: 프로젝트 끝날 때까지
3. Scope에서 **`repo`** 체크 → **Generate token**
4. `ghp_...` 값을 복사해서 따로 보관 (창을 닫으면 다시 볼 수 없음)

push할 때 Username에는 GitHub 아이디를, Password에는 이 토큰을 넣는다.

### 1-4. 내 PC로 받기
```bash
cd ~
git clone https://github.com/ssafy-smart-store/smart-store.git
cd smart-store
```

### 1-5. 내 파트 실행 환경
루트 [README.md](README.md)의 "실행" 절을 따라 한다. 요약:
- web / backend: `npm ci` 후 `.env.example`을 `.env`로 복사
- ROS2: `cd ros2_ws && colcon build && source install/setup.bash` (conda는 끄고)

---

## 2. 매번 작업할 때

```bash
# ① 최신 main 받기
git switch main
git pull

# ② 내 브랜치 만들기 (이미 있으면 -c 없이 git switch feat/이름)
git switch -c feat/turtlebot-nav

# ③ 작업하고 커밋 (작게, 자주)
git status                 # 뭐가 바뀌었는지 확인
git add .
git commit -m "TurtleBot3 진열대 이동 구현"

# ④ GitHub에 올리기
git push -u origin feat/turtlebot-nav     # 처음 한 번
git push                                  # 그다음부터
```

### PR 만들기
1. push하면 터미널에 링크가 나오거나, 저장소 페이지에 **Compare & pull request** 버튼이 뜬다 → 클릭
2. base: `main` ← compare: `feat/내브랜치` 인지 확인
3. 제목과 "무엇을, 왜 바꿨는지, 어떻게 확인했는지"를 적고 **Create pull request**
4. 오른쪽 **Reviewers**에서 팀원 지정 (공통 파일을 건드리면 담당자가 자동 지정됨)

### 리뷰 받은 뒤
- 수정 요청 → 같은 브랜치에서 고치고 commit, push 하면 PR에 자동 반영
- 승인되면 **Merge pull request** → **Delete branch**
- 내 PC 정리:
  ```bash
  git switch main && git pull
  git branch -d feat/turtlebot-nav
  ```

### 브랜치 이름
| 접두어 | 용도 | 예 |
|---|---|---|
| `feat/` | 기능 추가 | `feat/conveyor-aruco` |
| `fix/` | 버그 수정 | `fix/gateway-timeout` |
| `docs/` | 문서 | `docs/api-spec-sort` |

---

## 3. 막혔을 때

**push가 `rejected`로 거절됨**
→ GitHub에 내 PC에 없는 커밋이 있다는 뜻.
```bash
git pull
git push
```
`main`에 push하다가 거절됐다면 정상이다(보호 규칙). 브랜치를 만들어 다시 올린다:
```bash
git switch -c feat/이름   # 커밋이 새 브랜치로 따라온다
git push -u origin feat/이름
```

**작업 중에 다른 사람 PR이 main에 합쳐짐 → 최신 내용 반영**
```bash
git switch main && git pull
git switch feat/내브랜치
git merge main
```

**충돌(conflict)**
VSCode에서 충돌 파일을 열면 `Accept Current / Incoming / Both` 버튼이 보인다. 골라서 정리한 뒤:
```bash
git add .
git commit
```
어느 쪽이 맞는지 모르겠으면 그 코드 담당자에게 물어본다.

**커밋 안 한 변경이 있어서 브랜치를 못 옮김**
```bash
git stash              # 잠깐 치워두기
git switch 다른브랜치
git stash pop          # 다시 꺼내기
```

**main에서 실수로 작업함 (아직 커밋 전)**
```bash
git switch -c feat/이름   # 변경 사항을 그대로 들고 새 브랜치로 이동
```

**Password를 넣었는데 인증 실패**
→ 비밀번호가 아니라 **토큰**(1-3)을 넣어야 한다.
