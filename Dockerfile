# 서버 이미지: Rust 서버(공개, :8080) + Python compute 모듈(내부, 127.0.0.1:8001)을 한 컨테이너로 띄운다.
# 빌드: 레포 루트에서 `docker build -t ztot .`

FROM rust:1-slim-bookworm AS backend
WORKDIR /src/backend
COPY backend/ .
RUN cargo build --release --locked

FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/compute
COPY compute/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY compute/app ./app
COPY --from=backend /src/backend/target/release/ztot-backend /usr/local/bin/ztot-backend
COPY deploy/start.sh /usr/local/bin/start.sh
# 운영 환경: AUTH_DEV_BYPASS는 무시된다. DATABASE_URL을 주지 않으면 DB 없이 뜬다.
ENV APP_ENV=production \
    BACKEND_ADDR=0.0.0.0:8080 \
    COMPUTE_URL=http://127.0.0.1:8001
EXPOSE 8080
CMD ["sh", "/usr/local/bin/start.sh"]
