//! 대표 시스템 샘플러. 인식한 유형(A·B·C)에서 볼츠만 분포를 따르는 표본을 뽑는다.
//!
//! - 유형 A: 준위 i를 확률 g_i·e^(−E_i/T)/Z로 고른다.
//! - 유형 B: 이차 모드 하나의 에너지는 Gamma(1/2, T)이고, f개 모드의 합은 Gamma(f/2, T)다.
//! - 유형 C: 단일 입자 표본 N개의 합.

use rand::rngs::StdRng;
use rand::{Rng, SeedableRng};
use serde_json::{Value, json};

pub const VERIFY_SAMPLES: usize = 10_000;
pub const MAX_PARTICLES: u64 = 10_000;
pub const DISPLAY_PARTICLES: usize = 100;
pub const MAX_MODE_BARS: f64 = 20.0;

pub struct Level {
    pub energy: f64,
    pub degeneracy: f64,
}

/// 단일 입자(또는 계 전체) 모델.
pub enum Single {
    Levels(Vec<Level>),
    Quadratic(f64),
}

pub struct Animation {
    pub verification: Value,
    pub kind: &'static str,
    /// `spins`일 때 배치: `ring`(이웃끼리 결합한 고리) 또는 `grid`(독립 스핀).
    pub layout: Option<&'static str>,
    /// 그림에 필요한 계의 값(`collide`: 점유율 `packing`·차원 `dimensions`).
    pub params: Value,
    pub frames: Vec<Value>,
    pub warnings: Vec<Value>,
}

struct LevelSampler {
    energies: Vec<f64>,
    cumulative: Vec<f64>,
}

impl LevelSampler {
    fn new(levels: &[Level], temperature: f64) -> Self {
        let e_min = levels
            .iter()
            .map(|l| l.energy)
            .fold(f64::INFINITY, f64::min);
        let mut total = 0.0;
        let mut cumulative = Vec::with_capacity(levels.len());
        for l in levels {
            total += l.degeneracy * (-(l.energy - e_min) / temperature).exp();
            cumulative.push(total);
        }
        Self {
            energies: levels.iter().map(|l| l.energy).collect(),
            cumulative,
        }
    }

    fn index(&self, rng: &mut StdRng) -> usize {
        let total = *self.cumulative.last().unwrap_or(&1.0);
        let u = rng.random::<f64>() * total;
        self.cumulative
            .partition_point(|&c| c <= u)
            .min(self.cumulative.len() - 1)
    }
}

fn normal(rng: &mut StdRng) -> f64 {
    // Box–Muller
    let u1: f64 = 1.0 - rng.random::<f64>();
    let u2: f64 = rng.random::<f64>();
    (-2.0 * u1.ln()).sqrt() * (std::f64::consts::TAU * u2).cos()
}

/// Gamma(shape, scale) — Marsaglia–Tsang. shape < 1은 Gamma(shape+1)·U^(1/shape)로 바꾼다.
fn gamma(rng: &mut StdRng, shape: f64, scale: f64) -> f64 {
    if shape < 1.0 {
        let u: f64 = 1.0 - rng.random::<f64>();
        return gamma(rng, shape + 1.0, scale) * u.powf(1.0 / shape);
    }
    let d = shape - 1.0 / 3.0;
    let c = 1.0 / (9.0 * d).sqrt();
    loop {
        let x = normal(rng);
        let v = (1.0 + c * x).powi(3);
        if v <= 0.0 {
            continue;
        }
        let u: f64 = 1.0 - rng.random::<f64>();
        if u.ln() < 0.5 * x * x + d - d * v + d * v.ln() {
            return d * v * scale;
        }
    }
}

fn single_energy(model: &Single, sampler: Option<&LevelSampler>, t: f64, rng: &mut StdRng) -> f64 {
    match model {
        Single::Levels(_) => {
            let s = sampler.expect("levels sampler");
            s.energies[s.index(rng)]
        }
        Single::Quadratic(f) => gamma(rng, f / 2.0, t),
    }
}

fn mean_sd(xs: &[f64]) -> (f64, f64) {
    let n = xs.len() as f64;
    let mean = xs.iter().sum::<f64>() / n;
    let var = xs.iter().map(|x| (x - mean).powi(2)).sum::<f64>() / (n - 1.0);
    (mean, var.sqrt())
}

/// `particles`가 None이면 계 전체가 `model`(유형 A·B), Some(N)이면 유형 C다.
pub fn run(
    model: &Single,
    particles: Option<u64>,
    temperature: f64,
    u: f64,
    frame_count: usize,
    seed: u64,
) -> Animation {
    let mut rng = StdRng::seed_from_u64(seed);
    let sampler = match model {
        Single::Levels(levels) => Some(LevelSampler::new(levels, temperature)),
        Single::Quadratic(_) => None,
    };
    let sampler = sampler.as_ref();
    let n = particles.unwrap_or(1);

    // 검증: 단일 입자 표본 10,000개의 평균 × N 과 U를 비교한다(합의 평균과 기댓값이 같다).
    let draws: Vec<f64> = (0..VERIFY_SAMPLES)
        .map(|_| single_energy(model, sampler, temperature, &mut rng))
        .collect();
    let (mean, sd) = mean_sd(&draws);
    let scale = n as f64;
    let mean_energy = mean * scale;
    let standard_error = sd * scale / (VERIFY_SAMPLES as f64).sqrt();
    let passed = (mean_energy - u).abs() <= 3.0 * standard_error.max(1e-12 * u.abs().max(1.0));
    let verification = json!({
        "mean_energy": mean_energy,
        "u": u,
        "standard_error": standard_error,
        "passed": passed,
    });

    let mut warnings = Vec::new();
    let mut frames = Vec::with_capacity(frame_count);
    let kind = match (model, particles) {
        (Single::Levels(levels), _) => {
            let s = sampler.unwrap();
            for _ in 0..frame_count {
                let mut counts = vec![0u64; levels.len()];
                let mut energy = 0.0;
                for _ in 0..n {
                    let i = s.index(&mut rng);
                    counts[i] += 1;
                    energy += s.energies[i];
                }
                frames.push(json!({ "energy": energy, "level_counts": counts }));
            }
            "levels"
        }
        (Single::Quadratic(f), Some(_)) => {
            let shown = (n as usize).min(DISPLAY_PARTICLES);
            if n as usize > DISPLAY_PARTICLES {
                warnings.push(json!({
                    "code": "particle-display-limit",
                    "message": format!("입자 {n}개 중 {DISPLAY_PARTICLES}개만 담았습니다."),
                }));
            }
            for _ in 0..frame_count {
                let es: Vec<f64> = (0..n)
                    .map(|_| gamma(&mut rng, f / 2.0, temperature))
                    .collect();
                let energy: f64 = es.iter().sum();
                frames.push(json!({ "energy": energy, "particle_energies": &es[..shown] }));
            }
            "particles"
        }
        (Single::Quadratic(f), None) => {
            let modes = *f;
            if modes.fract() == 0.0 && (1.0..=MAX_MODE_BARS).contains(&modes) {
                for _ in 0..frame_count {
                    let es: Vec<f64> = (0..modes as usize)
                        .map(|_| gamma(&mut rng, 0.5, temperature))
                        .collect();
                    let energy: f64 = es.iter().sum();
                    frames.push(json!({ "energy": energy, "mode_energies": es }));
                }
                "modes"
            } else {
                for _ in 0..frame_count {
                    frames.push(json!({ "energy": gamma(&mut rng, modes / 2.0, temperature) }));
                }
                "energy"
            }
        }
    };

    Animation {
        verification,
        kind,
        layout: None,
        params: Value::Null,
        frames,
        warnings,
    }
}

fn verification_json(mean_energy: f64, standard_error: f64, u: f64) -> Value {
    let passed = (mean_energy - u).abs() <= 3.0 * standard_error.max(1e-12 * u.abs().max(1.0));
    json!({
        "mean_energy": mean_energy,
        "u": u,
        "standard_error": standard_error,
        "passed": passed,
    })
}

fn display_warning(n: usize) -> Vec<Value> {
    if n > DISPLAY_PARTICLES {
        vec![json!({
            "code": "particle-display-limit",
            "message": format!("입자 {n}개 중 {DISPLAY_PARTICLES}개만 담았습니다."),
        })]
    } else {
        Vec::new()
    }
}

/// 1차원 이징 고리(외부장 없음, E = −J Σ sᵢsᵢ₊₁, 주기 경계).
///
/// - 검증: 끊긴 결합 수 k는 결합마다 독립인 베르누이(p = e^(−βJ)/(2cosh βJ))의 합을
///   "k가 짝수"로 조건부한 분포라서, 그 분포에서 정확한 표본을 뽑아 평균 에너지를 U와 비교한다.
/// - 프레임: 정확한 평형 배치에서 시작해 프레임마다 메트로폴리스로 한 번 훑는다(N번 뒤집기 시도).
pub fn ising_ring(
    n: usize,
    j: f64,
    temperature: f64,
    u: f64,
    frame_count: usize,
    seed: u64,
) -> Animation {
    let mut rng = StdRng::seed_from_u64(seed);
    let beta = 1.0 / temperature;
    // p = P(결합이 끊김) = 1 / (1 + e^(2βJ))
    let p = 1.0 / (1.0 + (2.0 * beta * j).exp());

    // k(끊긴 결합 수, 짝수)의 정확한 분포 → 누적 분포
    let ln_p = p.ln();
    let ln_q = (1.0 - p).ln();
    let mut log_w: Vec<(usize, f64)> = Vec::new();
    let mut ln_choose = 0.0; // ln C(n, k)
    for k in 0..=n {
        if k > 0 {
            ln_choose += ((n - k + 1) as f64).ln() - (k as f64).ln();
        }
        if k % 2 == 0 {
            log_w.push((k, ln_choose + k as f64 * ln_p + (n - k) as f64 * ln_q));
        }
    }
    let max = log_w
        .iter()
        .map(|&(_, w)| w)
        .fold(f64::NEG_INFINITY, f64::max);
    let mut total = 0.0;
    let cumulative: Vec<f64> = log_w
        .iter()
        .map(|&(_, w)| {
            total += (w - max).exp();
            total
        })
        .collect();
    let energy_of = |k: usize| -j * (n as f64 - 2.0 * k as f64);
    let draws: Vec<f64> = (0..VERIFY_SAMPLES)
        .map(|_| {
            let x = rng.random::<f64>() * total;
            let i = cumulative
                .partition_point(|&c| c <= x)
                .min(cumulative.len() - 1);
            energy_of(log_w[i].0)
        })
        .collect();
    let (mean, sd) = mean_sd(&draws);
    let verification = verification_json(mean, sd / (VERIFY_SAMPLES as f64).sqrt(), u);

    // 정확한 평형 배치: 결합을 독립으로 뽑고 끊긴 수가 짝수일 때 받는다.
    let mut spins = vec![1i8; n];
    loop {
        let bonds: Vec<bool> = (0..n).map(|_| rng.random::<f64>() < p).collect();
        if bonds.iter().filter(|&&b| b).count() % 2 == 0 {
            spins[0] = if rng.random::<bool>() { 1 } else { -1 };
            for i in 1..n {
                spins[i] = if bonds[i - 1] {
                    -spins[i - 1]
                } else {
                    spins[i - 1]
                };
            }
            break;
        }
    }
    let ring_energy = |s: &[i8]| -> f64 {
        -j * (0..n)
            .map(|i| f64::from(s[i] * s[(i + 1) % n]))
            .sum::<f64>()
    };
    let mut energy = ring_energy(&spins);
    let shown = n.min(DISPLAY_PARTICLES);
    let mut frames = Vec::with_capacity(frame_count);
    for f in 0..frame_count {
        if f > 0 && n > 1 {
            for _ in 0..n {
                let i = rng.random_range(0..n);
                let left = spins[(i + n - 1) % n];
                let right = spins[(i + 1) % n];
                let de = 2.0 * j * f64::from(spins[i]) * f64::from(left + right);
                if de <= 0.0 || rng.random::<f64>() < (-de * beta).exp() {
                    spins[i] = -spins[i];
                    energy += de;
                }
            }
        }
        frames.push(json!({ "energy": energy, "spins": &spins[..shown] }));
    }

    Animation {
        verification,
        kind: "spins",
        layout: Some("ring"),
        params: Value::Null,
        frames,
        warnings: display_warning(n),
    }
}

/// 서로 독립인 2상태 스핀 N개. 상태 0(낮은 준위)이 ↑(+1), 1이 ↓(−1)이다.
/// 프레임마다 스핀을 확률 1/4로 골라 평형 분포에서 다시 뽑는다(열욕 갱신, 평형 분포를 바꾸지 않는다).
pub fn independent_spins(
    lo: f64,
    hi: f64,
    n: usize,
    temperature: f64,
    u: f64,
    frame_count: usize,
    seed: u64,
) -> Animation {
    let mut rng = StdRng::seed_from_u64(seed);
    let p_hi = 1.0 / (1.0 + ((hi - lo) / temperature).exp());
    let draws: Vec<f64> = (0..VERIFY_SAMPLES)
        .map(|_| if rng.random::<f64>() < p_hi { hi } else { lo })
        .collect();
    let (mean, sd) = mean_sd(&draws);
    let scale = n as f64;
    let verification =
        verification_json(mean * scale, sd * scale / (VERIFY_SAMPLES as f64).sqrt(), u);

    let mut up: Vec<bool> = (0..n).map(|_| rng.random::<f64>() >= p_hi).collect();
    let shown = n.min(DISPLAY_PARTICLES);
    let mut frames = Vec::with_capacity(frame_count);
    for f in 0..frame_count {
        if f > 0 {
            for s in up.iter_mut() {
                if rng.random::<f64>() < 0.25 {
                    *s = rng.random::<f64>() >= p_hi;
                }
            }
        }
        let n_up = up.iter().filter(|&&s| s).count() as f64;
        let energy = n_up * lo + (scale - n_up) * hi;
        let spins: Vec<i8> = up[..shown]
            .iter()
            .map(|&s| if s { 1 } else { -1 })
            .collect();
        frames.push(json!({ "energy": energy, "spins": spins }));
    }

    Animation {
        verification,
        kind: "spins",
        layout: Some("grid"),
        params: Value::Null,
        frames,
        warnings: display_warning(n),
    }
}

/// 배제 부피를 갖는 기체(강체구·반데르발스). 운동에너지는 이상기체와 같고(입자마다
/// Gamma(f/2, T)), 평균장 인력은 모든 배치에서 에너지를 `shift`만큼 옮긴다.
/// 충돌은 화면에서 탄성 충돌로 그리며, 프레임마다 총 운동에너지만 표본으로 맞춘다.
pub struct Gas {
    pub n: u64,
    /// 입자당 운동 자유도(= 차원)
    pub f: f64,
    /// 평균장 위치에너지(상수)
    pub shift: f64,
    /// 입자가 차지하는 부피 비율
    pub packing: f64,
}

pub fn hard_sphere_gas(
    Gas {
        n,
        f,
        shift,
        packing,
    }: Gas,
    temperature: f64,
    u: f64,
    frame_count: usize,
    seed: u64,
) -> Animation {
    let mut anim = run(
        &Single::Quadratic(f),
        Some(n),
        temperature,
        u - shift,
        frame_count,
        seed,
    );
    let v = &mut anim.verification;
    let mean_energy = v["mean_energy"].as_f64().unwrap_or(0.0) + shift;
    let standard_error = v["standard_error"].as_f64().unwrap_or(0.0);
    anim.verification = verification_json(mean_energy, standard_error, u);
    for frame in &mut anim.frames {
        let kinetic = frame["energy"].as_f64().unwrap_or(0.0);
        frame["kinetic_energy"] = json!(kinetic);
        frame["energy"] = json!(kinetic + shift);
    }
    anim.layout = Some("collide");
    anim.params = json!({ "packing": packing, "dimensions": f as u64 });
    anim
}

/// 계를 추론하지 못한 Z: 총 에너지를 평균 U, 분산 T²Cv인 정규분포로 근사한다.
/// 근사라서 검증(평균 vs U)은 의미가 없어 하지 않는다.
pub fn energy_approx(
    u: f64,
    cv: f64,
    temperature: f64,
    frame_count: usize,
    seed: u64,
) -> Animation {
    let mut rng = StdRng::seed_from_u64(seed);
    let sd = (temperature * temperature * cv.max(0.0)).sqrt();
    let frames = (0..frame_count)
        .map(|_| json!({ "energy": u + sd * normal(&mut rng) }))
        .collect();
    Animation {
        verification: Value::Null,
        kind: "energy",
        layout: None,
        params: Value::Null,
        frames,
        warnings: Vec::new(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn two_level_mean_matches_u() {
        let levels = vec![
            Level {
                energy: 0.0,
                degeneracy: 1.0,
            },
            Level {
                energy: 1.0,
                degeneracy: 1.0,
            },
        ];
        let u = 1.0 / (1.0_f64.exp() + 1.0);
        let a = run(&Single::Levels(levels), None, 1.0, u, 10, 42);
        assert_eq!(a.verification["passed"], true);
        assert_eq!(a.frames.len(), 10);
        assert_eq!(a.kind, "levels");
    }

    #[test]
    fn ising_ring_mean_matches_u() {
        // U = −N J [tanh(βJ) (1 + tanh^(N−2)(βJ)) / (1 + tanh^N(βJ))] (외부장 없는 고리)
        for &(n, j) in &[(8usize, 1.0f64), (5, -0.5), (1, 1.0), (2, 0.7)] {
            let t: f64 = 1.0;
            let th = (j / t).tanh();
            let u =
                -(n as f64) * j * th * (1.0 + th.powi(n as i32 - 2)) / (1.0 + th.powi(n as i32));
            let a = ising_ring(n, j, t, u, 20, 3);
            assert_eq!(a.verification["passed"], true, "n={n} j={j} u={u}");
            assert_eq!(a.kind, "spins");
            // 프레임 에너지가 배치와 맞는다
            let last = a.frames.last().unwrap();
            let s: Vec<i64> = last["spins"]
                .as_array()
                .unwrap()
                .iter()
                .map(|v| v.as_i64().unwrap())
                .collect();
            let e: f64 = -j * (0..n).map(|i| (s[i] * s[(i + 1) % n]) as f64).sum::<f64>();
            assert!((e - last["energy"].as_f64().unwrap()).abs() < 1e-9);
        }
    }

    #[test]
    fn independent_spins_mean_matches_u() {
        let n = 20;
        let u = -(n as f64) * 1.0f64.tanh();
        let a = independent_spins(-1.0, 1.0, n, 1.0, u, 10, 1);
        assert_eq!(a.verification["passed"], true);
        assert_eq!(a.layout, Some("grid"));
    }

    #[test]
    fn quadratic_mean_matches_u() {
        let a = run(&Single::Quadratic(3.0), Some(150), 1.0, 225.0, 5, 7);
        assert_eq!(a.verification["passed"], true);
        assert_eq!(a.kind, "particles");
        assert_eq!(a.warnings.len(), 1);
        let a = run(&Single::Quadratic(30.0), None, 1.0, 15.0, 5, 7);
        assert_eq!(a.kind, "energy");
        assert_eq!(a.verification["passed"], true);
    }

    #[test]
    fn hard_sphere_gas_mean_matches_u() {
        // 반데르발스: U = 3N/(2β) − aN²/V, N = 10, a = 1, V = 100, T = 1
        let a = hard_sphere_gas(
            Gas {
                n: 10,
                f: 3.0,
                shift: -1.0,
                packing: 0.025,
            },
            1.0,
            14.0,
            5,
            3,
        );
        assert_eq!(a.verification["passed"], true);
        assert_eq!(a.layout, Some("collide"));
        let f = &a.frames[0];
        let gap = f["energy"].as_f64().unwrap() - f["kinetic_energy"].as_f64().unwrap();
        assert!((gap + 1.0).abs() < 1e-12);
    }
}
