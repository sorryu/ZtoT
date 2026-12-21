//! Rust 수치 평가(`numeric.rs`) 골든 대조. 고정 데이터는 `compute/bench/make_numeric_fixtures.py`로
//! 만든다(식 트리는 compute 응답의 `trees`, 값·곡선은 `compute/tests/golden/`).

use std::path::{Path, PathBuf};
use std::time::Instant;

use serde_json::Value;
use ztot_backend::numeric::{Big, KEYS, Thermo};

const REL_TOL: f64 = 1e-12;
/// 격자 맨 앞(가장 낮은 온도) 점의 허용치. 지수 인자가 커 f64와 mpmath의 반올림 차이가 커진다.
const LOW_T_REL_TOL: f64 = 1e-9;
const ABS_TOL: f64 = 1e-300;

fn fixtures() -> Vec<PathBuf> {
    let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/numeric");
    let mut paths: Vec<_> = std::fs::read_dir(dir)
        .expect("fixtures/numeric")
        .map(|e| e.unwrap().path())
        .filter(|p| p.extension().is_some_and(|x| x == "json"))
        .collect();
    paths.sort();
    paths
}

fn rel(a: f64, b: f64) -> f64 {
    let d = (a - b).abs();
    if d <= ABS_TOL {
        0.0
    } else {
        d / b.abs().max(a.abs())
    }
}

fn load(path: &Path) -> (Value, Thermo) {
    let data: Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    let thermo = Thermo::compile(&data["trees"], &data["input"]["params"]).unwrap();
    (data, thermo)
}

fn curves(data: &Value, thermo: &Thermo) -> ztot_backend::numeric::Curves {
    let r = &data["temperature_range"];
    thermo
        .curves(
            r["min"].as_f64().unwrap(),
            r["max"].as_f64().unwrap(),
            r["points"].as_u64().unwrap() as usize,
        )
        .unwrap()
}

#[test]
fn matches_golden() {
    let paths = fixtures();
    assert!(paths.len() >= 7, "고정 데이터 {}개", paths.len());
    for path in paths {
        let name = path.file_stem().unwrap().to_string_lossy().to_string();
        let (data, thermo) = load(&path);

        let t = data["input"]["temperature"].as_f64().unwrap();
        let point = thermo.point(t, &mut Big::new()).unwrap();
        for (i, key) in KEYS.iter().enumerate() {
            let expected = data["values"][key].as_f64().unwrap();
            let e = rel(point[i], expected);
            assert!(
                e <= REL_TOL,
                "{name} {key} 값: {} != {expected} ({e:e})",
                point[i]
            );
        }

        let c = curves(&data, &thermo);
        let golden_t: Vec<f64> =
            serde_json::from_value(data["curves"]["temperature"].clone()).unwrap();
        assert_eq!(c.temperature, golden_t, "{name} 온도 격자");
        let (mut worst, mut worst_low) = (0.0f64, 0.0f64);
        for (i, key) in KEYS.iter().enumerate() {
            let expected: Vec<f64> = serde_json::from_value(data["curves"][key].clone()).unwrap();
            assert_eq!(c.values[i].len(), expected.len());
            for (j, (a, b)) in c.values[i].iter().zip(&expected).enumerate() {
                let e = rel(*a, *b);
                let tol = if j == 0 { LOW_T_REL_TOL } else { REL_TOL };
                assert!(
                    e <= tol,
                    "{name} {key}[{j}] T={}: {a} != {b} ({e:e})",
                    c.temperature[j]
                );
                if j == 0 {
                    worst_low = worst_low.max(e);
                } else {
                    worst = worst.max(e);
                }
            }
        }
        eprintln!("{name}: 최대 상대 오차 {worst:.1e}, 최저 온도 점 {worst_low:.1e}");
    }
}

/// D1 규모(준위 1,000개, 격자 200점) 시간 비교. 고정 데이터가 커서(약 3 MB) 레포에 없다.
/// `python -m bench.make_numeric_fixtures --levels PATH`로 만든 뒤
/// `NUMERIC_LEVELS_FIXTURE=PATH cargo test --release --test numeric -- --ignored --nocapture`.
#[test]
#[ignore]
fn levels_bench() {
    let path =
        PathBuf::from(std::env::var("NUMERIC_LEVELS_FIXTURE").expect("NUMERIC_LEVELS_FIXTURE"));
    let start = Instant::now();
    let (data, thermo) = load(&path);
    let compiled = start.elapsed();
    let mut times = Vec::new();
    let mut c = None;
    for _ in 0..5 {
        let s = Instant::now();
        c = Some(curves(&data, &thermo));
        times.push(s.elapsed().as_secs_f64());
    }
    times.sort_by(f64::total_cmp);
    let c = c.unwrap();
    let mut worst = 0.0f64;
    for (i, key) in KEYS.iter().enumerate() {
        let expected: Vec<f64> = serde_json::from_value(data["curves"][key].clone()).unwrap();
        for (a, b) in c.values[i].iter().zip(&expected) {
            worst = worst.max(rel(*a, *b));
        }
    }
    eprintln!(
        "levels-1000: 읽기·컴파일 {:.3}s, Rust 곡선 중앙값 {:.4}s, mpmath 곡선 {:.2}s, 최대 상대 오차 {worst:.1e}",
        compiled.as_secs_f64(),
        times[2],
        data["mpmath_curve_seconds"].as_f64().unwrap_or(f64::NAN),
    );
    assert!(worst <= LOW_T_REL_TOL);
}
