//! 공개 분석 API(`/api/v1/...`). 크기 검사 뒤 Python compute 모듈(`/internal/v1/...`)을 부른다.
//! 오류는 바로 돌려줄 `HttpResponse`로 다루므로 큰 `Err` 변형을 허용한다.
#![allow(clippy::result_large_err)]

use std::time::Duration;

use actix_web::{HttpResponse, http::StatusCode, post, web};
use serde_json::{Map, Value, json};

use crate::numeric;
use crate::sampler::{self, Level, Single};

pub const APP_VERSION: &str = env!("CARGO_PKG_VERSION");
const MAX_BODY_BYTES: usize = 16 * 1024;
const MAX_LATEX_CHARS: usize = 500;
const TIME_LIMIT: Duration = Duration::from_secs(10);
const DEFAULT_COMPUTE_URL: &str = "http://127.0.0.1:8001";

/// compute 모듈 클라이언트. 앱 상태(`web::Data`)로 등록한다.
#[derive(Clone)]
pub struct Compute {
    base: String,
    http: reqwest::Client,
    /// `NUMERIC_ENGINE=rust`: 분석 응답의 곡선·값을 Rust 수치 평가(`numeric.rs`)로 바꾼다.
    numeric_rust: bool,
}

impl Compute {
    pub fn from_env() -> Self {
        let base = std::env::var("COMPUTE_URL")
            .ok()
            .filter(|v| !v.is_empty())
            .unwrap_or_else(|| DEFAULT_COMPUTE_URL.to_string());
        let numeric_rust = std::env::var("NUMERIC_ENGINE").is_ok_and(|v| v.trim() == "rust");
        Self::new(base).with_numeric_rust(numeric_rust)
    }

    pub fn with_numeric_rust(mut self, on: bool) -> Self {
        self.numeric_rust = on;
        self
    }

    pub fn numeric_rust(&self) -> bool {
        self.numeric_rust
    }

    pub fn new(base: String) -> Self {
        let http = reqwest::Client::builder()
            .timeout(TIME_LIMIT)
            .build()
            .expect("reqwest client");
        Self {
            base: base.trim_end_matches('/').to_string(),
            http,
            numeric_rust: false,
        }
    }

    async fn call(&self, path: &str, body: &Value) -> Result<Value, HttpResponse> {
        let resp = self
            .http
            .post(format!("{}{path}", self.base))
            .json(body)
            .send()
            .await
            .map_err(|e| {
                if e.is_timeout() {
                    error(
                        StatusCode::BAD_REQUEST,
                        "time-limit-exceeded",
                        "계산 시간 한도(10초)를 넘었습니다.",
                    )
                } else {
                    error(
                        StatusCode::SERVICE_UNAVAILABLE,
                        "compute-unavailable",
                        "계산 모듈에 연결할 수 없습니다.",
                    )
                }
            })?;
        let status = resp.status();
        let value: Value = resp.json().await.map_err(|e| {
            if e.is_timeout() {
                error(
                    StatusCode::BAD_REQUEST,
                    "time-limit-exceeded",
                    "계산 시간 한도(10초)를 넘었습니다.",
                )
            } else {
                internal()
            }
        })?;
        if status.is_success() {
            Ok(value)
        } else if status.is_client_error() {
            Err(HttpResponse::build(StatusCode::from_u16(status.as_u16()).unwrap()).json(value))
        } else {
            Err(internal())
        }
    }
}

fn error(status: StatusCode, code: &str, message: &str) -> HttpResponse {
    HttpResponse::build(status).json(json!({ "error": { "code": code, "message": message } }))
}

fn internal() -> HttpResponse {
    error(
        StatusCode::INTERNAL_SERVER_ERROR,
        "internal-error",
        "서버 내부 오류가 발생했습니다.",
    )
}

fn invalid(reason: &str) -> HttpResponse {
    HttpResponse::BadRequest().json(json!({
        "error": {
            "code": "invalid-request",
            "message": "요청 형식이 올바르지 않습니다.",
            "details": [{ "position": null, "reason": reason }],
        }
    }))
}

/// 6.1 검사 순서의 1~3번: 본문 크기, JSON 객체, 식 길이.
fn read_body(bytes: &[u8]) -> Result<Map<String, Value>, HttpResponse> {
    if bytes.len() > MAX_BODY_BYTES {
        return Err(error(
            StatusCode::BAD_REQUEST,
            "input-too-large",
            "요청 본문이 16 KiB를 넘습니다.",
        ));
    }
    let value: Value =
        serde_json::from_slice(bytes).map_err(|_| invalid("body: JSON이 아닙니다"))?;
    let Value::Object(map) = value else {
        return Err(invalid("body: JSON 객체가 아닙니다"));
    };
    match map.get("partition_function") {
        Some(Value::String(s)) if s.chars().count() > MAX_LATEX_CHARS => Err(error(
            StatusCode::BAD_REQUEST,
            "input-too-large",
            "식이 500자를 넘습니다.",
        )),
        Some(Value::String(s)) if s.is_empty() => Err(invalid("partition_function: 비어 있습니다")),
        _ => Ok(map),
    }
}

#[post("/api/v1/partition-functions/parse")]
async fn parse(compute: web::Data<Compute>, body: web::Bytes) -> HttpResponse {
    let map = match read_body(&body) {
        Ok(m) => m,
        Err(r) => return r,
    };
    match compute
        .call(
            "/internal/v1/partition-functions/parse",
            &Value::Object(map),
        )
        .await
    {
        Ok(v) => HttpResponse::Ok().json(v),
        Err(r) => r,
    }
}

#[post("/api/v1/analyses")]
async fn analyses(compute: web::Data<Compute>, body: web::Bytes) -> HttpResponse {
    let mut map = match read_body(&body) {
        Ok(m) => m,
        Err(r) => return r,
    };
    map.entry("temperature_range").or_insert(Value::Null);
    let req = Value::Object(map);
    let mut out = match compute.call("/internal/v1/derivations", &req).await {
        Ok(v) => v,
        Err(r) => return r,
    };
    if compute.numeric_rust && out.get("units").is_none() {
        out = rust_numeric(out, &req).await;
    }
    let Some(obj) = out.as_object_mut() else {
        return internal();
    };
    let range = obj.remove("temperature_range").unwrap_or(Value::Null);
    obj.insert(
        "meta".into(),
        json!({ "temperature_range": range, "app_version": APP_VERSION }),
    );
    HttpResponse::Ok().json(out)
}

/// compute 응답의 곡선·값을 Rust 수치 평가로 바꾼다. 실패하면 compute 값을 그대로 둔다
/// (compute는 지금도 mpmath로 곡선을 계산해 보낸다).
async fn rust_numeric(out: Value, req: &Value) -> Value {
    let Value::Object(mut obj) = out else {
        return out;
    };
    let params = req["parameters"].clone();
    let Some(temperature) = req["temperature"].as_f64() else {
        return Value::Object(obj);
    };
    let original = obj.clone();
    let result = web::block(move || {
        let r = numeric::apply(&mut obj, &params, temperature);
        (obj, r)
    })
    .await;
    match result {
        Ok((obj, Ok(()))) => Value::Object(obj),
        Ok((_, Err(e))) => {
            eprintln!("numeric: Rust 수치 평가 실패, compute 곡선 사용: {e}");
            Value::Object(original)
        }
        Err(_) => Value::Object(original),
    }
}

#[post("/api/v1/animations")]
async fn animations(compute: web::Data<Compute>, body: web::Bytes) -> HttpResponse {
    let mut map = match read_body(&body) {
        Ok(m) => m,
        Err(r) => return r,
    };
    let frame_count = match map.remove("frame_count") {
        None => 200,
        Some(v) => match v.as_u64() {
            Some(n @ 1..=200) => n as usize,
            _ => return invalid("frame_count: 1 이상 200 이하의 정수여야 합니다"),
        },
    };
    let seed = match map.remove("seed") {
        None => 42,
        Some(v) => match v.as_u64() {
            Some(s) if s < (1u64 << 53) => s,
            _ => return invalid("seed: 0 이상 2^53 − 1 이하의 정수여야 합니다"),
        },
    };
    if map.contains_key("temperature_range") {
        return invalid("temperature_range: 정의되지 않은 필드입니다");
    }
    if map.contains_key("parameter_roles") {
        return invalid("parameter_roles: 정의되지 않은 필드입니다");
    }
    let temperature = map
        .get("temperature")
        .and_then(Value::as_f64)
        .unwrap_or(1.0);
    map.insert("temperature_range".into(), Value::Null);
    let derived = match compute
        .call(
            "/internal/v1/derivations?include_conjugates=false",
            &Value::Object(map),
        )
        .await
    {
        Ok(v) => v,
        Err(r) => return r,
    };

    let u = derived["thermodynamics"]["u"]["value"]
        .as_f64()
        .unwrap_or(0.0);
    let warnings: Vec<Value> = derived["warnings"].as_array().cloned().unwrap_or_default();
    let mut meta = json!({ "seed": seed, "app_version": APP_VERSION });
    if let Some(unit) = derived["units"]["representative_energy"].as_str() {
        meta["energy_over_k_b_unit"] = json!(unit);
    }
    let unavailable = |reason: &str, warnings: Vec<Value>| {
        HttpResponse::Ok().json(json!({
            "verification": null,
            "animation": { "available": false, "reason": reason, "kind": null, "layout": null, "frames": [] },
            "warnings": warnings,
            "meta": meta,
        }))
    };

    // 계 추론(compute의 `model`)이 특정 계를 골랐으면 그 계로 시뮬레이션한다.
    let inferred = &derived["model"];
    let params = &inferred["parameters"];
    let count = as_count(&params["N"]);
    let special: Option<Box<dyn FnOnce() -> sampler::Animation + Send>> = match inferred["id"]
        .as_str()
    {
        Some("ising-1d") | Some("paramagnet")
            if count.is_some_and(|n| n > sampler::MAX_PARTICLES) =>
        {
            return unavailable("입자 수가 한도(10,000)를 넘었습니다", warnings);
        }
        Some("ising-1d") => match (count, params["J"].as_f64()) {
            (Some(n), Some(j)) => Some(Box::new(move || {
                sampler::ising_ring(n as usize, j, temperature, u, frame_count, seed)
            })),
            _ => None,
        },
        Some("paramagnet") => match (
            count,
            params["levels"][0].as_f64(),
            params["levels"][1].as_f64(),
        ) {
            (Some(n), Some(lo), Some(hi)) => Some(Box::new(move || {
                sampler::independent_spins(lo, hi, n as usize, temperature, u, frame_count, seed)
            })),
            _ => None,
        },
        Some("hard-sphere-gas") => match (
            count,
            params["f"].as_f64(),
            params["shift"].as_f64(),
            params["packing"].as_f64(),
        ) {
            (Some(n), _, _, _) if n > sampler::MAX_PARTICLES => {
                return unavailable("입자 수가 한도(10,000)를 넘었습니다", warnings);
            }
            (Some(n), Some(f), Some(shift), Some(packing)) => Some(Box::new(move || {
                let gas = sampler::Gas {
                    n,
                    f,
                    shift,
                    packing,
                };
                sampler::hard_sphere_gas(gas, temperature, u, frame_count, seed)
            })),
            _ => None,
        },
        Some("energy-approx") => {
            let cv = derived["thermodynamics"]["cv"]["value"]
                .as_f64()
                .unwrap_or(0.0);
            Some(Box::new(move || {
                sampler::energy_approx(u, cv, temperature, frame_count, seed)
            }))
        }
        _ => None,
    };
    if let Some(job) = special {
        let Ok(anim) = web::block(job).await else {
            return internal();
        };
        return respond(anim, warnings, meta);
    }

    let rec = &derived["recognition"];
    let (model, particles) = match rec["type"].as_str() {
        Some("A") | Some("B") => match single_model(rec) {
            Some(m) => (m, None),
            None => {
                return unavailable("대표 시스템을 추론할 수 없는 분배함수입니다", warnings);
            }
        },
        Some("C") => {
            let count = as_count(&rec["inferred"]["particle_count"]).unwrap_or(0);
            if count > sampler::MAX_PARTICLES {
                return unavailable("입자 수가 한도(10,000)를 넘었습니다", warnings);
            }
            match single_model(&rec["inferred"]["single_particle"]) {
                Some(m) => (m, Some(count)),
                None => {
                    return unavailable(
                        "곱 구조는 인식했으나 단일 입자 모델을 추론할 수 없습니다",
                        warnings,
                    );
                }
            }
        }
        _ => return unavailable("대표 시스템을 추론할 수 없는 분배함수입니다", warnings),
    };

    let result =
        web::block(move || sampler::run(&model, particles, temperature, u, frame_count, seed))
            .await;
    let Ok(anim) = result else {
        return internal();
    };
    respond(anim, warnings, meta)
}

/// 입자 수. u64를 넘는 수(예: 6.022e23)는 JSON에서 실수로 읽히므로 u64::MAX로 포화시켜
/// 한도 검사에 걸리게 한다.
fn as_count(v: &Value) -> Option<u64> {
    v.as_u64().or_else(|| {
        v.as_f64()
            .filter(|x| x.is_finite() && *x >= 0.0 && x.fract() == 0.0)
            .map(|x| x as u64)
    })
}

fn respond(anim: sampler::Animation, mut warnings: Vec<Value>, meta: Value) -> HttpResponse {
    warnings.extend(anim.warnings);
    HttpResponse::Ok().json(json!({
        "verification": anim.verification,
        "animation": {
            "available": true,
            "reason": null,
            "kind": anim.kind,
            "layout": anim.layout,
            "params": anim.params,
            "frames": anim.frames,
        },
        "warnings": warnings,
        "meta": meta,
    }))
}

/// `{type, inferred}`에서 단일 모델을 읽는다.
fn single_model(rec: &Value) -> Option<Single> {
    match rec["type"].as_str()? {
        "A" => {
            let levels = rec["inferred"]["levels"]
                .as_array()?
                .iter()
                .map(|l| {
                    Some(Level {
                        energy: l["energy"].as_f64()?,
                        degeneracy: l["degeneracy"].as_f64()?,
                    })
                })
                .collect::<Option<Vec<_>>>()?;
            (!levels.is_empty()).then_some(Single::Levels(levels))
        }
        "B" => {
            let f = rec["inferred"]["degrees_of_freedom"].as_f64()?;
            (f > 0.0).then_some(Single::Quadratic(f))
        }
        _ => None,
    }
}

pub fn configure(cfg: &mut web::ServiceConfig) {
    cfg.service(parse).service(analyses).service(animations);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn huge_particle_count_saturates() {
        let v: Value = serde_json::from_str("602200000000000000000000").unwrap();
        assert_eq!(as_count(&v), Some(u64::MAX));
        assert_eq!(as_count(&serde_json::json!(50)), Some(50));
        assert_eq!(as_count(&serde_json::json!(1.5)), None);
    }
}
