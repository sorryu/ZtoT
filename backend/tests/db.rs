use ztot_backend::db;

/// `DATABASE_URL`이 설정돼 있으면 로컬 Postgres에 연결해 마이그레이션을 적용한다.
/// 없으면 건너뛴다(비밀키·DB 없이도 `cargo test`가 통과해야 한다).
#[actix_web::test]
async fn migrations_apply_to_local_postgres() {
    let Some(url) = std::env::var("DATABASE_URL").ok().filter(|v| !v.is_empty()) else {
        eprintln!("DATABASE_URL이 없어 DB 테스트를 건너뜀");
        return;
    };

    let pool = db::connect(&url).await.expect("DB 연결 실패");
    db::migrate(&pool).await.expect("마이그레이션 적용 실패");
    // 이미 적용된 마이그레이션은 건너뛰므로 두 번 실행해도 성공해야 한다.
    db::migrate(&pool).await.expect("마이그레이션 재적용 실패");
}
