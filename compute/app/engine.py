"""분배함수 LaTeX → 기호식 → F·U·S·Cv 식·값·곡선, 그리고 대표 시스템 유형 인식.

k_B = 1 단위. 내부 계산은 β로 하고, 수치 평가는 mpmath(지수 범위 제한 없음)로 해
낮은 온도의 언더플로·오버플로를 피한다.
"""

from __future__ import annotations

import math
import re

import mpmath
import sympy as sp
from sympy.core.function import AppliedUndef
from sympy.parsing.latex import parse_latex

from . import checks, conjugates, exprtree, models, symbolic, units
from .errors import ApiError

MAX_LATEX_LENGTH = 500
MAX_NODES = 200
MAX_LEVELS = 10_000
TRUNCATION_TOL = 1e-12
NOTICE = "Z와 같은 에너지 통계를 따르는 대표 시스템의 표본이며, 실제 시간에 따른 운동이 아닙니다."
NOTICE_SINGLE_NONE = "곱 구조(Z = c·z^N)는 인식했지만 단일 입자 모델을 추론할 수 없습니다."

BETA = sp.Symbol("beta", positive=True)
T = sp.Symbol("T", positive=True)

ALLOWED_FUNCS = (sp.exp, sp.log, sp.sinh, sp.cosh, sp.tanh, sp.factorial)
ALLOWED_NODES = (
    sp.Add,
    sp.Mul,
    sp.Pow,
    sp.Symbol,
    sp.Number,
    sp.NumberSymbol,
    sp.Sum,
    sp.Product,
    sp.Integral,
    sp.Tuple,
    sp.core.numbers.ImaginaryUnit,
) + ALLOWED_FUNCS

mpmath.mp.dps = 30
EXACT_INT_MAX = 1000  # 유형 인식에서 이보다 큰 정수 파라미터는 Float로 대입한다


# ---------------------------------------------------------------- 해석


def _normal_name(name: str) -> str:
    """파서는 `E_0`를 `E_{0}`로 읽는다. 파라미터 이름 규칙에 맞게 중괄호를 걷어낸다."""
    return re.sub(r"_\{([A-Za-z0-9]+)\}$", r"_\1", name)


def _call_as_product(f: sp.Basic, declared: set[str]) -> str | None:
    """함수 호출로 읽힌 `x(…)`를 곱 `x·(…)`로 볼 때의 기호 이름. 아니면 None.

    선언한 기호이거나, 괄호 안이 기호 하나가 아닌 식(`L_z(\\frac{m}{2})`)이면 곱으로 본다.
    선언하지 않은 이름은 이후 미선언 기호로 보고되어 파라미터로 추가된다.
    `g(E)`처럼 기호 하나를 받는 미선언 함수는 곱으로 보지 않는다."""
    if len(f.args) != 1:
        return None
    name = _normal_name(f.func.__name__)
    if name in declared or not f.args[0].is_Symbol:
        return name
    return None


def _postprocess(expr: sp.Expr, declared: set[str]) -> sp.Expr:
    """기호 `e`를 자연상수로 바꾸고, 함수 호출로 읽힌 기호(`\\omega(n+1/2)`)를 곱으로 바꾼다."""
    expr = expr.subs({sp.Symbol("e"): sp.E, sp.Symbol("pi"): sp.pi})
    renamed = {
        s: sp.Symbol(_normal_name(s.name))
        for s in expr.free_symbols
        if _normal_name(s.name) != s.name
    }
    if renamed:
        expr = expr.xreplace(renamed)
    expr = _calls_to_products(expr, declared, evaluate=True)
    for f in expr.atoms(AppliedUndef):
        name = f.func.__name__
        raise ApiError(
            "unsupported-syntax",
            "허용하지 않는 함수가 있습니다. 상태밀도 같은 함수는 `g(E)` 대신 "
            "`E^{1/2}`처럼 식으로 써 주세요.",
            [{"position": None, "reason": f"함수 {name}"}],
        )
    return expr


def _calls_to_products(node: sp.Basic, declared: set[str], evaluate: bool) -> sp.Basic:
    """곱으로 볼 함수 호출 `x(a)`를 `x·a`로 바꾼다. 파서는 `x(a)^k`를 `(x(a))^k`로 읽으므로
    지수는 괄호 안에만 붙여 `x·a^k`로 만든다."""
    if not node.args:
        return node
    if isinstance(node, sp.Pow) and isinstance(node.base, AppliedUndef):
        name = _call_as_product(node.base, declared)
        if name:
            inner = _calls_to_products(node.base.args[0], declared, evaluate)
            power = sp.Pow(
                inner, _calls_to_products(node.exp, declared, evaluate), evaluate=evaluate
            )
            return sp.Mul(sp.Symbol(name), power, evaluate=evaluate)
    if isinstance(node, AppliedUndef) and (name := _call_as_product(node, declared)):
        inner = _calls_to_products(node.args[0], declared, evaluate)
        return sp.Mul(sp.Symbol(name), inner, evaluate=evaluate)
    args = [_calls_to_products(a, declared, evaluate) for a in node.args]
    if evaluate:
        return node.func(*args)
    if isinstance(node, (sp.Add, sp.Mul, sp.Pow)):
        return node.func(*args, evaluate=False)
    return node.func(*args)


def _preview_tree(node: sp.Basic, declared: set[str]) -> sp.Basic:
    """미리보기용으로 정리 전 파싱 트리를 다듬는다. 곱으로 읽을 함수 호출(`\\beta(…)`)은
    곱으로 바꾸고, 겹친 덧셈·곱셈을 펼친다. 나머지 구조(분수 꼴)는 그대로 둔다."""
    return _flatten(_calls_to_products(node, declared, evaluate=False))


def _flatten(node: sp.Basic) -> sp.Basic:
    """파서는 `a+b+c`를 `c+(b+(a))`처럼 겹쳐 읽고 `1/2`를 `1·2⁻¹`로 읽으므로,
    같은 연산을 펼치고 숫자끼리의 곱만 계산한다."""
    if not node.args:
        return node
    args = [_flatten(a) for a in node.args]
    if isinstance(node, (sp.Add, sp.Mul)):
        flat: list[sp.Basic] = []
        for a in args:
            flat.extend(a.args if type(a) is type(node) else [a])
        if isinstance(node, sp.Mul) and all(a.is_number for a in flat):
            return sp.Mul(*flat)
        return node.func(*flat, evaluate=False)
    if isinstance(node, sp.Pow):
        return sp.Pow(*args, evaluate=False)
    return node.func(*args)


def _check_whitelist(expr: sp.Expr) -> None:
    for node in sp.preorder_traversal(expr):
        if not isinstance(node, ALLOWED_NODES):
            raise ApiError(
                "unsupported-syntax",
                "허용하지 않는 연산이나 함수가 있습니다.",
                [{"position": None, "reason": type(node).__name__}],
            )


def _bound_symbols(expr: sp.Expr) -> set[sp.Symbol]:
    bound: set[sp.Symbol] = set()
    for node in sp.preorder_traversal(expr):
        if isinstance(node, (sp.Sum, sp.Product, sp.Integral)):
            bound |= {lim[0] for lim in node.limits}
    return bound


def parse(latex: str, temperature_variable: str, parameters: dict) -> dict:
    """LaTeX를 읽어 정규화한 기호식과 파라미터 목록을 돌려준다. 값이 null인 파라미터는 허용한다."""
    if len(latex) > MAX_LATEX_LENGTH:
        raise ApiError("input-too-large", "식이 500자를 넘습니다.")
    if not latex.strip():
        raise ApiError(
            "latex-syntax-error",
            "수식을 해석할 수 없습니다.",
            [{"position": 0, "reason": "식이 비어 있습니다."}],
        )
    try:
        # strict 모드는 `\left( … \right)`를 읽지 못하므로 크기 지정자를 걷어낸다.
        cleaned = re.sub(r"\\(left|right)(?![A-Za-z])", "", latex)
        raw = parse_latex(cleaned, strict=True)
    except Exception as exc:  # 파서 오류 종류가 여럿이다
        raise ApiError(
            "latex-syntax-error",
            "수식을 해석할 수 없습니다.",
            [{"position": _error_position(str(exc)), "reason": "문법 오류"}],
        ) from exc

    temp_name = "T" if temperature_variable == "T" else "beta"
    # 온도 변수도 `\beta(E_0+E_1)`처럼 괄호가 붙으면 함수 호출로 읽히므로 곱으로 바꾼다.
    expr = _postprocess(raw, set(parameters) | {temp_name})
    _check_whitelist(expr)
    if sum(1 for _ in sp.preorder_traversal(expr)) > MAX_NODES:
        raise ApiError("input-too-large", "식이 너무 큽니다(식 트리 노드 200개 초과).")

    bound = _bound_symbols(expr)
    names: list[str] = []
    for node in sp.preorder_traversal(expr):
        if isinstance(node, sp.Symbol) and node not in bound and node.name not in names:
            names.append(node.name)
    undeclared = [n for n in names if n != temp_name and n not in parameters]
    if undeclared:
        raise ApiError(
            "undeclared-variable",
            "선언하지 않은 기호가 있습니다.",
            [{"position": None, "reason": n} for n in undeclared],
        )
    if temp_name not in names:
        # 온도에 의존하지 않는 Z도 계산은 되지만(U = 0) 대부분 입력 실수다. 그대로 계산한다.
        pass
    params_used = [n for n in names if n != temp_name]
    preview = _preview_tree(raw, set(parameters) | {temp_name})
    return {
        "expr": expr,
        "preview": preview,
        "temp_name": temp_name,
        "parameters": params_used,
        "parse": {
            # 정리 전 파싱 트리를 그린다. 정리한 식은 `\frac{…}{e^\beta}`를 `(…) e^{-\beta}`로
            # 바꿔 입력한 분수 꼴이 사라지기 때문이다. 기호 해석(곱·지수 범위)은 그대로 드러난다.
            "expression_latex": sp.latex(preview),
            "variables": {"temperature": temperature_variable, "parameters": params_used},
        },
    }


def _error_position(message: str) -> int | None:
    m = re.search(r"\n(~*)\^", message)
    return len(m.group(1)) if m else None


# ---------------------------------------------------------------- 합 처리


def _close_sums(expr: sp.Expr) -> sp.Expr:
    """합·곱을 닫힌 형태로 바꾼다. 유한 합은 펼치고, 무한 합은 등비급수 규칙을 쓴다."""
    sums = [n for n in sp.preorder_traversal(expr) if isinstance(n, (sp.Sum, sp.Product))]
    if not sums:
        return expr
    replacements = {}
    for s in sums:
        replacements[s] = _close_one(s)
    return expr.xreplace(replacements)


def _close_one(s: sp.Expr) -> sp.Expr:
    if len(s.limits) != 1:
        raise ApiError("unsupported-derivation", "다중 합·곱은 지원하지 않습니다.")
    n, lo, hi = s.limits[0]
    body = _close_sums(s.function)
    if isinstance(s, sp.Product):
        if hi.is_finite and lo.is_finite:
            return sp.Product(body, (n, lo, hi)).doit()
        raise ApiError("unsupported-derivation", "무한 곱은 지원하지 않습니다.")
    if hi.is_finite and lo.is_finite and (hi - lo).is_number and hi - lo <= MAX_LEVELS:
        return sp.Add(*[body.subs(n, k) for k in range(int(lo), int(hi) + 1)])
    if hi is sp.oo and lo.is_finite:
        geo = _geometric(body, n, lo)
        if geo is not None:
            return geo
    raise ApiError(
        "unsupported-derivation",
        "이 합은 닫힌 형태로 바꿀 수 없습니다(등비급수 형태만 지원).",
    )


def _geometric(body: sp.Expr, n: sp.Symbol, lo: sp.Expr) -> sp.Expr | None:
    """Σ_{n≥lo} c·exp(a + b·n) = c·exp(a + b·lo)/(1 − exp(b))."""
    body = sp.powsimp(sp.expand_power_exp(body.rewrite(sp.exp)), combine="exp", force=True)
    const, dep = body.as_independent(n, as_Add=False)
    if isinstance(dep, sp.Pow) and dep.base == sp.E:
        arg = dep.exp
    elif isinstance(dep, sp.exp):
        arg = dep.args[0]
    else:
        return None
    arg = sp.expand(arg)
    slope = sp.diff(arg, n)
    if slope.has(n):
        return None
    intercept = arg.subs(n, 0)
    return const * sp.exp(intercept + slope * lo) / (1 - sp.exp(slope))


def _close_integrals(expr: sp.Expr) -> sp.Expr:
    """적분을 닫힌 형태로 푼다(β > 0 가정, 수렴 조건은 따지지 않는다)."""
    integrals = [n for n in sp.preorder_traversal(expr) if isinstance(n, sp.Integral)]
    if not integrals:
        return expr
    replacements = {}
    for node in integrals:
        try:
            closed = sp.integrate(node.function, *node.limits, conds="none")
        except Exception as exc:
            raise ApiError("unsupported-derivation", "이 적분을 풀 수 없습니다.") from exc
        if closed.has(sp.Integral) or closed.has(sp.oo, sp.zoo, sp.nan):
            raise ApiError(
                "unsupported-derivation",
                "이 적분은 닫힌 형태로 풀 수 없거나 수렴하지 않습니다.",
            )
        replacements[node] = closed
    return expr.xreplace(replacements)


# ---------------------------------------------------------------- 열역학량


def _to_beta(expr: sp.Expr, temp_name: str) -> sp.Expr:
    if temp_name == "T":
        return expr.subs(sp.Symbol("T"), 1 / BETA)
    return expr.subs(sp.Symbol("beta"), BETA)


def _param_subs(parameters: dict, used: list[str]) -> dict:
    subs = {}
    for name in used:
        value = parameters.get(name)
        if value is None:
            raise ApiError(
                "missing-parameter-value",
                "값이 없는 파라미터가 있습니다.",
                [{"position": None, "reason": name}],
            )
        subs[sp.Symbol(name)] = sp.nsimplify(value) if float(value).is_integer() else value
    return subs


def numeric_subs(expr: sp.Expr, subs: dict) -> sp.Expr:
    """수치 평가용 대입. 계승을 감마 함수로 바꾸고(ln N! → ln Γ(N+1)) 값은 Float로 넣어,
    N = 6×10²³ 같은 큰 정수에서 SymPy가 N!을 정확한 정수로 계산하다 멈추지 않게 한다.
    유형 인식(`_product_structure`)은 정수 대입이 필요하므로 원래 `subs`를 그대로 쓴다."""
    expr = exprtree.factorial_to_gamma(expr)
    return expr.subs({k: sp.Float(v, mpmath.mp.dps) for k, v in subs.items()})


def _exact_subs(expr: sp.Expr, subs: dict) -> sp.Expr:
    """유형 인식용 대입. 작은 정수는 정확한 수로 넣고, 큰 정수(> EXACT_INT_MAX)는 Float로 넣는다.
    큰 N에서 N!이나 V^N을 정확한 정수로 계산하다 멈추지 않게 한다."""
    values = {
        k: sp.Float(v, mpmath.mp.dps) if isinstance(v, sp.Integer) and abs(v) > EXACT_INT_MAX else v
        for k, v in subs.items()
    }
    expr = expr.replace(lambda e: isinstance(e, sp.factorial), lambda e: sp.gamma(e.args[0] + 1))
    return expr.subs(values)


def _simplify(expr: sp.Expr) -> sp.Expr:
    """정리한 꼴 몇 가지 중 LaTeX가 가장 짧은 것을 고른다. 큰 식은 시간이 걸려 그대로 둔다."""
    if sp.count_ops(expr) > 80:
        return expr
    try:
        s = sp.simplify(expr)
        combined = sp.logcombine(s, force=True)
        candidates = [expr, s, sp.factor(s), combined]
        if combined != s:
            candidates.append(sp.simplify(combined))
    except Exception:
        return expr
    return min(candidates, key=lambda e: len(sp.latex(e)))


def _display_forms(ln_z: sp.Expr, u: sp.Expr, cv: sp.Expr) -> dict[str, sp.Expr]:
    """표시용 식. 정리한 ln Z·U로 F = −ln Z/β, S = βU + ln Z를 조립해, S를 통째로 정리할 때
    생기는 `log((e^{βε}+1)e^{−βε})` 같은 꼴을 피한다. Cv는 정리한 U를 미분한 꼴도 후보로 둔다."""
    ln_z_d = _simplify(ln_z)
    u_d = _simplify(u)
    cv_candidates = [_simplify(cv)]
    if u_d is not u:
        cv_candidates.append(_simplify(-(BETA**2) * sp.diff(u_d, BETA)))
    return {
        "f": _simplify(-ln_z_d / BETA),
        "u": u_d,
        "s": _simplify(BETA * u_d + ln_z_d),
        "cv": min(cv_candidates, key=lambda e: len(sp.latex(e))),
    }


def _display(expr: sp.Expr, temp_name: str) -> str:
    if temp_name == "T":
        expr = expr.subs(BETA, 1 / sp.Symbol("T"))
    else:
        expr = expr.subs(BETA, sp.Symbol("beta"))
    return sp.latex(expr)


def derive(
    latex: str,
    temperature_variable: str,
    parameters: dict,
    temperature: float,
    temperature_range: dict | None,
    parameter_roles: dict[str, conjugates.Role] | None = None,
    *,
    include_conjugates: bool = True,
    physical: units.PhysicalUnits | None = None,
) -> dict:
    parsed = parse(latex, temperature_variable, parameters)
    if physical:
        parameters, constants = units.prepare(physical, parameters, parsed["parameters"])
        units.check(parsed["preview"], physical)
    subs = _param_subs(parameters, parsed["parameters"])
    if not (math.isfinite(temperature) and temperature > 0):
        raise ApiError("domain-error", "온도는 0보다 커야 합니다.")

    z = _to_beta(parsed["expr"], parsed["temp_name"])
    display_temp = parsed["temp_name"]
    if physical:
        # The evaluator uses inverse kelvin; the input beta and all parameters use SI.
        if temperature_variable == "beta":
            name = "k_B"
            while name in parameters:
                name += "_SI"
            boltzmann = sp.Symbol(name)
            z = z.xreplace({BETA: BETA / boltzmann})
            subs[boltzmann] = constants["k_B"]
        display_temp = "T"
    z = _close_integrals(z)
    z_closed = _close_sums(z)
    ln_z = sp.expand_log(sp.log(z_closed), force=True)

    # SYMBOLIC_URL이 있으면 미분·표시용 식을 Haskell symbolic에 맡기고, 안 되면 SymPy로 한다.
    remote = symbolic.derive(ln_z, display_temp)
    if remote is not None:
        exprs, shown_latex = remote
    else:
        try:
            u = -sp.diff(ln_z, BETA)
            f = -ln_z / BETA
            s = BETA * (u - f)
            cv = -(BETA**2) * sp.diff(u, BETA)
        except Exception as exc:
            raise ApiError("unsupported-derivation", "기호 미분을 할 수 없습니다.") from exc
        exprs = {"f": f, "u": u, "s": s, "cv": cv}
        shown_latex = None

    trees = None if physical else numeric_trees({"ln_z": ln_z, **exprs})

    def compile_expr(expr: sp.Expr):
        return sp.lambdify(BETA, numeric_subs(expr, subs), modules="mpmath")

    funcs = {k: compile_expr(v) for k, v in exprs.items()}
    z_num = compile_expr(z_closed)

    recognition, warnings, gap = recognize(z, subs, temperature_range)

    if temperature_range is None:
        scale = gap if gap else 1.0
        temperature_range = {"min": 0.1 * scale, "max": 5.0 * scale, "points": 200}
    lo, hi = temperature_range["min"], temperature_range["max"]
    if not (0 < lo < hi < math.inf):
        raise ApiError("domain-error", "온도 범위는 양의 유한한 값이어야 합니다.")

    def evaluate(t: float) -> dict[str, float]:
        b = mpmath.mpf(1) / mpmath.mpf(t)
        zv = z_num(b)
        if not _positive_real(zv):
            raise ApiError("domain-error", f"T = {t:g}에서 Z가 양수가 아닙니다.")
        out = {}
        for key, fn in funcs.items():
            out[key] = _finite(fn(b), key, t)
        return out

    values = evaluate(temperature)
    lo, hi, count = temperature_range["min"], temperature_range["max"], temperature_range["points"]
    grid = [lo + (hi - lo) * i / (count - 1) for i in range(count)]
    curves: dict[str, list[float]] = {"temperature": grid, "f": [], "u": [], "s": [], "cv": []}
    for t in grid:
        point = evaluate(t)
        for key in ("f", "u", "s", "cv"):
            curves[key].append(point[key])

    if shown_latex is None:
        shown = _display_forms(ln_z, exprs["u"], exprs["cv"])
        shown_latex = {k: _display(v, display_temp) for k, v in shown.items()}
    thermodynamics = {
        key: {
            "expression_latex": shown_latex[key],
            "value": values[key],
            "method": "symbolic",
        }
        for key in ("f", "u", "s", "cv")
    }
    count = (
        (recognition.get("inferred") or {}).get("particle_count")
        if recognition["type"] == "C"
        else None
    )
    if count:
        for key in ("f", "u", "s", "cv"):
            thermodynamics[key]["per_particle"] = float(mpmath.mpf(values[key]) / count)
    model = models.infer(z, subs, recognition)
    result = {
        "parse": parsed["parse"],
        "thermodynamics": thermodynamics,
        "curves": curves,
        "recognition": recognition,
        "model": model,
        "warnings": warnings,
        "checks": checks.run_checks(curves, recognition, evaluate),
        "temperature_range": temperature_range,
        "trees": trees,
    }
    roles = {}
    if include_conjugates:
        roles = conjugates.resolve(parsed["parameters"], parameter_roles or {}, model["id"])
        if physical:
            for name, role in roles.items():
                expected = units.ROLE_UNITS[role][0]
                if physical.parameters[name].dimension != expected:
                    units.fail(
                        "dimension-mismatch",
                        name,
                        f"{role} 역할에는 {expected} 차원이 필요합니다.",
                    )
        items, derived, pressure = conjugates.build(
            ln_z,
            exprs,
            roles,
            display_temp,
            temperature,
            grid,
            compile_expr,
            lambda expr: _display(_simplify(expr), display_temp),
        )
        result.update(conjugates=items, derived=derived)
        if pressure is not None:
            curves["p"] = pressure
    if physical:
        units.apply(result, physical, constants, parameters, roles, not include_conjugates)
    return result


def numeric_trees(exprs: dict[str, sp.Expr]) -> dict | None:
    """Rust numeric 모듈(`backend/src/numeric.rs`)이 곡선을 계산할 식 트리.

    파라미터는 대입하지 않고 기호로 둔다(값은 요청의 `parameters`). 계승은 감마 함수로 바꾼다.
    ln Z는 Z가 양수인지 점검하는 데 쓴다. 식 트리로 바꿀 수 없는 식이면 None."""
    try:
        return {k: exprtree.to_tree(exprtree.factorial_to_gamma(v)) for k, v in exprs.items()}
    except ValueError:
        return None


def _positive_real(v) -> bool:
    try:
        if isinstance(v, mpmath.mpc):
            if abs(v.imag) > 1e-20 * max(1, abs(v.real)):
                return False
            v = v.real
        return bool(v > 0)
    except TypeError:
        return False


def _finite(v, key: str, t: float) -> float:
    if isinstance(v, mpmath.mpc):
        v = v.real
    try:
        x = float(v)
    except (TypeError, ValueError) as exc:
        raise ApiError("domain-error", f"T = {t:g}에서 {key}를 계산할 수 없습니다.") from exc
    if not math.isfinite(x):
        raise ApiError("domain-error", f"T = {t:g}에서 {key}가 유한하지 않습니다.")
    return 0.0 if x == 0 else x


# ---------------------------------------------------------------- 유형 인식


def recognize(z: sp.Expr, subs: dict, temperature_range: dict | None):
    """유형 A(준위)·B(이차 자유도)·C(곱 구조)를 인식한다. 실패해도 오류를 내지 않고 none이다.

    돌려주는 값: (Recognition, warnings, 기본 온도 범위에 쓸 에너지 척도 Δ 또는 None)
    """
    warnings: list[dict] = []
    try:
        z = sp.sympify(z)
        t_max = temperature_range["max"] if temperature_range else None

        product = _product_structure(z, subs)
        if product is not None:
            count, single = product
            single_rec, single_warn, gap = _single(single, t_max)
            warnings += single_warn
            inferred = {
                "particle_count": count,
                "single_particle": {
                    "type": single_rec["type"],
                    "inferred": single_rec["inferred"],
                },
            }
            notice = NOTICE if single_rec["type"] != "none" else NOTICE_SINGLE_NONE
            return {"type": "C", "inferred": inferred, "notice": notice}, warnings, gap

        rec, warnings, gap = _single(_exact_subs(z, subs), t_max)
        return rec, warnings, gap
    except Exception:
        return {"type": "none", "inferred": None, "notice": None}, [], None


def _single(z: sp.Expr, t_max: float | None):
    levels, truncated, gap = _levels(z, t_max)
    if levels is not None:
        warnings = []
        if truncated:
            warnings.append(
                {"code": "series-term-limit", "message": "무한 합을 항 10,000개에서 잘랐습니다."}
            )
        return {"type": "A", "inferred": {"levels": levels}, "notice": NOTICE}, warnings, gap
    dof = _quadratic_dof(z)
    if dof is not None:
        rec = {"type": "B", "inferred": {"degrees_of_freedom": dof}, "notice": NOTICE}
        return rec, [], None
    return {"type": "none", "inferred": None, "notice": None}, [], None


def _product_structure(z: sp.Expr, subs: dict):
    """Z = c·z^N (N은 양의 정수 파라미터) → (입자 수, 단일 입자 z).

    z는 파라미터를 대입하기 전 식이다.
    """
    candidates = [sym for sym, value in subs.items() if isinstance(value, sp.Integer) and value > 0]
    for n_sym in candidates:
        parts: list[tuple[sp.Expr, sp.Expr]] = []  # (밑, 지수/N)
        ok = True
        for factor in sp.Mul.make_args(z):
            base, exp = factor.as_base_exp()
            if not exp.has(n_sym):
                if factor.has(BETA):  # β에 의존하는 인수가 N제곱 밖에 있다
                    ok = False
                    break
                continue  # 상수 c (예: 1/N!)
            ratio = sp.simplify(exp / n_sym)
            if ratio.has(n_sym) or not ratio.is_number or ratio <= 0 or base.has(n_sym):
                ok = False
                break
            parts.append((base, ratio))
        if not ok or not any(base.has(BETA) for base, _ in parts):
            continue
        ratios = {r for _, r in parts}
        if len(ratios) == 1 and next(iter(ratios)).is_integer:
            # (z)^{kN} → kN개의 입자, 단일 입자 z (예: 아인슈타인 고체 3N)
            k = int(next(iter(ratios)))
            single = sp.Mul(*[base for base, _ in parts])
            return int(subs[n_sym]) * k, single.subs(subs)
        single = sp.Mul(*[base**r for base, r in parts])
        return int(subs[n_sym]), single.subs(subs)
    return None


def _levels(z: sp.Expr, t_max: float | None):
    """유형 A: Z = Σ g·e^(−βE) (유한) 또는 그 사다리 꼴 P/(1 − e^(−βε)).

    돌려주는 값: (levels 또는 None, 잘림 여부, 가장 작은 양의 간격)
    """
    z = sp.sympify(z)
    if z.free_symbols - {BETA}:
        return None, False, None
    if isinstance(z, (sp.Sum, sp.Product)) or z.has(sp.Sum):
        z = _close_sums(z)
    terms = _exp_sum(z)
    if terms is not None:
        levels = _merge(terms)
        return levels, False, _min_gap(levels)

    zr = sp.together(sp.powsimp(z.rewrite(sp.exp), force=True))
    num, den = sp.fraction(zr)
    num_terms = _exp_sum(num)
    den_terms = _exp_sum(den, allow_negative=True)
    if num_terms is None or den_terms is None or len(den_terms) != 2:
        return None, False, None
    (e1, c1), (e2, c2) = sorted(den_terms, key=lambda t: t[0])
    # den = c1·e^(−β e1) + c2·e^(−β e2), e1 < e2, c2 = −c1 이어야 사다리다.
    if not math.isclose(c1, -c2, rel_tol=1e-12) or c1 <= 0:
        return None, False, None
    spacing = e2 - e1
    base = [(e - e1, c / c1) for e, c in num_terms]
    if any(c <= 0 for _, c in base):
        return None, False, None
    t_cut = t_max if t_max else 5 * spacing
    ratio = math.exp(-spacing / t_cut)
    # 잘린 꼬리의 가중치 비율 ≈ ratio^K < tol
    if ratio <= 0:
        rungs = 1
    else:
        rungs = math.ceil(math.log(TRUNCATION_TOL) / math.log(ratio)) if ratio < 1 else MAX_LEVELS
    truncated = rungs * len(base) > MAX_LEVELS
    rungs = min(rungs, max(1, MAX_LEVELS // len(base)))
    terms = [(e + k * spacing, c) for k in range(rungs) for e, c in base]
    levels = _merge(terms)
    return levels, truncated, _min_gap(levels)


def _exp_sum(expr: sp.Expr, allow_negative: bool = False):
    """expr = Σ c·e^(−βE) 꼴이면 [(E, c)]. c는 양수(allow_negative면 0이 아닌 수)."""
    expr = sp.expand(sp.powsimp(expr.rewrite(sp.exp), combine="exp", force=True))
    out = []
    for term in sp.Add.make_args(expr):
        coeff, dep = term.as_independent(BETA, as_Add=False)
        if not coeff.is_number:
            return None
        if dep == 1:
            energy = 0.0
        else:
            base, exp = dep.as_base_exp()
            if base != sp.E:
                return None
            slope = sp.diff(exp, BETA)
            if slope.has(BETA) or not slope.is_number or not sp.simplify(exp - slope * BETA) == 0:
                return None
            energy = float(-slope)
        c = float(coeff)
        if c == 0 or (c < 0 and not allow_negative):
            return None
        out.append((energy, c))
    return out or None


def _merge(terms: list[tuple[float, float]]) -> list[dict] | None:
    merged: dict[float, float] = {}
    for e, c in terms:
        key = round(e, 12)
        merged[key] = merged.get(key, 0.0) + c
    levels = []
    for e in sorted(merged):
        g = merged[e]
        if abs(g - round(g)) > 1e-9 or round(g) < 1:
            return None
        levels.append({"energy": float(e), "degeneracy": int(round(g))})
    return levels[:MAX_LEVELS]


def _min_gap(levels: list[dict] | None) -> float | None:
    if not levels or len(levels) < 2:
        return None
    energies = [lv["energy"] for lv in levels]
    gaps = [b - a for a, b in zip(energies, energies[1:]) if b - a > 0]
    return min(gaps) if gaps else None


def _quadratic_dof(z: sp.Expr) -> float | None:
    """유형 B: Z ∝ β^(−a) → 이차 자유도 f = 2a."""
    if z.free_symbols - {BETA}:
        return None
    lnz = sp.expand_log(sp.log(z), force=True)
    slope = sp.simplify(BETA * sp.diff(lnz, BETA))
    if slope.has(BETA) or not slope.is_number:
        return None
    a = -float(slope)
    if a <= 0:
        return None
    return 2 * a
