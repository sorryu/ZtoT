use actix_web::{App, HttpServer};

/// 바인딩 주소를 환경 변수 `BACKEND_ADDR`에서 읽고, 없거나 비어 있으면 로컬 기본값을 쓴다.
const DEFAULT_ADDR: &str = "127.0.0.1:8000";

#[actix_web::main]
async fn main() -> std::io::Result<()> {
    let addr = std::env::var("BACKEND_ADDR")
        .ok()
        .filter(|v| !v.is_empty())
        .unwrap_or_else(|| DEFAULT_ADDR.to_string());

    println!("listening on http://{addr}");

    HttpServer::new(|| App::new().configure(ztot_backend::configure))
        .bind(&addr)?
        .run()
        .await
}
