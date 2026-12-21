# 서버 이미지: Rust 서버(공개, :8080) + Python compute 모듈(내부, 127.0.0.1:8001)
# + Haskell symbolic 모듈(내부, 127.0.0.1:8002)을 한 컨테이너로 띄운다.
# 빌드: 레포 루트에서 `docker build -t ztot .`

FROM rust:1-slim-bookworm AS backend
WORKDIR /src/backend
COPY backend/ .
RUN cargo build --release --locked

FROM haskell:9.10.3-slim-bookworm AS symbolic
WORKDIR /src/symbolic
# 의존성만 먼저 빌드해 소스 변경 시 캐시를 재사용한다.
COPY symbolic/ztot-symbolic.cabal symbolic/cabal.project symbolic/cabal.project.freeze ./
RUN cabal update && cabal build --only-dependencies --disable-tests all
COPY symbolic/ .
RUN cabal install --disable-tests --installdir=/out --install-method=copy exe:ztot-symbolic \
    && strip /out/ztot-symbolic

FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# Haskell 바이너리가 쓰는 GMP 런타임
RUN apt-get update && apt-get install -y --no-install-recommends libgmp10 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app/compute
COPY compute/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY compute/app ./app
COPY --from=backend /src/backend/target/release/ztot-backend /usr/local/bin/ztot-backend
COPY --from=symbolic /out/ztot-symbolic /usr/local/bin/ztot-symbolic
COPY deploy/start.sh /usr/local/bin/start.sh
# 운영 환경: AUTH_DEV_BYPASS는 무시된다. DATABASE_URL을 주지 않으면 DB 없이 뜬다.
ENV APP_ENV=production \
    BACKEND_ADDR=0.0.0.0:8080 \
    COMPUTE_URL=http://127.0.0.1:8001 \
    SYMBOLIC_URL=http://127.0.0.1:8002 \
    NUMERIC_ENGINE=rust
# SYMBOLIC_URL: 미분·표시용 식을 Haskell symbolic이 맡는다(실패하면 compute의 SymPy 경로).
# NUMERIC_ENGINE=rust: 곡선·값을 backend의 Rust 수치 평가로 바꾼다(실패하면 compute 값).
EXPOSE 8080
CMD ["sh", "/usr/local/bin/start.sh"]
