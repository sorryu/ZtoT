use actix_web::{HttpResponse, Responder, get, web};

pub mod db;

#[get("/health")]
async fn health() -> impl Responder {
    HttpResponse::Ok().body("ok")
}

/// 라우트를 앱에 등록한다. main과 통합 테스트가 같은 설정을 쓴다.
pub fn configure(cfg: &mut web::ServiceConfig) {
    cfg.service(health);
}
