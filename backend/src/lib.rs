use actix_web::{HttpResponse, Responder, get, web};

pub mod api;
pub mod auth;
pub mod db;
pub mod llm;
pub mod numeric;
pub mod sampler;

#[get("/health")]
async fn health() -> impl Responder {
    HttpResponse::Ok().body("ok")
}

/// 라우트를 앱에 등록한다. main과 통합 테스트가 같은 설정을 쓴다.
/// 인증 설정(`auth::AuthConfig`)은 앱에 `web::Data`로 따로 등록한다. 없으면 우회는 꺼진 것으로 본다.
pub fn configure(cfg: &mut web::ServiceConfig) {
    cfg.service(health)
        .service(auth::me)
        .configure(api::configure)
        .configure(llm::configure);
}
