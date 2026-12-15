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
        frames,
        warnings,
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
    fn quadratic_mean_matches_u() {
        let a = run(&Single::Quadratic(3.0), Some(150), 1.0, 225.0, 5, 7);
        assert_eq!(a.verification["passed"], true);
        assert_eq!(a.kind, "particles");
        assert_eq!(a.warnings.len(), 1);
        let a = run(&Single::Quadratic(30.0), None, 1.0, 15.0, 5, 7);
        assert_eq!(a.kind, "energy");
        assert_eq!(a.verification["passed"], true);
    }
}
