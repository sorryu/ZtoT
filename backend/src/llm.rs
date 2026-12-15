//! 자연어 설명에서 분배함수 Z를 추론한다(Gemini API).
//! `GEMINI_API_KEY`가 없으면 이 기능만 꺼지고 나머지는 그대로 동작한다(비밀키 0개 부팅).
//! LLM이 낸 Z는 프론트가 기존 parse로 다시 검증하므로, 여기서는 형식만 확인한다.

use std::time::Duration;

use actix_web::{HttpResponse, http::StatusCode, post, web};
use serde_json::{Value, json};

const MAX_DESCRIPTION_CHARS: usize = 500;
const MAX_LATEX_CHARS: usize = 500;
const TIME_LIMIT: Duration = Duration::from_secs(30);
/// 식 500자와 파라미터 몇 개, 계 이름이 들어가는 JSON에 충분한 길이.
const MAX_OUTPUT_TOKENS: u32 = 512;
const DEFAULT_MODEL: &str = "gemini-flash-lite-latest";
const ENDPOINT: &str = "https://generativelanguage.googleapis.com/v1beta/models";

const SYSTEM_PROMPT: &str = r#"You convert a natural-language description of a physical system (Korean or English) into its canonical partition function Z for a statistical physics web app. Units: k_B = 1.

Output rules:
- partition_function: LaTeX for Z only (no "Z ="), at most 500 characters. Use \beta for inverse temperature (temperature_variable "beta") unless the user clearly wants T.
- Parameter symbols must be LaTeX commands or plain letters such as \epsilon, \hbar, \omega, \mu, J, B, N, V, m, h. Do not use k_B; it is 1.
- Allowed: + - * / ^, \frac, \left( \right), e^{...}, \exp, \ln, \sinh, \cosh, \tanh, N!, \sum_{n=0}^{\infty}.
- parameters: every symbol other than \beta or T, with a numeric value. Use the user's values; otherwise 1, and keep particle counts N small (about 10 to 50).
- temperature: the temperature T to show (user's value, otherwise 1).
- system: short Korean name of the system.
- If the description is not a physical system you can model, return partition_function "" and explain in system.

Examples:
- "두 에너지 준위 0과 ε" -> 1 + e^{-\beta \epsilon}, parameters epsilon=1
- "양자 조화진동자" -> \frac{1}{2\sinh(\beta\hbar\omega/2)}, parameters hbar=1, omega=1
- "고전 이상기체 N개" -> \frac{V^N}{N!} \left(\frac{2\pi m}{\beta h^2}\right)^{3N/2}, parameters V=1, N=50, m=1, h=1
- "N개 독립 스핀, 자기장 B" -> (2\cosh(\beta\mu B))^N, parameters mu=1, B=1, N=20
- "1차원 이징 고리" -> (2\cosh(\beta J))^N + (2\sinh(\beta J))^N, parameters J=1, N=8"#;

/// Gemini 클라이언트. 키가 없으면 `None`.
#[derive(Clone)]
pub struct Llm {
    key: Option<String>,
    model: String,
    http: reqwest::Client,
}

impl Llm {
    pub fn from_env() -> Self {
        let nonempty = |k: &str| std::env::var(k).ok().filter(|v| !v.is_empty());
        Self {
            key: nonempty("GEMINI_API_KEY"),
            model: nonempty("GEMINI_MODEL").unwrap_or_else(|| DEFAULT_MODEL.to_string()),
            http: reqwest::Client::builder()
                .timeout(TIME_LIMIT)
                .build()
                .expect("reqwest client"),
        }
    }

    pub fn enabled(&self) -> bool {
        self.key.is_some()
    }
}

fn error(status: StatusCode, code: &str, message: &str) -> HttpResponse {
    HttpResponse::build(status).json(json!({ "error": { "code": code, "message": message } }))
}

fn schema() -> Value {
    json!({
        "type": "OBJECT",
        "properties": {
            "system": { "type": "STRING" },
            "partition_function": { "type": "STRING" },
            "temperature_variable": { "type": "STRING", "enum": ["beta", "T"] },
            "parameters": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "name": { "type": "STRING" },
                        "value": { "type": "NUMBER" }
                    },
                    "required": ["name", "value"]
                }
            },
            "temperature": { "type": "NUMBER" }
        },
        "required": ["system", "partition_function", "temperature_variable", "parameters", "temperature"]
    })
}

/// 파라미터 이름을 parse가 돌려주는 이름(`\epsilon` → `epsilon`)에 맞춘다.
fn param_name(raw: &str) -> Option<String> {
    let name = raw.trim().trim_start_matches('\\');
    let ok = !name.is_empty()
        && name.len() <= 32
        && name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_');
    ok.then(|| name.to_string())
}

/// Gemini가 JSON 문자열에 `\beta`를 이스케이프하지 않고 넣으면 `\b`가 백스페이스로 읽힌다
/// (`\frac`→폼피드, `\tanh`→탭, `\nu`→줄바꿈, `\rho`→복귀도 같다). LaTeX에는 이런 제어 문자가
/// 나올 일이 없으므로, 영문자 앞의 제어 문자를 원래의 `\` + 글자로 되돌린다.
fn repair_escapes(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 8);
    let mut chars = s.chars().peekable();
    while let Some(c) = chars.next() {
        let letter = match c {
            '\u{8}' => Some('b'),
            '\u{c}' => Some('f'),
            '\t' => Some('t'),
            '\n' => Some('n'),
            '\r' => Some('r'),
            _ => None,
        };
        match letter {
            Some(l) if chars.peek().is_some_and(|n| n.is_ascii_alphabetic()) => {
                out.push('\\');
                out.push(l);
            }
            _ => out.push(c),
        }
    }
    out
}

/// Gemini 응답 본문에서 추론 결과를 꺼내 공개 응답 형태로 바꾼다.
pub fn to_response(gemini: &Value) -> Result<Value, &'static str> {
    let text = gemini["candidates"][0]["content"]["parts"][0]["text"]
        .as_str()
        .ok_or("응답에 본문이 없습니다")?;
    let out: Value = serde_json::from_str(text).map_err(|_| "응답이 JSON이 아닙니다")?;
    let repaired = repair_escapes(out["partition_function"].as_str().unwrap_or(""));
    let latex = repaired.trim();
    let system = out["system"].as_str().unwrap_or("").to_string();
    if latex.is_empty() {
        return Ok(json!({ "partition_function": null, "system": system }));
    }
    if latex.chars().count() > MAX_LATEX_CHARS {
        return Err("추론한 식이 500자를 넘습니다");
    }
    let variable = match out["temperature_variable"].as_str() {
        Some("T") => "T",
        _ => "beta",
    };
    let mut parameters = serde_json::Map::new();
    for p in out["parameters"].as_array().into_iter().flatten() {
        if let (Some(name), Some(value)) =
            (p["name"].as_str().and_then(param_name), p["value"].as_f64())
            && value.is_finite()
        {
            parameters.insert(name, json!(value));
        }
    }
    let temperature = out["temperature"]
        .as_f64()
        .filter(|t| t.is_finite() && *t > 0.0)
        .unwrap_or(1.0);
    Ok(json!({
        "partition_function": latex,
        "temperature_variable": variable,
        "parameters": parameters,
        "temperature": temperature,
        "system": system,
    }))
}

#[post("/api/v1/partition-functions/infer")]
async fn infer(llm: Option<web::Data<Llm>>, body: web::Json<Value>) -> HttpResponse {
    let Some(key) = llm.as_ref().and_then(|l| l.key.clone()) else {
        return error(
            StatusCode::SERVICE_UNAVAILABLE,
            "llm-unavailable",
            "자연어 입력이 꺼져 있습니다(GEMINI_API_KEY 없음).",
        );
    };
    let llm = llm.unwrap();
    let description = body["description"].as_str().unwrap_or("").trim();
    if description.is_empty() {
        return error(
            StatusCode::BAD_REQUEST,
            "invalid-request",
            "설명이 비어 있습니다.",
        );
    }
    if description.chars().count() > MAX_DESCRIPTION_CHARS {
        return error(
            StatusCode::BAD_REQUEST,
            "input-too-large",
            "설명이 500자를 넘습니다.",
        );
    }

    let request = json!({
        "systemInstruction": { "parts": [{ "text": SYSTEM_PROMPT }] },
        "contents": [{ "role": "user", "parts": [{ "text": description }] }],
        "generationConfig": {
            "temperature": 0,
            // 응답 시간을 줄인다: 출력은 짧은 JSON 하나라 길이를 묶고, 생각(thinking) 단계는 최소로 둔다.
            // 현행 Flash-Lite는 `thinkingBudget: 0`을 400으로 거부하고 `thinkingLevel`만 받는다(2026-12-16 확인).
            "maxOutputTokens": MAX_OUTPUT_TOKENS,
            "thinkingConfig": { "thinkingLevel": "minimal" },
            "responseMimeType": "application/json",
            "responseSchema": schema(),
        },
    });
    let resp = llm
        .http
        .post(format!("{ENDPOINT}/{}:generateContent", llm.model))
        .header("x-goog-api-key", key)
        .json(&request)
        .send()
        .await;
    let resp = match resp {
        Ok(r) => r,
        Err(e) if e.is_timeout() => {
            return error(
                StatusCode::GATEWAY_TIMEOUT,
                "llm-timeout",
                "LLM 응답이 30초를 넘었습니다.",
            );
        }
        Err(_) => {
            return error(
                StatusCode::BAD_GATEWAY,
                "llm-error",
                "LLM에 연결할 수 없습니다.",
            );
        }
    };
    let status = resp.status();
    if status.as_u16() == 429 {
        return error(
            StatusCode::TOO_MANY_REQUESTS,
            "llm-rate-limited",
            "LLM 무료 사용 한도에 걸렸습니다. 잠시 뒤 다시 시도하세요.",
        );
    }
    if !status.is_success() {
        eprintln!(
            "gemini error: {status} {}",
            resp.text().await.unwrap_or_default()
        );
        return error(
            StatusCode::BAD_GATEWAY,
            "llm-error",
            "LLM 호출에 실패했습니다.",
        );
    }
    let Ok(value) = resp.json::<Value>().await else {
        return error(
            StatusCode::BAD_GATEWAY,
            "llm-error",
            "LLM 응답을 읽을 수 없습니다.",
        );
    };
    match to_response(&value) {
        Ok(v) => HttpResponse::Ok().json(v),
        Err(reason) => error(StatusCode::BAD_GATEWAY, "llm-error", reason),
    }
}

pub fn configure(cfg: &mut web::ServiceConfig) {
    cfg.service(infer);
}

#[cfg(test)]
mod tests {
    use super::*;

    fn wrap(inner: Value) -> Value {
        json!({ "candidates": [{ "content": { "parts": [{ "text": inner.to_string() }] } }] })
    }

    #[test]
    fn repairs_unescaped_latex() {
        // 모델이 쓴 원문 JSON 텍스트: `\beta`·`\frac`·`\tanh`·`\nu`·`\rho`가 JSON 이스케이프로 읽힌다.
        let text = r#"{"system":"x","partition_function":"\frac{1}{\nu} e^{-\beta \rho} \tanh(x)","temperature_variable":"beta","parameters":[],"temperature":1}"#;
        let gemini = json!({ "candidates": [{ "content": { "parts": [{ "text": text }] } }] });
        let v = to_response(&gemini).unwrap();
        assert_eq!(
            v["partition_function"],
            r"\frac{1}{\nu} e^{-\beta \rho} \tanh(x)"
        );
    }

    #[test]
    fn converts_gemini_output() {
        let v = to_response(&wrap(json!({
            "system": "이준위계",
            "partition_function": "1 + e^{-\\beta \\epsilon}",
            "temperature_variable": "beta",
            "parameters": [{ "name": "\\epsilon", "value": 2.0 }, { "name": "bad name", "value": 1.0 }],
            "temperature": 0.5
        })))
        .unwrap();
        assert_eq!(v["partition_function"], "1 + e^{-\\beta \\epsilon}");
        assert_eq!(v["parameters"], json!({ "epsilon": 2.0 }));
        assert_eq!(v["temperature"], 0.5);
    }

    #[test]
    fn empty_formula_means_not_a_system() {
        let v = to_response(&wrap(json!({
            "system": "물리계가 아닙니다",
            "partition_function": "",
            "temperature_variable": "beta",
            "parameters": [],
            "temperature": 1
        })))
        .unwrap();
        assert!(v["partition_function"].is_null());
    }

    #[test]
    fn rejects_missing_body() {
        assert!(to_response(&json!({})).is_err());
    }
}
