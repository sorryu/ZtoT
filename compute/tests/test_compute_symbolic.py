"""`SYMBOLIC_URL` 설정 시 `engine.derive`가 Haskell symbolic 경로로 계산하는지와,
실패하면 SymPy 경로로 돌아가는지.

symbolic이 필요한 테스트는 서비스가 없으면 건너뛴다
(주소는 `SYMBOLIC_URL`, 기본 `http://127.0.0.1:8002`).
"""

import json
import logging
import math
import os
from pathlib import Path

import httpx
import pytest

from app import conjugates, engine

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


UP = _symbolic_up()
if os.environ.get("SYMBOLIC_REQUIRED") == "1" and not UP:
    raise RuntimeError(f"SYMBOLIC_REQUIRED=1인데 symbolic 서비스가 없음 ({URL})")
needs_symbolic = pytest.mark.skipif(not UP, reason=f"symbolic 서비스가 없음 ({URL})")


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL)


def _run(inp: dict) -> dict:
    return engine.derive(inp["latex"], inp["variable"], inp["params"], inp["temperature"], None)


@needs_symbolic
@pytest.mark.parametrize("path", CASES, ids=[p.stem for p in CASES])
def test_symbolic_path_matches_golden(path: Path, monkeypatch, caplog) -> None:
    monkeypatch.setenv("SYMBOLIC_URL", URL)
    golden = json.loads(path.read_text())
    with caplog.at_level(logging.INFO, logger="ztot.compute.symbolic"):
        result = _run(golden["input"])
    assert "symbolic 경로로 계산" in caplog.text

    for key, expected in golden["values"].items():
        actual = result["thermodynamics"][key]["value"]
        assert _close(actual, expected), f"{key}: {actual} != {expected}"
    for key, expected in golden["curves"].items():
        bad = [
            i for i, (a, e) in enumerate(zip(result["curves"][key], expected)) if not _close(a, e)
        ]
        assert not bad, f"{key}: {len(bad)}개 점 불일치, 첫 점 {bad[0]}"


@needs_symbolic
def test_symbolic_path_uses_haskell_latex_and_t(monkeypatch) -> None:
    monkeypatch.setenv("SYMBOLIC_URL", URL)
    result = engine.derive(r"1 + e^{-\epsilon/T}", "T", {"epsilon": 1.0}, 1.0, None)
    assert result["thermodynamics"]["u"]["expression_latex"] == (
        r"\frac{\epsilon}{e^{\frac{\epsilon}{T}} + 1}"
    )


@needs_symbolic
def test_conjugates_use_haskell_with_factorial_and_temperature_t(monkeypatch) -> None:
    latex = r"\frac{V^N T^{3N/2}}{N!}"
    params = {"V": 12, "N": 6.022e23}
    monkeypatch.delenv("SYMBOLIC_URL", raising=False)
    fallback = engine.derive(latex, "T", params, 2, None)
    monkeypatch.setenv("SYMBOLIC_URL", URL)

    def unexpected_fallback(*args, **kwargs):
        pytest.fail("공액량 계산이 Haskell symbolic을 사용하지 않았습니다.")

    monkeypatch.setattr(conjugates, "_sympy_equations", unexpected_fallback)
    actual = engine.derive(latex, "T", params, 2, None)
    for item, expected in zip(actual["conjugates"], fallback["conjugates"], strict=True):
        assert item["parameter"] == expected["parameter"]
        assert _close(item["value"], expected["value"])
        assert r"\beta" not in item["expression_latex"]
    assert r"\psi" in next(
        item["expression_latex"]
        for item in actual["conjugates"]
        if item["role"] == "chemical_potential"
    )
    assert actual["curves"]["p"] == pytest.approx(fallback["curves"]["p"], rel=REL_TOL)
    for key, expected in fallback["derived"].items():
        assert _close(actual["derived"][key]["value"], expected["value"])


def test_unreachable_symbolic_falls_back_to_sympy(monkeypatch, caplog) -> None:
    golden = json.loads((GOLDEN_DIR / "two-level.json").read_text())
    monkeypatch.delenv("SYMBOLIC_URL", raising=False)
    expected = _run(golden["input"])

    # 포트 9(discard)에는 보통 아무것도 없다. 연결 거부 → SymPy 경로.
    monkeypatch.setenv("SYMBOLIC_URL", "http://127.0.0.1:9")
    with caplog.at_level(logging.WARNING, logger="ztot.compute.symbolic"):
        result = _run(golden["input"])
    assert "SymPy 경로로 계산" in caplog.text
    assert result["thermodynamics"] == expected["thermodynamics"]
    assert result["curves"] == expected["curves"]


def test_without_symbolic_url_no_call(monkeypatch) -> None:
    monkeypatch.delenv("SYMBOLIC_URL", raising=False)

    def boom(*args, **kwargs):
        raise AssertionError("SYMBOLIC_URL이 없으면 호출하지 않아야 한다")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    golden = json.loads((GOLDEN_DIR / "two-level.json").read_text())
    assert _run(golden["input"])["thermodynamics"]["u"]["method"] == "symbolic"
