"""골든 대조: 현재 엔진의 값·곡선이 `tests/golden/`에 저장한 기준과 상대 1e-12 안에서 같은지.

엔진 경로(Haskell 기호 연산, Rust 수치 평가 등)를 바꾸는 PR은 이 테스트를 통과해야 한다.
골든은 `bench/make_golden.py`로 만든다.
"""

import json
import math
from pathlib import Path

import pytest

from app import engine

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"
REL_TOL = 1e-12
ABS_TOL = 1e-300  # 0에 가까운 값(저온 Cv 등)에서 상대 오차가 무의미해지는 것만 막는다

CASES = sorted(GOLDEN_DIR.glob("*.json"))


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL)


def test_golden_files_exist():
    assert len(CASES) >= 7


@pytest.mark.parametrize("path", CASES, ids=[p.stem for p in CASES])
def test_matches_golden(path: Path):
    golden = json.loads(path.read_text())
    inp = golden["input"]
    result = engine.derive(inp["latex"], inp["variable"], inp["params"], inp["temperature"], None)

    for key, expected in golden["values"].items():
        actual = result["thermodynamics"][key]["value"]
        assert _close(actual, expected), f"{key}: {actual} != {expected}"

    for key, expected in golden["curves"].items():
        actual = result["curves"][key]
        assert len(actual) == len(expected), key
        bad = [i for i, (a, e) in enumerate(zip(actual, expected)) if not _close(a, e)]
        assert not bad, f"{key}: {len(bad)}개 점 불일치, 첫 점 {bad[0]}"
