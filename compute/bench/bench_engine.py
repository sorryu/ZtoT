"""엔진 단계별 벤치마크. `engine.derive()`와 같은 순서로 단계를 나눠 `time.perf_counter`로 잰다.

실행(compute 폴더에서): `.venv/bin/python -m bench.bench_engine [반복 횟수, 기본 5]`
각 예제를 반복 횟수만큼 돌려 단계별 중앙값(초)을 표로 출력한다. 매 회 SymPy 캐시를 비운다.
"""

import statistics
import sys
import time

import mpmath
import sympy as sp
from sympy.core.cache import clear_cache

from app import engine, models
from bench.examples import EXAMPLES

STAGES = ["parse", "integrals", "sums", "diff", "recognize", "curves", "display", "total"]


def run_once(ex: dict) -> dict[str, float]:
    # SymPy 캐시가 남으면 2회차부터 정리가 빨라져 실제 요청보다 낙관적으로 나온다.
    clear_cache()
    times: dict[str, float] = {}
    clock = time.perf_counter
    start = clock()

    t0 = clock()
    parsed = engine.parse(ex["latex"], ex["variable"], ex["params"])
    subs = engine._param_subs(ex["params"], parsed["parameters"])
    times["parse"] = clock() - t0

    t0 = clock()
    z = engine._close_integrals(engine._to_beta(parsed["expr"], parsed["temp_name"]))
    times["integrals"] = clock() - t0

    t0 = clock()
    z_closed = engine._close_sums(z)
    times["sums"] = clock() - t0

    t0 = clock()
    beta = engine.BETA
    ln_z = sp.expand_log(sp.log(z_closed), force=True)
    u = -sp.diff(ln_z, beta)
    f = -ln_z / beta
    s = beta * (u - f)
    cv = -(beta**2) * sp.diff(u, beta)
    times["diff"] = clock() - t0

    t0 = clock()
    recognition, _, gap = engine.recognize(z, subs, None)
    models.infer(z, subs, recognition)
    times["recognize"] = clock() - t0

    t0 = clock()
    exprs = {"f": f, "u": u, "s": s, "cv": cv}
    funcs = {
        k: sp.lambdify(beta, engine.numeric_subs(v, subs), modules="mpmath")
        for k, v in exprs.items()
    }
    scale = gap if gap else 1.0
    lo, hi, count = 0.1 * scale, 5.0 * scale, 200
    for i in range(count):
        b = mpmath.mpf(1) / mpmath.mpf(lo + (hi - lo) * i / (count - 1))
        for fn in funcs.values():
            fn(b)
    times["curves"] = clock() - t0

    t0 = clock()
    engine._display_forms(ln_z, u, cv)
    times["display"] = clock() - t0

    times["total"] = clock() - start
    return times


def main(repeat: int) -> None:
    header = ["example"] + STAGES
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for ex in EXAMPLES:
        runs = [run_once(ex) for _ in range(repeat)]
        medians = [statistics.median(r[stage] for r in runs) for stage in STAGES]
        print("| " + " | ".join([ex["id"]] + [f"{m:.4f}" for m in medians]) + " |")
    print(f"\n단위: 초, {repeat}회 중앙값")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 5)
