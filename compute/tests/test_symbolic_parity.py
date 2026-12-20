"""Haskell 기호 미분(symbolic `/internal/v1/derive`)과 골든 대조.

골든의 예제마다 compute가 닫은 ln Z를 symbolic에 보내고, 돌아온 F·U·S·Cv 식 트리와
표시용 식 트리(`display`)를 `from_tree` → mpmath로 골든 곡선의 온도 격자에서 평가해
골든 값과 상대 1e-12 안에서 같은지 본다.
symbolic이 떠 있지 않으면 건너뛴다. 주소는 `SYMBOLIC_URL`(기본 `http://127.0.0.1:8002`).
"""

import json
import math
import os
from pathlib import Path

import httpx
import mpmath
import pytest
import sympy as sp

from app import engine, exprtree

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"
CASES = sorted(GOLDEN_DIR.glob("*.json"))
URL = os.environ.get("SYMBOLIC_URL", "http://127.0.0.1:8002").rstrip("/")
REL_TOL = 1e-12
ABS_TOL = 1e-300
KEYS = ("f", "u", "s", "cv")


def _symbolic_up() -> bool:
    try:
        return httpx.get(f"{URL}/internal/health", timeout=1.0).status_code == 200
    except httpx.HTTPError:
        return False


# CI는 `SYMBOLIC_REQUIRED=1`로 실행해, 서비스가 안 떠서 조용히 건너뛰는 일을 막는다.
if os.environ.get("SYMBOLIC_REQUIRED") == "1" and not _symbolic_up():
    raise RuntimeError(f"SYMBOLIC_REQUIRED=1인데 symbolic 서비스가 없음 ({URL})")
pytestmark = pytest.mark.skipif(not _symbolic_up(), reason=f"symbolic 서비스가 없음 ({URL})")


def _ln_z(inp: dict) -> tuple[sp.Expr, dict]:
    """`engine.derive()`와 같은 순서로 닫은 ln Z와 파싱 결과."""
    parsed = engine.parse(inp["latex"], inp["variable"], inp["params"])
    z = engine._close_sums(
        engine._close_integrals(engine._to_beta(parsed["expr"], parsed["temp_name"]))
    )
    return sp.expand_log(sp.log(z), force=True), parsed


@pytest.mark.parametrize("which", ["derived", "display"])
@pytest.mark.parametrize("path", CASES, ids=[p.stem for p in CASES])
def test_haskell_derivatives_match_golden(path: Path, which: str) -> None:
    golden = json.loads(path.read_text())
    inp = golden["input"]
    ln_z, parsed = _ln_z(inp)
    subs = engine._param_subs(inp["params"], parsed["parameters"])

    tree = exprtree.to_tree(exprtree.factorial_to_gamma(ln_z))
    res = httpx.post(f"{URL}/internal/v1/derive", json={"ln_z": tree}, timeout=10.0)
    assert res.status_code == 200, res.text
    body = res.json()
    trees = body if which == "derived" else body["display"]

    funcs = {
        k: sp.lambdify(
            engine.BETA, engine.numeric_subs(exprtree.from_tree(trees[k]), subs), modules="mpmath"
        )
        for k in KEYS
    }

    def at(t: float, key: str) -> float:
        return float(mpmath.re(funcs[key](mpmath.mpf(1) / mpmath.mpf(t))))

    for key in KEYS:
        expected = golden["values"][key]
        actual = at(inp["temperature"], key)
        assert math.isclose(actual, expected, rel_tol=REL_TOL, abs_tol=ABS_TOL), key

    grid = golden["curves"]["temperature"]
    for key in KEYS:
        bad = [
            (t, a, e)
            for t, e in zip(grid, golden["curves"][key])
            if not math.isclose(a := at(t, key), e, rel_tol=REL_TOL, abs_tol=ABS_TOL)
        ]
        assert not bad, f"{key}: {len(bad)}개 점 불일치, 첫 점 {bad[0]}"
