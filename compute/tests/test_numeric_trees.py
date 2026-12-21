"""compute 응답의 `trees`(Rust numeric 모듈 입력).

스키마를 지키고, 파라미터를 넣어 평가하면 골든과 같아야 한다."""

import json
import math
from pathlib import Path

import mpmath
import pytest
import sympy as sp
from jsonschema import Draft202012Validator

from app import engine, exprtree

ROOT = Path(__file__).resolve().parents[2]
VALIDATOR = Draft202012Validator(json.loads((ROOT / "schema" / "expr.schema.json").read_text()))
GOLDEN = sorted((Path(__file__).resolve().parent / "golden").glob("*.json"))


@pytest.mark.parametrize("path", GOLDEN, ids=[p.stem for p in GOLDEN])
def test_trees_match_golden(path: Path) -> None:
    golden = json.loads(path.read_text())
    inp = golden["input"]
    result = engine.derive(inp["latex"], inp["variable"], inp["params"], inp["temperature"], None)
    trees = result["trees"]
    assert set(trees) == {"ln_z", "f", "u", "s", "cv"}

    subs = {sp.Symbol(k): v for k, v in inp["params"].items()}
    b = mpmath.mpf(1) / mpmath.mpf(inp["temperature"])
    for key, tree in trees.items():
        VALIDATOR.validate(tree)
        expr = engine.numeric_subs(exprtree.from_tree(tree), subs)
        value = complex(sp.lambdify(engine.BETA, expr, modules="mpmath")(b))
        if key == "ln_z":
            assert math.isfinite(value.real)
            continue
        assert math.isclose(value.real, golden["values"][key], rel_tol=1e-12), key


def test_trees_none_when_not_representable() -> None:
    # 허수 단위는 식 트리 스키마에 없다.
    assert engine.numeric_trees({"f": sp.I * engine.BETA}) is None
