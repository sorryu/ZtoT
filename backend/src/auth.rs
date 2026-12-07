//! 로그인 우회(`AUTH_DEV_BYPASS`)와 현재 사용자 확인.
//!
//! 우회는 **개발 환경에서만** 켜진다. `APP_ENV`가 없거나 개발용 값(`development` `dev` `local` `test`)일 때만
//! `AUTH_DEV_BYPASS`가 효력을 갖는다. `production`을 포함한 다른 모든 값에서는 `AUTH_DEV_BYPASS` 값과
//! 무관하게 무시한다. 판별에 실패해도 우회가 켜지지 않는 쪽(fail-closed)으로 둔다.

use std::future::{Ready, ready};

use actix_web::{
    FromRequest, HttpRequest, HttpResponse, Responder, ResponseError, dev::Payload, get,
    http::StatusCode, web,
};
use serde::{Deserialize, Serialize};

/// 개발 환경으로 인정하는 `APP_ENV` 값(소문자). 없거나 비어 있는 경우도 개발 환경으로 본다.
const DEV_ENVS: [&str; 4] = ["development", "dev", "local", "test"];

/// 우회가 실제로 켜졌는지를 담는다. 앱 상태(`web::Data`)로 등록한다.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct AuthConfig {
    bypass: bool,
}

impl AuthConfig {
    /// 환경 변수 값으로 만든다. 판별 로직은 이 함수 하나에만 있다.
    pub fn new(app_env: Option<&str>, auth_dev_bypass: Option<&str>) -> Self {
        let dev_env = match app_env.map(|v| v.trim().to_ascii_lowercase()) {
            None => true,
            Some(v) if v.is_empty() => true,
            Some(v) => DEV_ENVS.contains(&v.as_str()),
        };
        let requested = matches!(
            auth_dev_bypass
                .map(|v| v.trim().to_ascii_lowercase())
                .as_deref(),
            Some("true" | "1")
        );
        Self {
            bypass: dev_env && requested,
        }
    }

    /// `APP_ENV`와 `AUTH_DEV_BYPASS` 환경 변수에서 만든다.
    pub fn from_env() -> Self {
        let app_env = std::env::var("APP_ENV").ok();
        let bypass = std::env::var("AUTH_DEV_BYPASS").ok();
        Self::new(app_env.as_deref(), bypass.as_deref())
    }

    /// 우회가 효력을 갖는가.
    pub fn bypass_enabled(&self) -> bool {
        self.bypass
    }
}

/// 현재 로그인한 사용자. 로그인 방식(Google OIDC)은 아직 없어서, 지금은 우회가 켜졌을 때의 고정 dev 사용자뿐이다.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct CurrentUser {
    pub id: String,
    pub email: String,
    pub name: String,
}

impl CurrentUser {
    fn dev() -> Self {
        Self {
            id: "dev".into(),
            email: "dev@localhost".into(),
            name: "Dev User".into(),
        }
    }
}

/// 로그인이 필요한데 사용자를 확인하지 못했다. 본문은 `designs/api-design.md` 3절의 에러 형식이다.
#[derive(Debug)]
pub struct Unauthenticated;

impl std::fmt::Display for Unauthenticated {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("unauthenticated")
    }
}

impl ResponseError for Unauthenticated {
    fn status_code(&self) -> StatusCode {
        StatusCode::UNAUTHORIZED
    }

    fn error_response(&self) -> HttpResponse {
        HttpResponse::Unauthorized().json(unauthenticated_body())
    }
}

#[derive(Serialize)]
struct ErrorBody {
    error: ErrorDetail,
}

#[derive(Serialize)]
struct ErrorDetail {
    code: &'static str,
    message: &'static str,
}

fn unauthenticated_body() -> ErrorBody {
    ErrorBody {
        error: ErrorDetail {
            code: "unauthenticated",
            message: "로그인이 필요합니다.",
        },
    }
}

impl FromRequest for CurrentUser {
    type Error = Unauthenticated;
    type Future = Ready<Result<Self, Self::Error>>;

    fn from_request(req: &HttpRequest, _: &mut Payload) -> Self::Future {
        // 설정이 등록되지 않았으면 우회가 꺼진 것으로 본다(fail-closed).
        let bypass = req
            .app_data::<web::Data<AuthConfig>>()
            .is_some_and(|c| c.bypass_enabled());
        ready(if bypass {
            Ok(CurrentUser::dev())
        } else {
            Err(Unauthenticated)
        })
    }
}

/// `GET /api/me` — 현재 사용자. 로그인하지 않았으면 401.
#[get("/api/me")]
pub async fn me(user: CurrentUser) -> impl Responder {
    web::Json(user)
}

#[cfg(test)]
mod tests {
    use super::AuthConfig;

    fn on(env: Option<&str>, bypass: Option<&str>) -> bool {
        AuthConfig::new(env, bypass).bypass_enabled()
    }

    #[test]
    fn bypass_works_only_in_dev_environments() {
        assert!(on(None, Some("true")));
        assert!(on(Some(""), Some("true")));
        assert!(on(Some("development"), Some("true")));
        assert!(on(Some(" Dev "), Some("1")));
        assert!(on(Some("test"), Some("TRUE")));
    }

    #[test]
    fn bypass_is_ignored_outside_dev() {
        assert!(!on(Some("production"), Some("true")));
        assert!(!on(Some("PRODUCTION"), Some("true")));
        assert!(!on(Some("staging"), Some("true")));
        assert!(!on(Some("prod"), Some("1")));
    }

    #[test]
    fn bypass_needs_an_explicit_true() {
        assert!(!on(None, None));
        assert!(!on(None, Some("")));
        assert!(!on(None, Some("false")));
        assert!(!on(None, Some("yes")));
    }
}
