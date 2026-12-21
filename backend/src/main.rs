use actix_web::{App, HttpServer, web};

/// 바인딩 주소를 환경 변수 `BACKEND_ADDR`에서 읽고, 없거나 비어 있으면 로컬 기본값을 쓴다.
const DEFAULT_ADDR: &str = "127.0.0.1:8000";

#[actix_web::main]
async fn main() -> std::io::Result<()> {
    // 현재 디렉터리와 그 상위 폴더에서 `.env`를 찾아 환경 변수로 읽는다(레포 루트의 `.env`).
    // 이미 설정된 환경 변수는 덮어쓰지 않고, `.env`가 없어도 괜찮다.
    dotenvy::dotenv().ok();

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

    // 로그인 우회는 개발 환경에서만 켜진다. 값이 켜져 있어도 개발 환경이 아니면 무시한다.
    let auth = ztot_backend::auth::AuthConfig::from_env();
    let requested = std::env::var("AUTH_DEV_BYPASS").is_ok_and(|v| !v.is_empty());
    if auth.bypass_enabled() {
        println!("AUTH_DEV_BYPASS: 켜짐(고정 dev 사용자)");
    } else if requested {
        println!("AUTH_DEV_BYPASS: 무시됨(개발 환경이 아니거나 값이 true/1이 아님)");
    }

    let compute = ztot_backend::api::Compute::from_env();
    if compute.numeric_rust() {
        println!("NUMERIC_ENGINE=rust: 곡선·값을 Rust 수치 평가로 계산");
    }
    // 자연어 입력(Gemini)은 선택이다. 키가 없으면 그 기능만 꺼진다.
    let llm = ztot_backend::llm::Llm::from_env();
    if !llm.enabled() {
        println!("GEMINI_API_KEY 없음: 자연어 입력 꺼짐");
    }

    println!("listening on http://{addr}");

    HttpServer::new(move || {
        let app = App::new()
            .app_data(web::Data::new(auth))
            .app_data(web::Data::new(compute.clone()))
            .app_data(web::Data::new(llm.clone()))
            .configure(ztot_backend::configure);
        match &pool {
            Some(pool) => app.app_data(web::Data::new(pool.clone())),
            None => app,
        }
    })
    .bind(&addr)?
    .run()
    .await
}
