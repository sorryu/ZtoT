use actix_web::{App, http::StatusCode, test};

#[actix_web::test]
async fn health_returns_ok() {
    let app = test::init_service(App::new().configure(ztot_backend::configure)).await;
    let req = test::TestRequest::get().uri("/health").to_request();
    let resp = test::call_service(&app, req).await;
    assert_eq!(resp.status(), StatusCode::OK);
}
