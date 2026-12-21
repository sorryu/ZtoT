import math

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from app import checks
from app.main import app

client = TestClient(app)
URL = "/internal/v1/derivations"


def post(latex: str, params: dict, temperature: float = 1.0, **extra) -> dict:
    body = {
        "partition_function": latex,
        "temperature_variable": "beta",
        "parameters": params,
        "temperature": temperature,
        **extra,
    }
    return client.post(URL, json=body)


def test_two_level_matches_design_example() -> None:
    r = post(r"1 + e^{-\beta \epsilon}", {"epsilon": 1.0})
    assert r.status_code == 200
    data = r.json()
    th = data["thermodynamics"]
    assert math.isclose(th["f"]["value"], -0.313262, abs_tol=1e-6)
    assert math.isclose(th["u"]["value"], 0.268941, abs_tol=1e-6)
    assert math.isclose(th["s"]["value"], 0.582203, abs_tol=1e-6)
    assert math.isclose(th["cv"]["value"], 0.196612, abs_tol=1e-6)
    assert data["recognition"]["type"] == "A"
    assert data["temperature_range"] == {"min": 0.1, "max": 5.0, "points": 200}
    assert len(data["curves"]["cv"]) == 200


def test_preview_keeps_input_fraction() -> None:
    # 정리하면 `(…) e^{-\beta}`가 되지만, 미리보기는 입력한 분수 꼴을 유지한다.
    r = post(r"\frac{e^2-e^\epsilon}{e^\beta}", {"epsilon": 1.0})
    assert r.status_code == 200
    assert r.json()["parse"]["expression_latex"] == r"\frac{e^{2} - e^{\epsilon}}{e^{\beta}}"


def test_preview_flattens_sums() -> None:
    # 파서는 `a+b+c`를 겹친 덧셈으로, `\beta(…)`를 함수 호출로, `1/2`를 `1·2⁻¹`로 읽는다.
    params = {"E_0": 1, "E_1": 1, "E_2": 1, "E_3": 1}
    r = post(r"e^{-\beta(E_0+E_1+E_2+E_3)}", params)
    expected = r"e^{- \beta \left(E_{0} + E_{1} + E_{2} + E_{3}\right)}"
    assert r.json()["parse"]["expression_latex"] == expected
    r = post(r"\sum_{n=0}^{\infty} e^{-\beta\hbar\omega(n+1/2)}", {"hbar": 1, "omega": 1})
    assert r"\left(n + \frac{1}{2}\right)" in r.json()["parse"]["expression_latex"]


def test_subscript_call_is_product() -> None:
    # `L_z(…)^{3/2}`는 함수 호출의 거듭제곱으로 읽히지만 `L_z·(…)^{3/2}`로 계산한다.
    latex = r"L_xL_yL_z\left(\frac{m T}{2\pi\hbar^2}\right)^{3/2}"
    body = {"partition_function": latex, "temperature_variable": "T", "temperature": 1.0}
    r = client.post(URL, json={**body, "parameters": {}})
    names = {d["reason"] for d in r.json()["error"]["details"]}
    assert names == {"L_x", "L_y", "L_z", "m", "hbar"}
    params = {"L_x": 1, "L_y": 1, "L_z": 1, "m": 1, "hbar": 1}
    r = client.post(URL, json={**body, "parameters": params})
    assert r.status_code == 200
    assert math.isclose(r.json()["thermodynamics"]["u"]["value"], 1.5, rel_tol=1e-9)


def test_integral_density_of_states() -> None:
    # ∫ E^{1/2} e^{-βE} dE ∝ β^{-3/2} → U = 3/(2β), 이차 자유도 3개
    r = post(r"\int_0^\infty E^{1/2}e^{-\beta E}\,dE", {})
    assert r.status_code == 200
    data = r.json()
    assert math.isclose(data["thermodynamics"]["u"]["value"], 1.5, rel_tol=1e-9)
    assert data["recognition"]["type"] == "B"


def test_integral_errors() -> None:
    r = post(r"\int_0^\infty g(E)e^{-\beta E}\,dE", {})
    assert r.json()["error"]["code"] == "unsupported-syntax"
    r = post(r"\int_0^\infty e^{\beta E}\,dE", {})
    assert r.json()["error"]["code"] == "unsupported-derivation"


def test_product_structure_with_left_right() -> None:
    r = post(r"\left(1 + e^{-\beta \epsilon}\right)^{N}", {"epsilon": 1.0, "N": 3})
    assert r.status_code == 200
    rec = r.json()["recognition"]
    assert rec["type"] == "C"
    assert rec["inferred"]["particle_count"] == 3
    assert rec["inferred"]["single_particle"]["type"] == "A"


def test_ideal_gas_is_product_of_quadratic() -> None:
    latex = r"\frac{V^N}{N!} \left(\frac{2\pi m}{\beta h^2}\right)^{3N/2}"
    r = post(latex, {"V": 1, "N": 2, "m": 1, "h": 1})
    data = r.json()
    assert math.isclose(data["thermodynamics"]["u"]["value"], 3.0)
    single = data["recognition"]["inferred"]["single_particle"]
    assert single == {"type": "B", "inferred": {"degrees_of_freedom": 3.0}}


@pytest.mark.parametrize("n", [50, 6.022e23])
def test_ideal_gas_conjugates_and_state_functions(n) -> None:
    v, t, m, h = 9, 2, 3, 4
    latex = r"\frac{V^N}{N!} \left(\frac{2\pi m}{\beta h^2}\right)^{3N/2}"
    data = post(latex, {"V": v, "N": n, "m": m, "h": h}, t).json()
    amounts = {item["role"]: item["value"] for item in data["conjugates"]}
    assert amounts["pressure"] * v == pytest.approx(n * t, rel=1e-12)
    thermal_wavelength = h / math.sqrt(2 * math.pi * m * t)
    if n == 50:
        psi = sum(1 / k for k in range(1, n + 1)) - 0.5772156649015329
        assert amounts["chemical_potential"] == pytest.approx(
            t * (psi + math.log(thermal_wavelength**3 / v)), rel=1e-12
        )
    else:
        assert amounts["chemical_potential"] == pytest.approx(
            t * math.log(n * thermal_wavelength**3 / v), rel=1e-6
        )
    derived = {key: item["value"] for key, item in data["derived"].items()}
    assert derived["g"] == pytest.approx(data["thermodynamics"]["f"]["value"] + n * t, rel=1e-12)
    assert derived["h"] == pytest.approx(2.5 * n * t, rel=1e-12)
    assert derived["cp"] == pytest.approx(2.5 * n, rel=1e-12)
    assert derived["kappa_t"] == pytest.approx(v / (n * t), rel=1e-12, abs=0)
    assert data["curves"]["p"] == pytest.approx(
        [n * point / v for point in data["curves"]["temperature"]], rel=1e-12
    )


def test_paramagnet_and_van_der_waals_equations() -> None:
    n, mu, b_field, t = 13, 0.7, -0.8, 2
    data = post(r"(2\cosh(\beta\mu B))^N", {"N": n, "mu": mu, "B": b_field}, t).json()
    magnetization = next(item for item in data["conjugates"] if item["role"] == "magnetization")
    assert magnetization["value"] == pytest.approx(n * mu * math.tanh(mu * b_field / t), rel=1e-12)
    assert "p" not in data["curves"]

    v, a, b = 20, 0.8, 0.15
    van_der_waals = r"\frac{(V-N b)^N}{N!}\beta^{-3N/2} e^{\beta a N^2/V}"
    data = post(van_der_waals, {"V": v, "a": a, "b": b, "N": n}, t).json()
    p = next(item["value"] for item in data["conjugates"] if item["role"] == "pressure")
    assert (p + a * n**2 / v**2) * (v - n * b) == pytest.approx(n * t, rel=1e-12)
    dp_dv = -n * t / (v - n * b) ** 2 + 2 * a * n**2 / v**3
    dp_dt = n / (v - n * b)
    assert data["derived"]["kappa_t"]["value"] == pytest.approx(-1 / (v * dp_dv), rel=1e-12)
    expected_cp = 1.5 * n - t * dp_dt**2 / dp_dv
    assert data["derived"]["cp"]["value"] == pytest.approx(expected_cp, rel=1e-12)


def test_conjugates_respect_roles_and_discrete_ising_default() -> None:
    ising = post(r"(2\cosh(\beta J))^N + (2\sinh(\beta J))^N", {"J": 1, "N": 8}).json()
    assert ising["model"]["id"] == "ising-1d"
    assert ising["conjugates"] == []
    assert ising["derived"] == {}
    assert "p" not in ising["curves"]

    data = post(
        r"V x e^{-\beta L^2/2}",
        {"V": 1, "x": 4, "L": 3},
        parameter_roles={"x": "pressure", "absent": "magnetization"},
    ).json()
    assert {item["parameter"]: item["value"] for item in data["conjugates"]} == {"x": 0.25, "L": 3}
    disabled = post(r"V", {"V": 1}, parameter_roles={"V": "none"}).json()
    assert disabled["conjugates"] == []
    invalid = post(r"V", {"V": 1}, parameter_roles={"V": "volume"})
    assert invalid.status_code == 400
    duplicate = post(r"V x", {"V": 1, "x": 2}, parameter_roles={"V": "pressure", "x": "pressure"})
    assert duplicate.status_code == 400


def test_zero_pressure_slope_omits_singular_response_functions() -> None:
    data = post(r"e^{\beta V}", {"V": 2}).json()
    assert data["conjugates"][0]["value"] == 1
    assert set(data["derived"]) == {"g", "h"}


def test_harmonic_series_closed_form() -> None:
    r = post(r"\sum_{n=0}^{\infty} e^{-\beta\hbar\omega(n+1/2)}", {"hbar": 1, "omega": 1})
    assert r.status_code == 200
    u = r.json()["thermodynamics"]["u"]["value"]
    assert math.isclose(u, 0.5 / math.tanh(0.5), rel_tol=1e-9)


def test_temperature_variable_call_is_product() -> None:
    # `\beta(E_0+E_1)`을 함수 호출이 아닌 곱으로 읽는다.
    r = post(r"1 + e^{-\beta(E_0+E_1)}", {"E_0": 0.5, "E_1": 0.5})
    assert r.status_code == 200
    u = r.json()["thermodynamics"]["u"]["value"]
    assert math.isclose(u, 1 / (math.e + 1), rel_tol=1e-9)


def test_low_temperature_is_finite() -> None:
    r = post(r"1 + e^{-\beta \epsilon}", {"epsilon": 1.0}, temperature=1e-3)
    assert r.status_code == 200


def test_errors() -> None:
    assert post(r"1 + (", {}).json()["error"]["code"] == "latex-syntax-error"
    assert post(r"\sin(\beta)", {}).json()["error"]["code"] == "unsupported-syntax"
    err = post(r"1 + e^{-\beta x}", {}).json()["error"]
    assert err["code"] == "undeclared-variable"
    assert err["details"][0]["reason"] == "x"
    err = post(r"1 + e^{-\beta x}", {"x": None}).json()["error"]
    assert err["code"] == "missing-parameter-value"
    assert post("1", {}, temperature=-1).json()["error"]["code"] == "domain-error"
    r = post("1", {}, unknown=1)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid-request"


@settings(max_examples=15, deadline=None)
@given(
    eps=st.floats(min_value=0.1, max_value=10),
    t=st.floats(min_value=0.05, max_value=20),
)
def test_two_level_matches_closed_form(eps: float, t: float) -> None:
    r = post(r"1 + e^{-\beta \epsilon}", {"epsilon": eps}, temperature=t)
    th = r.json()["thermodynamics"]
    x = eps / t
    assert math.isclose(th["u"]["value"], eps / (math.exp(x) + 1), rel_tol=1e-6, abs_tol=1e-9)
    cv = x * x / (4 * math.cosh(x / 2) ** 2)
    assert math.isclose(th["cv"]["value"], cv, rel_tol=1e-6, abs_tol=1e-9)
    # S = (U − F)/T
    s = (th["u"]["value"] - th["f"]["value"]) / t
    assert math.isclose(th["s"]["value"], s, rel_tol=1e-6, abs_tol=1e-9)


def test_displayed_expressions_match_values() -> None:
    # 표시용 식은 따로 정리해 조립하므로, 그 식에 값을 넣으면 계산한 값과 같아야 한다.
    from sympy.parsing.latex import parse_latex

    r = post(r"(2\cosh(\beta\mu B))^N", {"mu": 1.0, "B": 0.5, "N": 3}, temperature=2.0)
    th = r.json()["thermodynamics"]
    subs = {"beta": 0.5, "mu": 1.0, "B": 0.5, "N": 3}
    for key in ("f", "u", "s", "cv"):
        expr = parse_latex(th[key]["expression_latex"].replace(r"\log", r"\ln"))
        value = float(expr.subs({s: subs[s.name] for s in expr.free_symbols}).evalf())
        assert math.isclose(value, th[key]["value"], rel_tol=1e-9), key


def test_entropy_shown_as_beta_u_plus_ln_z(monkeypatch) -> None:
    # 통째로 정리하면 log((e^{βε}+1)e^{-βε}) 꼴이 나왔다. S = βU + ln Z로 조립해 보여 준다.
    monkeypatch.delenv("SYMBOLIC_URL", raising=False)  # 아래 항 순서는 SymPy의 표시 규칙이다.
    th = post(r"1 + e^{-\beta \epsilon}", {"epsilon": 1.0}).json()["thermodynamics"]
    assert th["s"]["expression_latex"] == (
        r"\frac{\beta \epsilon}{e^{\beta \epsilon} + 1}"
        r" + \log{\left(1 + e^{- \beta \epsilon} \right)}"
    )


EXAMPLES = [
    (r"1 + e^{-\beta \epsilon}", {"epsilon": 1}),
    (r"\frac{1}{2\sinh(\beta\hbar\omega/2)}", {"hbar": 1, "omega": 1}),
    (
        r"\frac{V^N}{N!} \left(\frac{2\pi m}{\beta h^2}\right)^{3N/2}",
        {"V": 1, "N": 50, "m": 1, "h": 1},
    ),
    (r"(2\cosh(\beta\mu B))^N", {"mu": 1, "B": 1, "N": 20}),
    (r"\left(\frac{1}{2\sinh(\beta\epsilon/2)}\right)^{3N}", {"epsilon": 1, "N": 10}),
    (r"(2\cosh(\beta J))^N + (2\sinh(\beta J))^N", {"J": 1, "N": 8}),
    (r"\sum_{n=0}^{\infty} e^{-\beta\hbar\omega(n+1/2)}", {"hbar": 1, "omega": 1}),
]


def checks_by_code(latex: str, params: dict) -> dict:
    return {c["code"]: c for c in post(latex, params).json()["checks"]}


@pytest.mark.parametrize(("latex", "params"), EXAMPLES)
def test_examples_pass_all_checks(latex: str, params: dict) -> None:
    checks = checks_by_code(latex, params)
    assert len(checks) == 6
    assert all(c["status"] != "fail" for c in checks.values()), checks


def test_two_level_low_t_entropy() -> None:
    check = checks_by_code(r"1 + e^{-\beta \epsilon}", {"epsilon": 1})["low-t-entropy"]
    assert check["status"] == "pass"
    assert "기대값 0" in check["detail"]


def test_ideal_gas_equipartition() -> None:
    latex, params = EXAMPLES[2]
    check = checks_by_code(latex, params)["high-t-equipartition"]
    assert check["status"] == "pass"
    assert "기대값 75" in check["detail"]


def test_negative_cv_fails() -> None:
    curves = {
        "temperature": [1.0, 2.0, 3.0],
        "f": [0.0, -1.0, -2.0],
        "u": [0.0, 1.0, 2.0],
        "s": [1.0, 1.0, 1.0],
        "cv": [1.0, -0.5, 1.0],
    }
    rec = {"type": "none", "inferred": None, "notice": None}
    result = {c["code"]: c for c in checks.run_checks(curves, rec, lambda t: {})}
    assert result["cv-nonnegative"]["status"] == "fail"
    assert "T = 2" in result["cv-nonnegative"]["detail"]
    # 평가 함수가 실패하는 점검은 skip이 되고, 나머지는 그대로 판정된다.
    assert result["cv-matches-du-dt"]["status"] == "skip"
    assert result["u-increasing"]["status"] == "pass"
    assert result["low-t-entropy"]["status"] == "skip"


IDEAL_GAS = r"\frac{V^N}{N!} \left(\frac{2\pi m}{\beta h^2}\right)^{3N/2}"


def test_macroscopic_n_matches_sackur_tetrode() -> None:
    # N = 아보가드로 수에서도 N!을 정확히 계산하지 않고(ln Γ) 빨리 끝나야 한다.
    import time

    n, t, m, h = 6.022e23, 1.0, 1.0, 1.0
    params = {"V": 2 * n, "N": n, "m": m, "h": h}  # 밀도 N/V = 1/2로 고정
    start = time.perf_counter()
    r = post(IDEAL_GAS, params, temperature=t)
    elapsed = time.perf_counter() - start
    assert r.status_code == 200
    assert elapsed < 2.0
    s = r.json()["thermodynamics"]["s"]
    lam = h / math.sqrt(2 * math.pi * m * t)
    expected = math.log(2 / lam**3) + 2.5  # ln(V/(Nλ³)) + 5/2
    assert math.isclose(s["per_particle"], expected, rel_tol=1e-9)
    assert math.isclose(s["value"] / n, expected, rel_tol=1e-9)


def test_per_particle_only_for_particle_count() -> None:
    th = post(IDEAL_GAS, {"V": 1, "N": 50, "m": 1, "h": 1}).json()["thermodynamics"]
    assert math.isclose(th["cv"]["per_particle"], 1.5, rel_tol=1e-12)
    assert math.isclose(th["u"]["per_particle"] * 50, th["u"]["value"], rel_tol=1e-12)
    th = post(r"1 + e^{-\beta \epsilon}", {"epsilon": 1.0}).json()["thermodynamics"]
    assert "per_particle" not in th["u"]
