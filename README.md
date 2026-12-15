# 분배함수로부터 열역학변수까지: ZtoT

분배함수로부터 열역학량을 유도하고 그 일관성을 자동 검증하는 서비스.

🔗 **배포**: https://ztot.vercel.app (서버: https://ztot.fly.dev)

> [!Note] 
> 이 프로젝트는 열및통계물리 과목의 과제로 시작되었으며, 과제 기간(~2026.12.15)에는 PR과 이슈 제안은 받지 않습니다.

다룰 수 있는 계(물리 모델)가 많아질수록 좋습니다.
추가하고 싶은 계나 고치고 싶은 부분이 있다면 이슈를 열거나 직접 코드를 고쳐 PR을 올려 주세요.
`이슈 → 브랜치 → PR → 자동 검증 통과 → 리뷰 → 머지`

개발 방식: MVP 골격을 먼저 구축한 뒤 브랜치 → PR로 기능을 채운다.
협업 규칙은 [CONTRIBUTING.md](./CONTRIBUTING.md), 기술·운영 결정의 근거와 대안은 [docs/DECISIONS.md](./docs/DECISIONS.md) 참고.

## 기술 스택

| 분류                | 기술                                         | 비고 (역할 및 상세)                                                                                  |
| ----------------- | ------------------------------------------ | --------------------------------------------------------------------------------------------- |
| **Main Server**   | **Rust, Actix-web**                        | 메인 웹 서버이자 핵심 로직. 공개 REST API, 입력 한도·시간 제한(계산 10초), 표본 추출(대표 시스템 샘플러)과 평균 에너지 검증, Python 모듈·Gemini 호출 (`reqwest`, `serde`, `rand`) |
| **Compute**       | **Python, FastAPI**                        | 수학·수치 연산 모듈. LaTeX 파싱, 기호 유도, 유형 인식, Z에서 계(모델) 추론, 수치 곡선 (`SymPy`, `mpmath`, `Pydantic`). 외부에 공개하지 않는 내부 REST 서비스. `SciPy`·`NumPy`·`Pandas`는 의존성에만 있고 아직 쓰지 않는다 |
| **LLM (선택)**    | **Google Gemini API**                      | "말로 설명하기": 자연어 설명에서 Z를 추론해 입력칸을 채운다. `GEMINI_API_KEY`가 없으면 이 기능만 꺼진다 |
| **Frontend**      | **TypeScript, React, Vite**                | 웹 UI 및 데이터 시각화 (`ECharts`, 수식 표시 `KaTeX`, 시뮬레이션 캔버스)                                       |
| **Database**      | **PostgreSQL**                             | 메인 RDBMS. Rust 서버가 `sqlx`로 접근. 시뮬레이션 기록을 도입할 때 쓴다(분석 기능 자체는 DB 없이 동작)                         |
| **Auth**          | **Google OIDC** (`openidconnect` 크레이트)     | Google 소셜 로그인. 아직 도입 전이며, 지금은 개발용 우회(`AUTH_DEV_BYPASS`)와 `/api/me`만 있다              |
| **Infra & CI/CD** | **Vercel, Docker, Fly.io, GitHub Actions** | 프론트는 Vercel, Rust 서버와 Python 모듈은 한 컨테이너로 Fly.io에 배포. 테스트는 GitHub Actions(CI). 배포 현황은 아래 "배포 & 도메인" 참고 |
| **Test**          | **cargo test, pytest, Hypothesis**         | Rust 단위·통합 테스트, Python 속성 기반 테스트. Rust 속성 기반 테스트(`proptest`)와 E2E(Playwright)는 아직 도입 전 |

**서비스 구성**

```
브라우저 ──▶ Vercel (React SPA) ──/api──▶ Rust 서버 (Actix-web, 공개) ──REST(내부)──▶ Python 모듈 (FastAPI)
                                              │                                      SymPy · mpmath
                                              ├──▶ Gemini API (선택, 말로 설명하기)
                                              └──▶ PostgreSQL (기록 도입 시)
```

- Rust 서버와 Python 모듈은 **REST로만** 통신한다. Python을 Rust에 직접 붙이는 방식(PyO3 등)은 쓰지 않는다.
- Python 모듈은 같은 컨테이너 안에서 `127.0.0.1`에만 열고 외부에 노출하지 않는다. 사용자 입력은 Rust 서버가 크기·시간 한도를 걸어 검증한 뒤 넘기고, Python 호출에는 타임아웃을 둔다.
- 요청·응답 형식은 Python 쪽에서 `Pydantic` 모델로 정의해 OpenAPI로 드러내고, Rust 쪽은 `serde` 구조체로 맞춘다. 두 쪽이 어긋나지 않는지는 통합 테스트로 확인한다.
- 프론트는 Vercel의 rewrite로 `/api/*`를 Rust 서버에 전달한다(같은 출처로 보이므로 CORS 설정이 필요 없다). 개발 중에는 Vite 프록시가 같은 일을 한다.
- Vercel은 정적 SPA 호스팅에만 쓴다. Rust 서버는 상주 프로세스라 컨테이너로 배포한다(Vercel Rust 런타임은 베타이고 함수 단위로 동작한다).

특정 클라우드에 종속되지 않게 짠다. 서버는 Docker 이미지 하나이고 프론트는 정적 빌드라 호스트를 바꿔도 코드를 고치지 않는다.
(순수 Postgres · 설정은 전부 `.env`, **비밀키 커밋 금지**).
이렇게 한 이유와 대안 비교는 [docs/DECISIONS.md](./docs/DECISIONS.md) 참고.

## 프로젝트 구조

```
ZtoT/
├── backend/          # Rust 메인 서버 (Actix-web)
│   ├── src/          #   공개 REST API(api) · 입력 한도·시간 제한 · Python 모듈 호출 · 대표 시스템 샘플러(sampler) · 평균 에너지 검증 · Gemini 호출(llm) · DB 접근(db, sqlx) · 개발용 로그인 우회(auth)
│   ├── migrations/   #   DB 스키마·마이그레이션 (기록 도입 시)
│   └── tests/        #   통합 테스트 (health · auth · db)
├── compute/          # Python 모듈 (FastAPI, 내부 전용)
│   ├── app/          #   LaTeX 파싱 · 기호 유도(SymPy) · 유형 인식 · 수치 평가(mpmath)(engine) · 계 추론(models) · 요청·응답 모델(Pydantic)
│   └── tests/        #   pytest · Hypothesis 속성 기반 테스트
├── frontend/         # React + TypeScript + Vite (Vercel 배포)
│   ├── src/          #   말로 설명하기 · 입력·미리보기 · 결과·그래프(ECharts) · 대표 시스템 시뮬레이션(캔버스)
│   └── vercel.json   #   Vercel 설정 (SPA · /api rewrite)
├── docs/             # 프로젝트 문서 (DECISIONS 등)
├── .github/          # CI/CD 워크플로 (GitHub Actions) · PR / 이슈 템플릿
├── Dockerfile        # 서버 컨테이너 이미지 (Rust 서버 + Python 모듈)
├── docker-compose.yml # 로컬 Postgres (선택)
├── deploy/           # 컨테이너 시작 스크립트 (compute를 띄운 뒤 Rust 서버 실행)
└── fly.toml          # Fly.io 배포 설정
```

## 배포 & 도메인

사이트는 **Vercel 기본 도메인(`ztot.vercel.app`)** 을 임시로 쓴다. 서버는 Fly.io 기본 도메인(`ztot.fly.dev`)에 두고, 프론트의 `/api` 요청을 Vercel rewrite(`frontend/vercel.json`)가 서버로 넘긴다. 서버 주소는 사용자가 직접 입력하지 않는다.

구조:
- **프론트**: `frontend/`를 정적으로 빌드해 Vercel에 배포한다. 지금은 Vercel 프로젝트가 GitHub에 연결되어 있지 않아 `frontend/`에서 `vercel deploy --prod`로 직접 배포한다.
- **서버**: Docker 이미지(Rust 서버 + Python 모듈) 하나를 Fly.io(앱 `ztot`, `nrt`)에 배포한다. `main`에 push되면 `deploy.yml`이 배포하도록 되어 있지만, 저장소 secret `FLY_API_TOKEN`이 없으면 배포 단계를 건너뛴다. 지금은 secret이 없어 레포 루트에서 `fly deploy --remote-only`로 직접 배포한다.
- **CI**: `main`으로 향하는 PR마다 GitHub Actions가 backend · compute · frontend · pre-commit 검사를 돌린다.
- **비밀값**: `GEMINI_API_KEY`는 Fly secret으로 넣어 두었다(`fly secrets set`). 없으면 "말로 설명하기"만 꺼진다.

추후 커스텀 도메인으로 연결한다.

## 주요 페이지

**지금 (프로토타입, 로그인 없이 한 화면)**
- 말로 설명하기: 계를 글로 설명하면 Gemini가 Z를 추론해 입력칸을 채운다(선택 기능)
- Z 입력·미리보기: 예제 선택, LaTeX 입력, 온도 변수(β 또는 T)·파라미터 값, 입력한 식의 미리보기
- 열역학량: F·U·S·Cv의 식과 값, 온도에 따른 곡선
- 대표 시스템 시뮬레이션: Z에 맞는 계(준위계·이상기체·진동자·스핀·이징 고리 등, 없으면 에너지 요동 근사)를 추론해 캔버스로 움직임을 보여 주고, 표본 평균 에너지를 U와 비교해 검증한다

**계획 — Public (누구나)**
- 홈 / 랜딩 (스크롤형, 설명에 따른 애니메이션)
- 모델 목록 (카드형, 필터)

**계획 — Private (로그인 — Google 소셜 로그인)**
- 모델 시뮬레이션 (분배함수에 따른 미시 상태의 움직임 + 열역학량 표시)
- 시뮬레이션 검증 (여러 분배함수의 유도값·시뮬레이션 값 등 구한 값과 그래프를 전부 서로 비교)
- 시뮬레이션 기록

## 로컬 실행

**사전 준비** (시뮬레이션 기록을 도입한 뒤에는 PostgreSQL도 필요. 아래 Docker로 띄울 수 있다)

| 도구 | 확인한 버전 | 설치 | 확인 |
|------|-------------|------|------|
| Git | 2.50 | macOS는 Xcode Command Line Tools에 들어 있다 | `git --version` |
| Rust (rustup, stable) | 1.88 | [rustup.rs](https://rustup.rs). `actix-web` `reqwest` `serde` `rand` `proptest`가 이 버전에서 컴파일되는 것을 확인했다 | `rustc --version` |
| Python | 3.15 | [python.org](https://www.python.org/downloads/) 또는 `uv python install`. `SymPy` `SciPy` `NumPy` `Pandas` `FastAPI` `Pydantic` `Hypothesis`가 이 버전에서 설치되는 것을 확인했다 | `python3 --version` |
| Node.js | 22.23 | [nodejs.org](https://nodejs.org/). Vite 8이 `^20.19.0 \|\| >=22.12.0`을 요구한다 | `node --version` |

- `SymPy`의 LaTeX 파서(`parse_latex`, antlr 백엔드)는 `antlr4-python3-runtime` **4.11.x**가 있어야 동작한다. 최신 4.13을 설치하면 `ImportError`가 나므로 `antlr4-python3-runtime==4.11.1`로 고정한다(SymPy 1.14, Python 3.15에서 확인).
- Docker는 서버 이미지를 빌드·배포할 때와 **로컬 Postgres를 띄울 때만** 쓴다. DB 없이도 아래 로컬 실행이 된다(`DATABASE_URL`을 비워 두면 Rust 서버가 DB 없이 기동한다).
- **로컬 Postgres (선택)**: 레포 루트에서 `docker compose up -d --wait`로 띄우고, 서버를 띄우는 셸에서 `export DATABASE_URL=postgres://ztot:ztot@localhost:5432/ztot`를 준다(`.env.example`에도 같은 값이 주석으로 있다). 기동 때 마이그레이션이 적용된다. 종료는 `docker compose down`이다.

```bash
git clone https://github.com/sorryu/ZtoT
cd ZtoT
```
아래 1~3단계의 서버는 모두 계속 떠 있어야 하므로 **단계마다 새 터미널**에서 레포 루트(`ZtoT/`)부터 실행합니다.
###### 1. Compute (Python 모듈) → http://127.0.0.1:8001
Rust 서버보다 먼저 띄웁니다. 내부 전용이라 `127.0.0.1`에만 엽니다.
```bash
cd compute
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```
가상환경(`.venv`)이 필요합니다. macOS(Homebrew) Python은 시스템에 직접 설치하는 것을 막고(PEP 668 `externally-managed-environment`), `pip` 명령 없이 `pip3`만 있을 수 있습니다. 가상환경을 활성화하면 `pip`를 그대로 쓸 수 있습니다. 새 터미널에서는 `source .venv/bin/activate`를 다시 합니다. 확인: `curl http://127.0.0.1:8001/health` → `{"status":"ok"}`
###### 2. Backend (Rust 서버) → http://localhost:8000
```bash
cd backend
AUTH_DEV_BYPASS=true cargo run
```
자연어 입력("말로 설명하기")은 선택입니다. 쓰려면 [Google AI Studio](https://aistudio.google.com/apikey)에서 무료 키를 받아 레포 루트 `.env`에 `GEMINI_API_KEY=`로 넣습니다. 키가 없어도 서버는 뜨고 이 기능만 꺼집니다.
###### 3. Frontend → http://localhost:5173
`/api` 요청은 Vite 프록시가 Rust 서버(8000)로 넘깁니다.
```bash
cd frontend
npm install
npm run dev
```

로그인을 도입한 뒤의 로컬 개발은 **개발용 우회**로 로그인을 건너뜁니다. Rust 서버를 `AUTH_DEV_BYPASS=true`로 띄우면 Google OAuth 없이 로그인된 상태로 시작합니다.
확인: `curl http://localhost:5173/api/me`(Vite 프록시 경유) 또는 `curl http://localhost:8000/api/me` → `{"id":"dev","email":"dev@localhost","name":"Dev User"}`. 우회를 켜지 않으면 `401`입니다. 첫 `cargo run`은 빌드 때문에 몇 분 걸릴 수 있습니다.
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
