# 분배함수로부터 열역학변수까지: ZtoT

분배함수로부터 열역학량을 유도하고 그 일관성을 자동 검증하는 서비스.

🔗 **배포**: https://ztot.fly.dev

> [!Note] 
> 이 프로젝트는 열및통계물리 과목의 과제로 시작되었으며, 과제 기간(~2026.12.15)에는 PR과 이슈 제안은 받지 않습니다.

다룰 수 있는 계(물리 모델)가 많아질수록 좋습니다.
추가하고 싶은 계나 고치고 싶은 부분이 있다면 이슈를 열거나 직접 코드를 고쳐 PR을 올려 주세요.
`이슈 → 브랜치 → PR → 자동 검증 통과 → 리뷰 → 머지`

개발 방식: MVP 골격을 먼저 구축한 뒤 브랜치 → PR로 기능을 채운다.
협업 규칙은 [CONTRIBUTING.md](./CONTRIBUTING.md), 기술·운영 결정의 근거와 대안은 [docs/DECISIONS.md](./docs/DECISIONS.md) 참고.

## 기술 스택

| 분류                | 기술                                   | 비고 (역할 및 상세)                                 |
| ----------------- | ------------------------------------ | -------------------------------------------- |
| **Core Engine**   | **Rust**                             | 고성능 수치 계산 엔진 (`PyO3`·`maturin`으로 Python 바인딩) |
| **Backend**       | **Python, FastAPI**                  | REST API 서버, 수식·과학 연산 (`SymPy`, `SciPy`)     |
| **Frontend**      | **TypeScript, React, Vite**          | 웹 UI 및 데이터 시각화 (`ECharts`)                   |
| **Database**      | **PostgreSQL**                       | 메인 RDBMS (`SQLAlchemy` ORM)                  |
| **Auth**          | **Authlib**                          | OIDC, Google 소셜 로그인                          |
| **Infra & CI/CD** | **Docker, Fly.io, GitHub Actions**   | 컨테이너 배포 및 테스트·배포 자동화                         |
| **Test**          | **proptest, Hypothesis, Playwright** | 속성 기반 단위 테스트(Rust/Python) 및 E2E 테스트          |

특정 클라우드에 종속되지 않게 짠다.
(순수 Postgres · 설정은 전부 `.env`, **비밀키 커밋 금지**).
이렇게 한 이유와 대안 비교는 [docs/DECISIONS.md](./docs/DECISIONS.md) 참고.

## 프로젝트 구조

```
ZtoT/
├── engine/           # Core Engine — Rust 수치 계산 (PyO3·maturin으로 Python 모듈 빌드)
│   ├── src/          #   계(모델)별 분배함수 → 열역학량 유도 · 미시 상태 시뮬레이션
│   └── tests/        #   proptest 속성 기반 테스트
├── backend/          # FastAPI REST API
│   ├── app/          #   라우터 · 시뮬레이션 실행·결과 · 자동 일관성 검증(여러 분배함수의 유도값·시뮬레이션 값 등 구한 값 전부를 서로 비교, SymPy·SciPy) · DB 모델(시뮬레이션 기록, SQLAlchemy) · 인증(Authlib)
│   ├── migrations/   # DB 스키마·마이그레이션
│   └── tests/        #   Hypothesis 속성 기반 테스트
├── frontend/         # React + TypeScript + Vite
│   ├── src/          #   페이지(랜딩·모델 목록·시뮬레이션·검증) · 미시 움직임 애니메이션 · ECharts 시각화
│   └── e2e/          #   Playwright E2E 테스트
├── docs/             # 프로젝트 문서 (DECISIONS 등)
├── .github/          # CI/CD 워크플로 (GitHub Actions) · PR / 이슈 템플릿
├── Dockerfile        # 컨테이너 이미지
└── fly.toml          # Fly.io 배포 설정
```

## 배포 & 도메인

지금 사이트는 **임시 도메인 `ztot.fly.dev`** 이다.

구조: **GitHub → GitHub Actions → Fly.io** (등록처·DNS 없이 Fly.io 기본 도메인 사용).
`main` 브랜치에 push되면 GitHub Actions가 CI를 돌리고, 통과하면 Docker 이미지를 빌드해 Fly.io에 배포한다.
추후 커스텀 도메인으로 연결한다.

## 주요 페이지

**Public (누구나)**
- 홈 / 랜딩 (스크롤형, 설명에 따른 애니메이션)
- 모델 목록 (카드형, 필터)

**Private (로그인 — Google 소셜 로그인)**
- 모델 시뮬레이션 (분배함수에 따른 미시 상태의 움직임 + 열역학량 표시)
- 시뮬레이션 검증 (여러 분배함수의 유도값·시뮬레이션 값 등 구한 값과 그래프를 전부 서로 비교)
- 시뮬레이션 기록

## 로컬 실행

사전 준비: Rust, Python, Node, PostgreSQL

```bash
git clone https://github.com/sorryu/ZtoT
```
###### 1. Engine (Rust → Python 모듈)
```bash
cd engine
maturin develop
```
###### 2. Backend  → http://localhost:8000
```bash
cd backend
AUTH_DEV_BYPASS=true uvicorn app.main:app --reload
```
###### 3. Frontend → http://localhost:5173
```bash
cd frontend
npm install
npm run dev
```

로그인은 **개발용 우회**로 건너뜁니다. 백엔드를 `AUTH_DEV_BYPASS=true`로 띄우면 Google OAuth 없이 로그인된 상태로 시작합니다.
이 옵션은 개발 환경에서만 동작하며, Fly.io 배포에서는 켜지지 않습니다.

## 작업 관리

세부 작업과 제안은 **GitHub Issues**로 관리합니다.
진행 상황은 **Notion**으로 관리합니다.
기술·운영 결정은 [docs/DECISIONS.md](./docs/DECISIONS.md) 단일 문서로 관리합니다.

## 기여하기

PR과 이슈 제안을 통해 협업합니다. **처음이라면 [CONTRIBUTING.md](./CONTRIBUTING.md)를 반드시 확인하세요.**

기여는 거창할 필요 없습니다 — 새로운 계(물리 모델) 추가, 시뮬레이션·검증 오류 수정, 문구 다듬기 모두 환영합니다.
[Issues](https://github.com/sorryu/ZtoT/issues)에서 할 일을 고르거나, 직접 이슈를 열어 제안하세요.
개발용 로그인 우회로 비밀키 없이 시작할 수 있습니다(위 "로컬 실행" 참고).
