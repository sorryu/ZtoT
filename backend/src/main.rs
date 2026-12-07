use actix_web::{App, HttpServer, web};

/// 바인딩 주소를 환경 변수 `BACKEND_ADDR`에서 읽고, 없거나 비어 있으면 로컬 기본값을 쓴다.
const DEFAULT_ADDR: &str = "127.0.0.1:8000";

#[actix_web::main]
async fn main() -> std::io::Result<()> {
    let addr = std::env::var("BACKEND_ADDR")
        .ok()
        .filter(|v| !v.is_empty())
        .unwrap_or_else(|| DEFAULT_ADDR.to_string());

    // DB는 선택이다. `DATABASE_URL`이 없거나 비어 있으면 DB 없이 기동한다.
    let pool = match std::env::var("DATABASE_URL").ok().filter(|v| !v.is_empty()) {
        Some(url) => {
            let pool = ztot_backend::db::connect(&url)
                .await
                .map_err(std::io::Error::other)?;
            ztot_backend::db::migrate(&pool)
                .await
                .map_err(std::io::Error::other)?;
            println!("database connected, migrations applied");
            Some(pool)
        }
        None => None,
    };

    println!("listening on http://{addr}");

    HttpServer::new(move || {
        let app = App::new().configure(ztot_backend::configure);
        match &pool {
            Some(pool) => app.app_data(web::Data::new(pool.clone())),
            None => app,
        }
    })
    .bind(&addr)?
    .run()
    .await
}
