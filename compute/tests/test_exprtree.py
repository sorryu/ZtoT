"""식 트리 변환기(`app/exprtree.py`)와 스키마(`schema/expr.schema.json`)."""

import json
from pathlib import Path

import pytest
import sympy as sp
from hypothesis import assume, given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator

from app import engine, exprtree
from bench.examples import EXAMPLES

SCHEMA = json.loads(
    (Path(__file__).resolve().parents[2] / "schema" / "expr.schema.json").read_text()
)
VALIDATOR = Draft202012Validator(SCHEMA)
B = engine.BETA


def _derived(ex: dict) -> dict[str, sp.Expr]:
    """`engine.derive()`와 같은 순서로 닫은 ln Z와 F·U·S·Cv 식."""
    parsed = engine.parse(ex["latex"], ex["variable"], ex["params"])
    z = engine._close_sums(
        engine._close_integrals(engine._to_beta(parsed["expr"], parsed["temp_name"]))
    )
    ln_z = sp.expand_log(sp.log(z), force=True)
    u = -sp.diff(ln_z, B)
    f = -ln_z / B
    return {"ln_z": ln_z, "f": f, "u": u, "s": B * (u - f), "cv": -(B**2) * sp.diff(u, B)}


def _roundtrip(expr: sp.Expr) -> None:
    tree = exprtree.to_tree(expr)
    VALIDATOR.validate(tree)
    assert exprtree.from_tree(json.loads(json.dumps(tree))) == expr


def test_schema_is_valid() -> None:
    Draft202012Validator.check_schema(SCHEMA)


@pytest.mark.parametrize("ex", EXAMPLES, ids=[e["id"] for e in EXAMPLES])
def test_examples_roundtrip(ex: dict) -> None:
    for expr in _derived(ex).values():
        _roundtrip(exprtree.factorial_to_gamma(expr))


def test_numbers_roundtrip() -> None:
    for expr in [sp.Rational(-3, 2), sp.Integer(10) ** 30, sp.Float("0.025"), sp.Float("0.1", 30)]:
        _roundtrip(expr)
    _roundtrip(sp.pi * B + sp.exp(1))


def test_factorial_becomes_gamma() -> None:
    n = sp.Symbol("N")
    expr = exprtree.factorial_to_gamma(sp.log(sp.factorial(n)) + sp.factorial(n))
    assert expr == sp.loggamma(n + 1) + sp.gamma(n + 1)
    _roundtrip(sp.polygamma(0, n + 1))
    _roundtrip(sp.polygamma(1, n + 1))


@pytest.mark.parametrize(
    "expr",
    [
        sp.Sum(B ** sp.Symbol("n"), (sp.Symbol("n"), 0, 3)),
        sp.factorial(sp.Symbol("N")),
        sp.I * B,
        sp.EulerGamma,
    ],
    ids=["sum", "factorial", "imaginary", "other-constant"],
)
def test_outside_schema_raises(expr: sp.Expr) -> None:
    with pytest.raises(ValueError):
        exprtree.to_tree(expr)


@pytest.mark.parametrize(
    "tree",
    [
        {"op": "sin", "args": [{"op": "sym", "name": "beta"}]},
        {"op": "add", "args": [{"op": "sym", "name": "beta"}]},
        {"op": "num", "p": "1", "q": "0"},
        {"op": "pow", "args": [{"op": "sym", "name": "beta"}] * 3},
    ],
    ids=["unknown-op", "add-one-arg", "zero-denominator", "pow-three-args"],
)
def test_schema_rejects(tree: dict) -> None:
    assert not VALIDATOR.is_valid(tree)


ATOMS = st.one_of(
    st.sampled_from([B, sp.Symbol("a"), sp.Symbol("b"), sp.pi, sp.E]),
    st.fractions(min_value=-5, max_value=5, max_denominator=4)
    .filter(lambda q: q != 0)
    .map(lambda q: sp.Rational(q.numerator, q.denominator)),
)
FUNCS = [sp.exp, sp.log, sp.sinh, sp.cosh, sp.tanh, sp.loggamma, sp.gamma]
EXPRS = st.recursive(
    ATOMS,
    lambda inner: st.one_of(
        st.tuples(inner, inner).map(lambda p: p[0] + p[1]),
        st.tuples(inner, inner).map(lambda p: p[0] * p[1]),
        st.tuples(inner, st.integers(-3, 3)).map(lambda p: p[0] ** p[1]),
        st.tuples(inner, inner).map(lambda p: p[0] ** p[1]),
        st.tuples(st.sampled_from(FUNCS), inner).map(lambda p: p[0](p[1])),
    ),
    max_leaves=12,
)


@settings(max_examples=200, deadline=None)
@given(EXPRS)
def test_random_expressions_roundtrip(expr: sp.Expr) -> None:
    # 0으로 나누기(zoo)·log(음수)(I) 같은 스키마 밖의 결과는 건너뛴다.
    try:
        tree = exprtree.to_tree(expr)
    except ValueError:
        assume(False)
    VALIDATOR.validate(tree)
    assert exprtree.from_tree(tree) == expr
