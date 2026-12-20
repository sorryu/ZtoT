# 기여 가이드 (CONTRIBUTING)

모든 작업은 PR(Pull Request)로 진행하며, `main`에는 직접 push하지 않는다.
모든 참여자는 [행동 강령](./CODE_OF_CONDUCT.md)을 따른다.

> **과제 기간(~2026.12.15)에는 PR과 이슈 제안을 받지 않는다.** 이후부터 아래 절차로 기여를 받는다.

---

## 0. 처음이신가요?

- **첫 기여**라면 [`good first issue`](https://github.com/sorryu/ZtoT/labels/good%20first%20issue) 라벨이 붙은 이슈부터. 비밀키 없이 바로 시작할 수 있는 작은 작업들입니다.
- **막히면** 이슈에 코멘트를 남겨 주세요.
- 로컬 실행은 [README](./README.md) "로컬 실행" 참고 (Compute → Backend → Frontend).

---

## 1. 시작하기

**모두 fork 모델로 작업한다.** 본 레포(`upstream`)에는 누구도 직접 브랜치를 만들지 않는다 — 포크에서만 작업하고 PR로 합친다.

```bash
# 1. GitHub에서 sorryu/ZtoT를 fork
# 2. 내 포크를 클론
git clone https://github.com/<내계정>/ZtoT
cd ZtoT
git remote add upstream https://github.com/sorryu/ZtoT   # 한 번만

# 3. 작업 시작 — 항상 upstream 최신에서 분기 (로컬 main은 stale일 수 있다)
git fetch upstream
git switch -c feat/ising-model upstream/main
```

> `origin` = 내 포크, `upstream` = 본 레포(`sorryu/ZtoT`).
> 로그인을 도입한 뒤에는 Rust 서버를 `AUTH_DEV_BYPASS=true`로 띄우면 Google OAuth 시크릿 없이 로그인된 상태로 시작한다.

---

## 2. 브랜치 전략

GitHub Flow 기준. `main`이 곧 배포본이다.

- **main** — production. 항상 배포 가능 상태. 직접 push 금지, PR로만 머지.
- **feature** — `<type>/<설명>`으로 `upstream/main`에서 분기(포크에서) → PR → main.

| type | 용도 | 예시 |
|------|------|------|
| `feat` | 새 기능·새 계(모델) | `feat/ising-model` |
| `fix` | 버그 수정 | `fix/partition-overflow` |
| `design` | 디자인/스타일 | `design/landing-animation` |
| `refactor` | 리팩터링 | `refactor/api-client` |
| `docs` | 문서 | `docs/readme-update` |
| `chore` | 설정/빌드 | `chore/ci-config` |

### 브랜치 보호 (`main`)
다음을 목표 설정으로 둔다. (GitHub → Settings → Branches → `main` rule 또는 Rulesets)

- PR 필수 (직접 push 금지) · 승인 **≥1**
- 새 커밋 push 시 기존 승인 자동 해제(stale 리뷰 무효화)
- linear history 강제 → 머지는 **Squash**(또는 Rebase)만, merge 커밋 금지
- force-push·브랜치 삭제 금지
- **CI 통과 필수(required status check)** — CI(8번)가 빨가면 머지가 막힌다.

---

## 3. 커밋 메시지

```
<type>: <변경 요약>

(선택) 본문 — 왜 바꿨는지

Co-Authored-By: <에이전트 이름> <이메일>
```

- `<type>`은 2번 브랜치 type 표와 같은 값을 쓴다 (`feat` `fix` `design` `refactor` `docs` `chore`).
- 한 커밋은 하나의 논리적 변경.
- 제목 50자 내외, 명령형.
- 비밀키·`.env`는 커밋하지 않는다(6번).
- **AI 에이전트(Claude·Codex 등)가 만든 커밋에는 마지막 줄에 `Co-Authored-By:`로 그 에이전트를 반드시 적는다.** 누가 한 작업인지는 이 줄로 구분한다. 예: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, `Co-Authored-By: Codex <noreply@openai.com>`.

---

## 4. PR 규칙

1. 포크에 브랜치 push 후 `upstream/main ← 포크 브랜치`로 PR 생성.
2. PR 만들기 전 `git diff upstream/main..HEAD`로 실제 차이 확인. (squash 머지된 옛 브랜치는 로컬에 옛 커밋이 남아도 내용은 이미 `upstream/main`에 있다.)
3. PR 템플릿 작성 (무엇을·왜·어떻게 테스트했는지).
4. 최소 1명 승인 후 머지. 리뷰 코멘트는 반영하거나, 안 하면 이유를 답변.
5. 머지는 Squash and merge 기본.
6. **작은 포커스 단위**로 하나씩 올린다.

### 작업 경계 (충돌 최소화)
- 계(모델) 단위, 층(`backend/` `compute/` `frontend/`) 단위로 브랜치를 나눈다.
- 층 사이 인터페이스(Rust ↔ Python 요청·응답 모델, 공개 API 스키마)를 바꿀 땐 미리 이슈에서 공유.
- 새 계를 추가하는 PR은 해당 계의 속성 기반 테스트(proptest·Hypothesis)를 포함한다.
- 작업 전 항상 `git fetch upstream` 후 `upstream/main`에서 분기.

### 디자인 변경 PR (`design/*`)
화면이 바뀌는 PR은 위 규칙에 더해:
1. **로컬 빌드 후 확인** — `npm run build && npm run preview`로 실제 화면을 띄워보고, 창을 줄여 **반응형까지** 확인한다.
2. **as-is / to-be 스크린샷 2장 첨부** — PR 본문에 변경 전·후 이미지를 나란히 올린다. (텍스트 설명만으론 리뷰가 안 된다)

---

## 5. 이슈 & 작업 관리

- 세부 작업과 제안은 GitHub Issues, 진행 상황은 Notion으로 관리한다.
- 새 작업은 이슈 먼저 생성, 본인 assignee 지정.
- PR 설명에 `Closes #번호` → 머지 시 이슈 자동 종료.

---

## 6. 코드 스타일

| 층 | 포맷 | 린트 | 테스트 |
|----|------|------|--------|
| backend (Rust) | `cargo fmt` | `cargo clippy` | `cargo test` (proptest) |
| compute (Python) | 미설정 | 미설정 | `pytest` (Hypothesis) |
| frontend (TypeScript) | 미설정 | `npm run typecheck`, ESLint는 미설정 | Playwright |

- compute·frontend의 포맷터·린터는 **아직 미설정** — CI를 만들 때 정하고 이 표를 갱신한다.
- 비밀키·토큰 커밋 금지. `.env`에만 두고, 새 키는 `.env.example`에 이름만 추가.

---

## 7. 포터빌리티 규칙

특정 클라우드에 종속되면 이전 시 재작성이 된다. 근거는 [docs/DECISIONS.md](./docs/DECISIONS.md).

| 항목 | 금지 | 사용 |
|------|------|------|
| DB | 벤더 전용 Auth/RLS | 순수 Postgres + sqlx |
| 인증 | 매니지드 인증(Auth0·Firebase 등) | `openidconnect` (Google OIDC) |
| 호스팅 | 특정 호스트 전용 기능(Vercel·Fly.io 전용 API 등)에 의존하는 코드 | Docker 이미지(서버) + 정적 빌드(프론트) |
| 설정 | 하드코딩 | 전부 `.env` |
| 로그인 우회 | 운영에서 `AUTH_DEV_BYPASS` 사용 | 개발 환경 전용 (운영에서는 무시) |

---

## 8. CI / 자동 배포

PR을 열거나 `main`에 push하면 자동으로 돈다.

- **CI** (GitHub Actions, `.github/workflows/`): `cargo test` → `pytest` → `npm ci && npm run build` → Playwright. 로컬에서 같은 순서로 미리 재현할 수 있다.
- **CD**: `main` 머지 시 CI 통과 후 서버(Rust + Python 모듈)는 Docker 이미지를 빌드해 Fly.io에 배포하고, 프론트는 Vercel이 빌드·배포한다. 구조는 README "배포 & 도메인" 참고.

> CI가 빨가면 머지 불가(required check) — 로컬에서 미리 재현해 고칠 것.
