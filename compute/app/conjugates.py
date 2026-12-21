"""공액량의 역할, 상태량 계산과 응답 형식."""

import math
from collections.abc import Callable
from typing import Literal

import mpmath
import sympy as sp

from . import exprtree, symbolic
from .errors import ApiError

Role = Literal["pressure", "chemical_potential", "magnetization", "tension", "none"]
ROLES = {
    "pressure": ("P", 1),
    "chemical_potential": (r"\mu", -1),
    "magnetization": ("M", 1),
    "tension": (r"\tau", -1),
}
DEFAULT_ROLES = {"V": "pressure", "N": "chemical_potential", "B": "magnetization", "L": "tension"}
DERIVED_LABELS = {"g": "G", "h": "H", "kappa_t": r"\kappa_T", "cp": "C_P"}
BETA = exprtree.BETA


def resolve(used: list[str], overrides: dict[str, Role], model_id: str) -> dict[str, str]:
    explicit_pressure = [name for name in used if overrides.get(name) == "pressure"]
    if len(explicit_pressure) > 1:
        raise ApiError(
            "invalid-request", "압력에 대응하는 부피 파라미터는 하나만 지정할 수 있습니다."
        )
    defaults = DEFAULT_ROLES.copy()
    if explicit_pressure:
        defaults.pop("V")
    if model_id == "ising-1d":
        # 고리의 스핀 개수는 화학 퍼텐셜을 기본 표시할 입자 교환 변수가 아니다.
        defaults.pop("N")
    return {
        name: role for name in used if (role := overrides.get(name, defaults.get(name))) in ROLES
    }


def _sympy_equations(
    ln_z: sp.Expr, thermo: dict[str, sp.Expr], signs: dict[str, int], volume: str | None
) -> tuple[dict[str, sp.Expr], dict[str, sp.Expr]]:
    ln_z = exprtree.factorial_to_gamma(ln_z)
    conjugates = {
        name: sign * sp.diff(ln_z, sp.Symbol(name)) / BETA for name, sign in signs.items()
    }
    derived = {}
    if volume is not None:
        v, p = sp.Symbol(volume), conjugates[volume]
        derived = {"g": thermo["f"] + p * v, "h": thermo["u"] + p * v}
        dp_dv = sp.diff(p, v)
        if dp_dv != 0:
            dp_db = sp.diff(p, BETA)
            derived.update(kappa_t=-1 / (v * dp_dv), cp=thermo["cv"] - BETA**3 * dp_db**2 / dp_dv)
    return conjugates, derived


def _value(fn: Callable, t: float) -> float | None:
    try:
        value = fn(1 / mpmath.mpf(t))
        if isinstance(value, mpmath.mpc):
            if abs(value.imag) > 1e-20 * max(1, abs(value.real)):
                return None
            value = value.real
        numeric = float(value)
        return numeric if math.isfinite(numeric) else None
    except (ArithmeticError, TypeError, ValueError):
        return None


def build(
    ln_z: sp.Expr,
    thermo: dict[str, sp.Expr],
    roles: dict[str, str],
    temp_name: str,
    temperature: float,
    grid: list[float],
    compile_expr: Callable[[sp.Expr], Callable],
    display_expr: Callable[[sp.Expr], str],
) -> tuple[list[dict], dict, list[float | None] | None]:
    if not roles:
        return [], {}, None
    signs = {name: ROLES[role][1] for name, role in roles.items()}
    volume = next((name for name, role in roles.items() if role == "pressure"), None)
    equations = symbolic.conjugates(ln_z, temp_name, signs, volume)
    if equations is None:
        exprs, derived = _sympy_equations(ln_z, thermo, signs, volume)
        equations = (
            {name: (expr, display_expr(expr)) for name, expr in exprs.items()},
            {name: (expr, display_expr(expr)) for name, expr in derived.items()},
        )

    def result(equation: tuple[sp.Expr, str], label: str):
        expr, latex = equation
        try:
            fn = compile_expr(expr)
        except (ArithmeticError, TypeError, ValueError, NotImplementedError):
            return None
        value = _value(fn, temperature)
        if value is None:
            return None
        return {"label_latex": label, "expression_latex": latex, "value": value}, fn

    conjugate_exprs, derived_exprs = equations
    conjugate_items = []
    pressure_curve = None
    for name, role in roles.items():
        quantity = result(conjugate_exprs[name], ROLES[role][0])
        if quantity is not None:
            item, fn = quantity
            conjugate_items.append({"parameter": name, "role": role, **item})
            if name == volume:
                pressure_curve = [_value(fn, t) for t in grid]

    derived_items = {}
    for name, label in DERIVED_LABELS.items():
        if name in derived_exprs:
            quantity = result(derived_exprs[name], label)
            if quantity is not None:
                derived_items[name] = quantity[0]
    return conjugate_items, derived_items, pressure_curve
