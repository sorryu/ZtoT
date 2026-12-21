//! `NUMERIC_ENGINE=rust` 배선: `/api/v1/analyses`가 compute 응답의 곡선·값을 Rust 수치 평가로 바꾸는지.
//! compute 대신 고정 응답을 돌려주는 가짜 서버를 띄운다(곡선·값은 일부러 0으로 채운다).

use std::path::Path;

use actix_web::{App, HttpResponse, HttpServer, http::StatusCode, test, web};
use serde_json::{Value, json};
use ztot_backend::api::Compute;

fn fixture() -> Value {
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/numeric/two-level.json");
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

/// compute 응답 꼴. `trees`가 null이면 Rust 경로를 쓸 수 없다.
fn compute_response(data: &Value, trees: Value) -> Value {
    let n = data["curves"]["temperature"].as_array().unwrap().len();
    let zeros = vec![0.0; n];
    let entry = json!({ "expression_latex": "", "value": 0.0, "method": "symbolic" });
    json!({
        "parse": {},
        "thermodynamics": { "f": entry, "u": entry, "s": entry, "cv": entry },
        "curves": {
            "temperature": data["curves"]["temperature"],
            "f": zeros, "u": zeros, "s": zeros, "cv": zeros,
        },
        "recognition": { "type": "A", "inferred": null, "notice": null },
        "model": null,
        "warnings": [],
        "temperature_range": data["temperature_range"],
        "trees": trees,
    })
}

async fn fake_compute(body: Value) -> String {
    let server = HttpServer::new(move || {
        let body = body.clone();
        App::new().route(
            "/internal/v1/derivations",
            web::post().to(move || {
                let body = body.clone();
                async move { HttpResponse::Ok().json(body) }
            }),
        )
    })
    .workers(1)
    .bind("127.0.0.1:0")
    .unwrap();
    let addr = server.addrs()[0];
    actix_web::rt::spawn(server.run());
    format!("http://{addr}")
}

async fn analyse(compute: Compute, data: &Value) -> Value {
    let app = test::init_service(
        App::new()
            .app_data(web::Data::new(compute))
            .configure(ztot_backend::configure),
    )
    .await;
    let req = test::TestRequest::post()
        .uri("/api/v1/analyses")
        .set_json(json!({
            "partition_function": data["input"]["latex"],
            "temperature_variable": "beta",
            "parameters": data["input"]["params"],
            "temperature": data["input"]["temperature"],
        }))
        .to_request();
    let resp = test::call_service(&app, req).await;
    assert_eq!(resp.status(), StatusCode::OK);
    test::read_body_json(resp).await
}

#[actix_web::test]
async fn rust_numeric_replaces_curves() {
    let data = fixture();
    let mut response = compute_response(&data, data["trees"].clone());
    let pressure = data["curves"]["temperature"].clone();
    response["curves"]["p"] = pressure.clone();
    let url = fake_compute(response).await;
    let out = analyse(Compute::new(url).with_numeric_rust(true), &data).await;
    for key in ["f", "u", "s", "cv"] {
        let v = out["thermodynamics"][key]["value"].as_f64().unwrap();
        let expected = data["values"][key].as_f64().unwrap();
        assert!(
            ((v - expected) / expected).abs() < 1e-12,
            "{key}: {v} != {expected}"
        );
        let curve = out["curves"][key].as_array().unwrap();
        let golden = data["curves"][key].as_array().unwrap();
        let (a, b) = (curve[100].as_f64().unwrap(), golden[100].as_f64().unwrap());
        assert!(((a - b) / b).abs() < 1e-12, "{key}[100]: {a} != {b}");
    }
    assert_eq!(out["curves"]["p"], pressure);
    assert!(out["meta"]["temperature_range"].is_object());
}

#[actix_web::test]
async fn off_or_without_trees_keeps_compute_curves() {
    let data = fixture();
    let url = fake_compute(compute_response(&data, data["trees"].clone())).await;
    let out = analyse(Compute::new(url), &data).await;
    assert_eq!(out["thermodynamics"]["u"]["value"], json!(0.0));

    let url = fake_compute(compute_response(&data, Value::Null)).await;
    let out = analyse(Compute::new(url).with_numeric_rust(true), &data).await;
    assert_eq!(out["thermodynamics"]["u"]["value"], json!(0.0));
    assert_eq!(out["curves"]["u"][100], json!(0.0));
}
