"""Rust numeric 모듈(`backend/src/numeric.rs`) 테스트용 고정 데이터를 만든다.

예제 7개마다 compute 응답의 식 트리(`trees`)·온도 범위와 골든(`tests/golden/`)의 값·곡선을
한 파일로 묶어 `backend/tests/fixtures/numeric/`에 쓴다.

    cd compute && python -m bench.make_numeric_fixtures

`--levels PATH`를 주면 준위 1,000개(D1 규모) 예제도 만든다. 골든 대신 지금 mpmath 경로의 곡선과
그 곡선 계산 시간(`mpmath_curve_seconds`)을 넣는다. 파일이 커서(약 3 MB) 레포에는 넣지 않고,
Rust와의 시간 비교에만 쓴다(`cargo test --release -- --ignored levels_bench`, 경로는
환경 변수 `NUMERIC_LEVELS_FIXTURE`).
"""

import argparse
import json
import time
from pathlib import Path

import mpmath
import sympy as sp

from app import engine
from bench.examples import EXAMPLES

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "compute" / "tests" / "golden"
OUT = ROOT / "backend" / "tests" / "fixtures" / "numeric"
KEYS = ("f", "u", "s", "cv")

LEVELS = 1000


def _fixture(inp: dict, result: dict, values: dict, curves: dict) -> dict:
    return {
        "input": inp,
        "trees": result["trees"],
        "temperature_range": result["temperature_range"],
        "values": values,
        "curves": curves,
    }


def _mpmath_curve_seconds(result: dict, params: dict) -> float:
    """`engine.derive`의 곡선 단계(대입 → lambdify → 격자 평가)만 다시 재 본다."""
    from app import exprtree

    exprs = {k: exprtree.from_tree(result["trees"][k]) for k in KEYS}
    subs = {sp.Symbol(k): v for k, v in params.items()}
    start = time.perf_counter()
    funcs = {
        k: sp.lambdify(engine.BETA, engine.numeric_subs(v, subs), modules="mpmath")
        for k, v in exprs.items()
    }
    for t in result["curves"]["temperature"]:
        b = mpmath.mpf(1) / mpmath.mpf(t)
        for fn in funcs.values():
            float(fn(b))
    return time.perf_counter() - start


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--levels", type=Path, help="준위 1,000개 예제를 쓸 경로")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    for ex in EXAMPLES:
        golden = json.loads((GOLDEN / f"{ex['id']}.json").read_text())
        inp = golden["input"]
        result = engine.derive(
            inp["latex"], inp["variable"], inp["params"], inp["temperature"], None
        )
        data = _fixture(inp, result, golden["values"], golden["curves"])
        (OUT / f"{ex['id']}.json").write_text(json.dumps(data, indent=1) + "\n")
        print(ex["id"])

    if args.levels:
        # E_k = k·ε, g_k = k + 1 (k = 0 … 999). 유한 합이라 compute가 1,000항으로 펼친다.
        inp = {
            "latex": rf"\sum_{{k=0}}^{{{LEVELS - 1}}} (k+1) e^{{-\beta k \epsilon}}",
            "variable": "beta",
            "params": {"epsilon": 1.0},
            "temperature": 1.0,
        }
        start = time.perf_counter()
        result = engine.derive(
            inp["latex"], inp["variable"], inp["params"], inp["temperature"], None
        )
        total = time.perf_counter() - start
        values = {k: result["thermodynamics"][k]["value"] for k in KEYS}
        data = _fixture(inp, result, values, result["curves"])
        data["python_derive_seconds"] = total
        data["mpmath_curve_seconds"] = _mpmath_curve_seconds(result, inp["params"])
        args.levels.write_text(json.dumps(data) + "\n")
        print(
            "levels-1000",
            f"derive {total:.2f}s, mpmath 곡선 {data['mpmath_curve_seconds']:.2f}s",
        )


if __name__ == "__main__":
    main()
