use sqlx::PgPool;
use sqlx::postgres::PgPoolOptions;

/// `DATABASE_URL`로 Postgres 연결 풀을 만든다. 순수 Postgres만 쓰고 벤더 전용 기능은 쓰지 않는다.
pub async fn connect(database_url: &str) -> Result<PgPool, sqlx::Error> {
    PgPoolOptions::new()
        .max_connections(5)
        .connect(database_url)
        .await
}

/// `backend/migrations/`의 마이그레이션을 적용한다. 이미 적용된 것은 건너뛴다.
pub async fn migrate(pool: &PgPool) -> Result<(), sqlx::migrate::MigrateError> {
    sqlx::migrate!("./migrations").run(pool).await
}
