//! 식 트리(`schema/expr.schema.json`) 수치 평가: 열역학량 곡선·현재 온도 값.
//!
//! compute 응답의 `trees`(파라미터 대입 전 ln Z·F·U·S·Cv)를 파라미터 값과 함께 스택 기계 명령으로
//! 한 번 컴파일하고, 온도 격자의 각 점에서 평가한다. 먼저 f64로 계산하고, 결과가 유한하지 않거나
//! 중간에 `exp`·`sinh`·`cosh` 인자의 절댓값이 700을 넘은 점만 임의 정밀도(astro-float, 128비트,
//! 약 38자리)로 다시 계산한다. compute의 mpmath(30자리) 경로와 같은 값을 내는 것이 목표다
//! (골든 대조는 `tests/numeric.rs`).
//!
//! 기본은 꺼져 있다. 환경 변수 `NUMERIC_ENGINE=rust`일 때만 `api.rs`가 compute의 곡선을 이 결과로
//! 바꾼다. 평가에 실패하면 compute의 곡선을 그대로 둔다.

use std::collections::HashMap;

use astro_float::{BigFloat, Consts, Radix, RoundingMode};
use serde::Deserialize;
use serde_json::{Map, Value};

/// 임의 정밀도 경로의 비트 수. mpmath 30자리(약 100비트)보다 조금 크게 둔다.
const BIG_PREC: usize = 128;
/// f64 경로에서 이보다 큰 지수 함수 인자가 나오면 그 점은 임의 정밀도로 다시 계산한다.
const EXP_LIMIT: f64 = 700.0;
pub const KEYS: [&str; 4] = ["f", "u", "s", "cv"];

/// 식 트리 노드. 스키마의 `op`별 꼴과 같다(`float`의 `dps`는 읽지 않는다).
#[derive(Debug, Clone, Deserialize)]
#[serde(tag = "op", rename_all = "lowercase")]
pub enum Expr {
    Num { p: String, q: String },
    Float { v: String },
    Const { name: String },
    Sym { name: String },
    Add { args: Vec<Expr> },
    Mul { args: Vec<Expr> },
    Pow { args: Vec<Expr> },
    Exp { args: Vec<Expr> },
    Log { args: Vec<Expr> },
    Sinh { args: Vec<Expr> },
    Cosh { args: Vec<Expr> },
    Tanh { args: Vec<Expr> },
    Loggamma { args: Vec<Expr> },
    Gamma { args: Vec<Expr> },
}

/// 상수. 정밀도마다 한 번씩 값으로 바꾼다.
#[derive(Debug, Clone)]
enum Lit {
    Rational(String, String),
    Decimal(String),
    Pi,
    E,
    Value(f64),
}

#[derive(Debug, Clone, Copy)]
enum Unary {
    Exp,
    Log,
    Sinh,
    Cosh,
    Tanh,
    LogGamma,
    Gamma,
}

#[derive(Debug, Clone, Copy)]
enum Op {
    Lit(usize),
    Beta,
    Add(usize),
    Mul(usize),
    Pow,
    PowI(i32),
    Unary(Unary),
}

/// 컴파일한 식 하나. 변수는 β 하나이고, 파라미터는 상수로 들어가 있다.
#[derive(Debug, Clone)]
pub struct Program {
    ops: Vec<Op>,
    lits: Vec<Lit>,
    lits_f64: Vec<Fv>,
}

impl Program {
    pub fn compile(expr: &Expr, params: &HashMap<String, f64>) -> Result<Self, String> {
        let mut prog = Program {
            ops: Vec::new(),
            lits: Vec::new(),
            lits_f64: Vec::new(),
        };
        prog.emit(expr, params)?;
        let mut f = F64::default();
        prog.lits_f64 = prog.lits.iter().map(|l| f.lit(l)).collect();
        Ok(prog)
    }

    fn push_lit(&mut self, lit: Lit) {
        self.ops.push(Op::Lit(self.lits.len()));
        self.lits.push(lit);
    }

    fn emit(&mut self, expr: &Expr, params: &HashMap<String, f64>) -> Result<(), String> {
        fn unary(args: &[Expr]) -> Result<&Expr, String> {
            match args {
                [a] => Ok(a),
                _ => Err("단항 함수의 인자는 하나여야 합니다".to_string()),
            }
        }
        let (arg, op) = match expr {
            Expr::Num { p, q } => {
                self.push_lit(Lit::Rational(p.clone(), q.clone()));
                return Ok(());
            }
            Expr::Float { v } => {
                self.push_lit(Lit::Decimal(v.clone()));
                return Ok(());
            }
            Expr::Const { name } => {
                let lit = match name.as_str() {
                    "pi" => Lit::Pi,
                    "e" => Lit::E,
                    _ => return Err(format!("알 수 없는 상수 {name}")),
                };
                self.push_lit(lit);
                return Ok(());
            }
            Expr::Sym { name } if name == "beta" => {
                self.ops.push(Op::Beta);
                return Ok(());
            }
            Expr::Sym { name } => {
                let v = params
                    .get(name)
                    .ok_or_else(|| format!("값이 없는 파라미터 {name}"))?;
                self.push_lit(Lit::Value(*v));
                return Ok(());
            }
            Expr::Add { args } | Expr::Mul { args } => {
                if args.len() < 2 {
                    return Err("add·mul의 인자는 둘 이상이어야 합니다".into());
                }
                for a in args {
                    self.emit(a, params)?;
                }
                self.ops.push(match expr {
                    Expr::Add { .. } => Op::Add(args.len()),
                    _ => Op::Mul(args.len()),
                });
                return Ok(());
            }
            Expr::Pow { args } => {
                let [base, exp] = args.as_slice() else {
                    return Err("pow의 인자는 둘이어야 합니다".into());
                };
                self.emit(base, params)?;
                match small_integer(exp) {
                    Some(n) => self.ops.push(Op::PowI(n)),
                    None => {
                        self.emit(exp, params)?;
                        self.ops.push(Op::Pow);
                    }
                }
                return Ok(());
            }
            Expr::Exp { args } => (unary(args)?, Unary::Exp),
            Expr::Log { args } => (unary(args)?, Unary::Log),
            Expr::Sinh { args } => (unary(args)?, Unary::Sinh),
            Expr::Cosh { args } => (unary(args)?, Unary::Cosh),
            Expr::Tanh { args } => (unary(args)?, Unary::Tanh),
            Expr::Loggamma { args } => (unary(args)?, Unary::LogGamma),
            Expr::Gamma { args } => (unary(args)?, Unary::Gamma),
        };
        self.emit(arg, params)?;
        self.ops.push(Op::Unary(op));
        Ok(())
    }

    /// β에서의 값. f64로 먼저 계산하고, 필요하면 임의 정밀도로 다시 계산한다.
    pub fn eval(&self, t: f64, big: &mut Big) -> f64 {
        let mut f = F64::default();
        let beta = f.constant(1.0 / t);
        let v = run(&mut f, self, &self.lits_f64, &beta);
        if v.x.is_finite() && !v.tiny && !f.risky {
            return v.x;
        }
        let lits: Vec<BigFloat> = self.lits.iter().map(|l| big.lit(l)).collect();
        let one = big.constant(1.0);
        let t = big.constant(t);
        let beta = big.div(&one, &t);
        let v = run(big, self, &lits, &beta);
        big.to_f64(&v)
    }
}

/// 지수가 작은 정수 상수(`num`, q = 1)이면 그 값. 거듭제곱을 곱셈으로 계산해 음수 밑도 다룬다.
fn small_integer(expr: &Expr) -> Option<i32> {
    match expr {
        Expr::Num { p, q } if q == "1" => p.parse::<i32>().ok().filter(|n| n.abs() <= 64),
        _ => None,
    }
}

// ---------------------------------------------------------------- 산술

/// f64와 임의 정밀도가 같은 평가기(`run`)·감마 함수를 쓰도록 묶은 산술.
trait Arith {
    type V: Clone;
    fn lit(&mut self, lit: &Lit) -> Self::V;
    fn constant(&mut self, x: f64) -> Self::V;
    fn to_f64(&mut self, a: &Self::V) -> f64;
    fn add(&mut self, a: &Self::V, b: &Self::V) -> Self::V;
    fn sub(&mut self, a: &Self::V, b: &Self::V) -> Self::V;
    fn mul(&mut self, a: &Self::V, b: &Self::V) -> Self::V;
    fn div(&mut self, a: &Self::V, b: &Self::V) -> Self::V;
    fn pow(&mut self, a: &Self::V, b: &Self::V) -> Self::V;
    fn powi(&mut self, a: &Self::V, n: i32) -> Self::V;
    fn exp(&mut self, a: &Self::V) -> Self::V;
    fn ln(&mut self, a: &Self::V) -> Self::V;
    fn sinh(&mut self, a: &Self::V) -> Self::V;
    fn cosh(&mut self, a: &Self::V) -> Self::V;
    fn tanh(&mut self, a: &Self::V) -> Self::V;
}

/// f64 값과 "인자가 −700보다 작은 지수 함수에서 사라진 값에서 왔다" 표시.
#[derive(Debug, Clone, Copy)]
struct Fv {
    x: f64,
    tiny: bool,
}

/// f64 산술. 다음이면 `risky`를 켜고, 그 점은 임의 정밀도로 다시 계산한다.
/// - 중간값이 유한하지 않다.
/// - 지수 함수 인자가 +700을 넘는다(`sinh`·`cosh`는 절댓값).
/// - 인자가 −700보다 작아 사라진 값(`tiny`)이 곱·나눗셈·함수를 거쳐 결과까지 남는다. 덧셈에서 정상
///   값에 흡수되면(저온에서 높은 준위의 볼츠만 인자) 결과에 영향이 없으므로 그대로 둔다.
#[derive(Default)]
struct F64 {
    risky: bool,
}

impl F64 {
    fn v(&mut self, x: f64, tiny: bool) -> Fv {
        if !x.is_finite() {
            self.risky = true;
        }
        Fv { x, tiny }
    }

    fn sum(&mut self, x: f64, a: &Fv, b: &Fv) -> Fv {
        // 한쪽이라도 정상 값이면 사라진 값은 흡수된다. 결과가 0이면 흡수할 값이 없었던 것이다.
        let tiny = (a.tiny && b.tiny) || ((a.tiny || b.tiny) && x == 0.0);
        self.v(x, tiny)
    }

    fn hyperbolic(&mut self, a: &Fv, f: fn(f64) -> f64) -> Fv {
        if a.x.abs() > EXP_LIMIT {
            self.risky = true;
        }
        self.v(f(a.x), a.tiny)
    }
}

impl Arith for F64 {
    type V = Fv;

    fn lit(&mut self, lit: &Lit) -> Fv {
        let x = match lit {
            Lit::Rational(p, q) => {
                p.parse::<f64>().unwrap_or(f64::NAN) / q.parse::<f64>().unwrap_or(f64::NAN)
            }
            Lit::Decimal(v) => v.parse().unwrap_or(f64::NAN),
            Lit::Pi => std::f64::consts::PI,
            Lit::E => std::f64::consts::E,
            Lit::Value(v) => *v,
        };
        Fv { x, tiny: false }
    }
    fn constant(&mut self, x: f64) -> Fv {
        Fv { x, tiny: false }
    }
    fn to_f64(&mut self, a: &Fv) -> f64 {
        a.x
    }
    fn add(&mut self, a: &Fv, b: &Fv) -> Fv {
        self.sum(a.x + b.x, a, b)
    }
    fn sub(&mut self, a: &Fv, b: &Fv) -> Fv {
        self.sum(a.x - b.x, a, b)
    }
    fn mul(&mut self, a: &Fv, b: &Fv) -> Fv {
        self.v(a.x * b.x, a.tiny || b.tiny)
    }
    fn div(&mut self, a: &Fv, b: &Fv) -> Fv {
        self.v(a.x / b.x, a.tiny || b.tiny)
    }
    fn pow(&mut self, a: &Fv, b: &Fv) -> Fv {
        self.v(a.x.powf(b.x), a.tiny || b.tiny)
    }
    fn powi(&mut self, a: &Fv, n: i32) -> Fv {
        self.v(a.x.powi(n), a.tiny)
    }
    fn exp(&mut self, a: &Fv) -> Fv {
        if a.x > EXP_LIMIT {
            self.risky = true;
        }
        self.v(a.x.exp(), a.tiny || a.x < -EXP_LIMIT)
    }
    fn ln(&mut self, a: &Fv) -> Fv {
        self.v(a.x.ln(), a.tiny)
    }
    fn sinh(&mut self, a: &Fv) -> Fv {
        self.hyperbolic(a, f64::sinh)
    }
    fn cosh(&mut self, a: &Fv) -> Fv {
        self.hyperbolic(a, f64::cosh)
    }
    fn tanh(&mut self, a: &Fv) -> Fv {
        self.v(a.x.tanh(), a.tiny)
    }
}

/// 임의 정밀도 산술(astro-float). 상수 캐시(`Consts`)를 재사용하므로 한 계산 안에서 하나만 만든다.
pub struct Big {
    p: usize,
    rm: RoundingMode,
    cc: Consts,
}

impl Big {
    pub fn new() -> Self {
        Self {
            p: BIG_PREC,
            rm: RoundingMode::ToEven,
            cc: Consts::new().expect("astro-float 상수 캐시"),
        }
    }

    fn parse(&mut self, s: &str) -> BigFloat {
        BigFloat::parse(s, Radix::Dec, self.p, self.rm, &mut self.cc)
    }
}

impl Default for Big {
    fn default() -> Self {
        Self::new()
    }
}

impl Arith for Big {
    type V = BigFloat;

    fn lit(&mut self, lit: &Lit) -> BigFloat {
        match lit {
            Lit::Rational(p, q) => {
                let (p, q) = (self.parse(p), self.parse(q));
                p.div(&q, self.p, self.rm)
            }
            Lit::Decimal(v) => self.parse(v),
            Lit::Pi => self.cc.pi(self.p, self.rm),
            Lit::E => self.cc.e(self.p, self.rm),
            Lit::Value(v) => BigFloat::from_f64(*v, self.p),
        }
    }
    fn constant(&mut self, x: f64) -> BigFloat {
        BigFloat::from_f64(x, self.p)
    }
    fn to_f64(&mut self, a: &BigFloat) -> f64 {
        if a.is_nan() {
            return f64::NAN;
        }
        if a.is_inf() {
            return if a.is_inf_pos() {
                f64::INFINITY
            } else {
                f64::NEG_INFINITY
            };
        }
        if a.is_zero() {
            return 0.0;
        }
        // astro-float에는 f64 변환이 없어 10진 문자열을 거친다(f64 범위를 넘으면 ±inf·0).
        a.format(Radix::Dec, self.rm, &mut self.cc)
            .ok()
            .and_then(|s| s.parse().ok())
            .unwrap_or(f64::NAN)
    }
    fn add(&mut self, a: &BigFloat, b: &BigFloat) -> BigFloat {
        a.add(b, self.p, self.rm)
    }
    fn sub(&mut self, a: &BigFloat, b: &BigFloat) -> BigFloat {
        a.sub(b, self.p, self.rm)
    }
    fn mul(&mut self, a: &BigFloat, b: &BigFloat) -> BigFloat {
        a.mul(b, self.p, self.rm)
    }
    fn div(&mut self, a: &BigFloat, b: &BigFloat) -> BigFloat {
        a.div(b, self.p, self.rm)
    }
    fn pow(&mut self, a: &BigFloat, b: &BigFloat) -> BigFloat {
        a.pow(b, self.p, self.rm, &mut self.cc)
    }
    fn powi(&mut self, a: &BigFloat, n: i32) -> BigFloat {
        let v = a.powi(n.unsigned_abs() as usize, self.p, self.rm);
        if n < 0 {
            v.reciprocal(self.p, self.rm)
        } else {
            v
        }
    }
    fn exp(&mut self, a: &BigFloat) -> BigFloat {
        a.exp(self.p, self.rm, &mut self.cc)
    }
    fn ln(&mut self, a: &BigFloat) -> BigFloat {
        a.ln(self.p, self.rm, &mut self.cc)
    }
    fn sinh(&mut self, a: &BigFloat) -> BigFloat {
        a.sinh(self.p, self.rm, &mut self.cc)
    }
    fn cosh(&mut self, a: &BigFloat) -> BigFloat {
        a.cosh(self.p, self.rm, &mut self.cc)
    }
    fn tanh(&mut self, a: &BigFloat) -> BigFloat {
        a.tanh(self.p, self.rm, &mut self.cc)
    }
}

fn run<A: Arith>(a: &mut A, prog: &Program, lits: &[A::V], beta: &A::V) -> A::V {
    let mut st: Vec<A::V> = Vec::with_capacity(16);
    for op in &prog.ops {
        let v = match *op {
            Op::Lit(i) => lits[i].clone(),
            Op::Beta => beta.clone(),
            Op::Add(n) | Op::Mul(n) => {
                let start = st.len() - n;
                let mut acc = st[start].clone();
                for v in &st[start + 1..] {
                    acc = match op {
                        Op::Add(_) => a.add(&acc, v),
                        _ => a.mul(&acc, v),
                    };
                }
                st.truncate(start);
                acc
            }
            Op::Pow => {
                let e = st.pop().expect("스택");
                let b = st.pop().expect("스택");
                a.pow(&b, &e)
            }
            Op::PowI(n) => {
                let b = st.pop().expect("스택");
                a.powi(&b, n)
            }
            Op::Unary(u) => {
                let x = st.pop().expect("스택");
                match u {
                    Unary::Exp => a.exp(&x),
                    Unary::Log => a.ln(&x),
                    Unary::Sinh => a.sinh(&x),
                    Unary::Cosh => a.cosh(&x),
                    Unary::Tanh => a.tanh(&x),
                    Unary::LogGamma => ln_gamma(a, &x),
                    Unary::Gamma => {
                        let l = ln_gamma(a, &x);
                        a.exp(&l)
                    }
                }
            }
        };
        st.push(v);
    }
    st.pop().expect("빈 식")
}

/// B_{2n} / (2n(2n − 1)), n = 1 … 15 (분자, 분모). Stirling 급수의 계수.
const STIRLING: [(f64, f64); 15] = [
    (1.0, 12.0),
    (-1.0, 360.0),
    (1.0, 1260.0),
    (-1.0, 1680.0),
    (1.0, 1188.0),
    (-691.0, 360360.0),
    (1.0, 156.0),
    (-3617.0, 122400.0),
    (43867.0, 244188.0),
    (-174611.0, 125400.0),
    (77683.0, 5796.0),
    (-236364091.0, 1506960.0),
    (657931.0, 300.0),
    (-3392780147.0, 93960.0),
    (1723168255201.0, 2492028.0),
];
/// Stirling 급수를 쓰기 전에 인자를 이 값 이상으로 올린다(Γ(x) = Γ(x + k) / (x(x+1)…(x+k−1))).
const STIRLING_FROM: f64 = 30.0;

/// ln Γ(x), x > 0. 양수가 아니면 NaN(compute는 입자 수 같은 양수 인자에만 감마 함수를 쓴다).
fn ln_gamma<A: Arith>(a: &mut A, x: &A::V) -> A::V {
    let xf = a.to_f64(x);
    if xf.is_nan() || xf <= 0.0 {
        return a.constant(f64::NAN);
    }
    let one = a.constant(1.0);
    let half = a.constant(0.5);
    let mut x = x.clone();
    let mut shift = None;
    if xf < STIRLING_FROM {
        let mut prod = one.clone();
        for _ in 0..(STIRLING_FROM - xf).ceil() as usize {
            prod = a.mul(&prod, &x);
            x = a.add(&x, &one);
        }
        shift = Some(prod);
    }
    // (x − ½) ln x − x + ½ ln 2π + Σ c_n / x^{2n−1}
    let ln_x = a.ln(&x);
    let x_half = a.sub(&x, &half);
    let mut s = a.mul(&x_half, &ln_x);
    s = a.sub(&s, &x);
    let pi = a.lit(&Lit::Pi);
    let two = a.constant(2.0);
    let two_pi = a.mul(&two, &pi);
    let ln_two_pi = a.ln(&two_pi);
    let c = a.mul(&half, &ln_two_pi);
    s = a.add(&s, &c);
    let inv = a.div(&one, &x);
    let inv2 = a.mul(&inv, &inv);
    let mut pw = inv;
    for (num, den) in STIRLING {
        let (num, den) = (a.constant(num), a.constant(den));
        let coef = a.div(&num, &den);
        let term = a.mul(&coef, &pw);
        s = a.add(&s, &term);
        pw = a.mul(&pw, &inv2);
    }
    match shift {
        Some(prod) => {
            let l = a.ln(&prod);
            a.sub(&s, &l)
        }
        None => s,
    }
}

// ---------------------------------------------------------------- 열역학량

/// compute 응답의 `trees`를 컴파일한 것.
pub struct Thermo {
    ln_z: Program,
    exprs: [Program; 4],
}

pub type Point = [f64; 4];

impl Thermo {
    /// `trees`(`{ln_z, f, u, s, cv}`)와 요청의 `parameters`(값이 숫자인 것만)로 컴파일한다.
    pub fn compile(trees: &Value, parameters: &Value) -> Result<Self, String> {
        let params: HashMap<String, f64> = parameters
            .as_object()
            .map(|m| {
                m.iter()
                    .filter_map(|(k, v)| v.as_f64().map(|x| (k.clone(), x)))
                    .collect()
            })
            .unwrap_or_default();
        let one = |key: &str| -> Result<Program, String> {
            let tree = trees.get(key).ok_or_else(|| format!("trees.{key} 없음"))?;
            let expr: Expr =
                serde_json::from_value(tree.clone()).map_err(|e| format!("trees.{key}: {e}"))?;
            Program::compile(&expr, &params)
        };
        Ok(Self {
            ln_z: one("ln_z")?,
            exprs: [one("f")?, one("u")?, one("s")?, one("cv")?],
        })
    }

    /// 온도 t에서 F·U·S·Cv. Z가 양수가 아니거나 값이 유한하지 않으면 오류.
    pub fn point(&self, t: f64, big: &mut Big) -> Result<Point, String> {
        if !self.ln_z.eval(t, big).is_finite() {
            return Err(format!("T = {t}에서 Z가 양수가 아닙니다"));
        }
        let mut out = [0.0; 4];
        for (i, prog) in self.exprs.iter().enumerate() {
            let v = prog.eval(t, big);
            if !v.is_finite() {
                return Err(format!("T = {t}에서 {}가 유한하지 않습니다", KEYS[i]));
            }
            out[i] = if v == 0.0 { 0.0 } else { v };
        }
        Ok(out)
    }

    /// compute와 같은 격자(`min + (max − min)·i/(points − 1)`)의 곡선.
    pub fn curves(&self, min: f64, max: f64, points: usize) -> Result<Curves, String> {
        let mut big = Big::new();
        let mut c = Curves::default();
        for i in 0..points {
            let t = min + (max - min) * i as f64 / (points - 1) as f64;
            let p = self.point(t, &mut big)?;
            c.temperature.push(t);
            for (k, v) in p.into_iter().enumerate() {
                c.values[k].push(v);
            }
        }
        Ok(c)
    }
}

#[derive(Default, Debug)]
pub struct Curves {
    pub temperature: Vec<f64>,
    /// F·U·S·Cv 순서(`KEYS`).
    pub values: [Vec<f64>; 4],
}

/// compute의 `/internal/v1/derivations` 응답에서 곡선·현재 온도 값(입자당 값 포함)을 Rust 계산으로
/// 바꾼다. `trees`가 없거나 평가에 실패하면 응답을 건드리지 않고 오류를 돌려준다.
pub fn apply(
    response: &mut Map<String, Value>,
    parameters: &Value,
    temperature: f64,
) -> Result<(), String> {
    let trees = response
        .get("trees")
        .filter(|v| !v.is_null())
        .ok_or("trees 없음")?;
    let thermo = Thermo::compile(trees, parameters)?;
    let range = &response["temperature_range"];
    let (min, max, points) = match (
        range["min"].as_f64(),
        range["max"].as_f64(),
        range["points"].as_u64(),
    ) {
        (Some(a), Some(b), Some(n)) if n >= 2 => (a, b, n as usize),
        _ => return Err("temperature_range 형식".into()),
    };
    let curves = thermo.curves(min, max, points)?;
    let values = thermo.point(temperature, &mut Big::new())?;

    let count = match response["recognition"]["type"].as_str() {
        Some("C") => response["recognition"]["inferred"]["particle_count"].as_f64(),
        _ => None,
    }
    .filter(|n| *n != 0.0);
    let thermodynamics = response
        .get_mut("thermodynamics")
        .and_then(Value::as_object_mut)
        .ok_or("thermodynamics 없음")?;
    for (i, key) in KEYS.iter().enumerate() {
        let Some(entry) = thermodynamics.get_mut(*key).and_then(Value::as_object_mut) else {
            return Err(format!("thermodynamics.{key} 없음"));
        };
        entry.insert("value".into(), values[i].into());
        if let Some(n) = count {
            entry.insert("per_particle".into(), (values[i] / n).into());
        }
    }
    let mut out = response
        .get("curves")
        .and_then(Value::as_object)
        .cloned()
        .unwrap_or_default();
    out.insert("temperature".into(), curves.temperature.into());
    for (key, values) in KEYS.iter().zip(curves.values) {
        out.insert((*key).into(), values.into());
    }
    response.insert("curves".into(), Value::Object(out));
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn eval(tree: Value, beta: f64) -> f64 {
        let expr: Expr = serde_json::from_value(tree).unwrap();
        let prog = Program::compile(&expr, &HashMap::new()).unwrap();
        prog.eval(1.0 / beta, &mut Big::new())
    }

    fn rel(a: f64, b: f64) -> f64 {
        ((a - b) / b).abs()
    }

    fn lg(x: f64) -> f64 {
        let mut f = F64::default();
        let x = f.constant(x);
        ln_gamma(&mut f, &x).x
    }

    #[test]
    fn ln_gamma_matches_known_values() {
        // ln Γ(1)은 ln Γ(31) − ln(30!) ≈ 74.66 − 74.66이라 절대 오차가 1 ulp(1.4e−14) 남는다.
        assert!(lg(1.0).abs() < 1e-13);
        let ln_50: f64 = (1..=50).map(|k| (k as f64).ln()).sum();
        assert!(rel(lg(51.0), ln_50) < 1e-14);
        assert!((lg(0.5) - 0.5 * std::f64::consts::PI.ln()).abs() < 1e-13);
        let mut b = Big::new();
        let x = b.constant(51.0);
        let v = ln_gamma(&mut b, &x);
        assert!(rel(b.to_f64(&v), ln_50) < 1e-15);
        // 아주 큰 인자(입자 수 6×10²³)도 유한하다.
        assert!(lg(6.022e23).is_finite());
    }

    fn exp_num(n: i64) -> Value {
        json!({"op": "exp", "args": [{"op": "num", "p": n.to_string(), "q": "1"}]})
    }

    #[test]
    fn vanished_term_in_sum_stays_f64() {
        // 1 + e^{−800}: 사라진 항이 덧셈에서 흡수되므로 f64 결과(1)를 그대로 쓴다.
        let expr: Expr = serde_json::from_value(json!({"op": "add", "args": [
            {"op": "num", "p": "1", "q": "1"}, exp_num(-800)]}))
        .unwrap();
        let prog = Program::compile(&expr, &HashMap::new()).unwrap();
        let mut f = F64::default();
        let beta = f.constant(1.0);
        let v = run(&mut f, &prog, &prog.lits_f64, &beta);
        assert!(!v.tiny && !f.risky);
        assert_eq!(v.x, 1.0);
    }

    #[test]
    fn falls_back_to_big_when_exp_overflows() {
        // e^{1000β} / (e^{1000β} + 1)² at β = 1: f64로는 inf/inf.
        let e = json!({"op": "exp", "args": [{"op": "mul", "args": [
            {"op": "num", "p": "1000", "q": "1"}, {"op": "sym", "name": "beta"}]}]});
        let tree = json!({"op": "mul", "args": [e.clone(), {"op": "pow", "args": [
            {"op": "add", "args": [e, {"op": "num", "p": "1", "q": "1"}]},
            {"op": "num", "p": "-2", "q": "1"}]}]});
        let v = eval(tree, 1.0);
        let expected = (-1000.0f64).exp(); // ≈ e^{−1000}, f64 범위 밖이라 0으로 읽힌다
        assert_eq!(v, expected);
        // 사라진 값이 곱으로 결과에 남으면 다시 계산한다: e^{−750}·e^{690} = e^{−60}
        let tree = json!({"op": "mul", "args": [exp_num(-750), exp_num(690)]});
        assert!(rel(eval(tree, 1.0), (-60.0f64).exp()) < 1e-15);
    }

    #[test]
    fn negative_base_integer_power() {
        let tree = json!({"op": "pow", "args": [{"op": "num", "p": "-2", "q": "1"},
            {"op": "num", "p": "3", "q": "1"}]});
        assert_eq!(eval(tree, 1.0), -8.0);
    }

    #[test]
    fn missing_parameter_is_error() {
        let expr: Expr = serde_json::from_value(json!({"op": "sym", "name": "J"})).unwrap();
        assert!(Program::compile(&expr, &HashMap::new()).is_err());
    }
}
