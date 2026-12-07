use actix_web::{App, dev::ServiceResponse, http::StatusCode, test, web};
use serde::Deserialize;
use ztot_backend::auth::{AuthConfig, CurrentUser};

#[derive(Deserialize)]
struct ErrorBody {
    error: ErrorDetail,
}

#[derive(Deserialize)]
struct ErrorDetail {
    code: String,
}

/// 주어진 환경 변수 값으로 앱을 만들고 `GET /api/me`의 응답을 돌려준다.
async fn get_me(app_env: Option<&str>, bypass: Option<&str>) -> ServiceResponse {
    let app = test::init_service(
        App::new()
            .app_data(web::Data::new(AuthConfig::new(app_env, bypass)))
            .configure(ztot_backend::configure),
    )
    .await;
    let req = test::TestRequest::get().uri("/api/me").to_request();
    test::call_service(&app, req).await
}

#[actix_web::test]
async fn me_returns_dev_user_when_bypass_is_on_in_dev() {
    let resp = get_me(Some("development"), Some("true")).await;
    assert_eq!(resp.status(), StatusCode::OK);
    let user: CurrentUser = test::read_body_json(resp).await;
    assert_eq!(user.id, "dev");
}

#[actix_web::test]
async fn me_returns_dev_user_when_app_env_is_unset() {
    let resp = get_me(None, Some("true")).await;
    assert_eq!(resp.status(), StatusCode::OK);
}

#[actix_web::test]
async fn production_ignores_bypass_and_returns_401() {
    let resp = get_me(Some("production"), Some("true")).await;
    assert_eq!(resp.status(), StatusCode::UNAUTHORIZED);
    let err: ErrorBody = test::read_body_json(resp).await;
    assert_eq!(err.error.code, "unauthenticated");
}

#[actix_web::test]
async fn me_returns_401_without_bypass() {
    let resp = get_me(None, None).await;
    assert_eq!(resp.status(), StatusCode::UNAUTHORIZED);
}

#[actix_web::test]
async fn me_returns_401_when_auth_config_is_not_registered() {
    let app = test::init_service(App::new().configure(ztot_backend::configure)).await;
    let req = test::TestRequest::get().uri("/api/me").to_request();
    let resp = test::call_service(&app, req).await;
    assert_eq!(resp.status(), StatusCode::UNAUTHORIZED);
}
