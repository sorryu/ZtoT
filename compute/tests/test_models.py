"""계 추론(형태 목록 맞추기)."""

import pytest

from app import engine

ISING = r"(2\cosh(\beta J))^N + (2\sinh(\beta J))^N"
VDW = (
    r"\frac{(V-Nb)^N}{N!}\left(\frac{m}{2\pi\hbar^2\beta}\right)^{\frac{3N}{2}}"
    r"e^{\beta\frac{aN^2}{V}}"
)


@pytest.mark.parametrize(
    ("latex", "params", "model_id"),
    [
        (ISING, {"J": 1, "N": 8}, "ising-1d"),
        (r"(2\cosh(\beta\mu B))^N", {"mu": 1, "B": 1, "N": 20}, "paramagnet"),
        (r"\frac{1}{2\sinh(\beta\hbar\omega/2)}", {"hbar": 1, "omega": 1}, "oscillators"),
        (
            r"\frac{V^N}{N!} \left(\frac{2\pi m}{\beta h^2}\right)^{3N/2}",
            {"V": 1, "N": 50, "m": 1, "h": 1},
            "ideal-gas",
        ),
        (VDW, {"V": 100, "N": 10, "b": 1, "a": 1, "m": 1, "hbar": 1}, "hard-sphere-gas"),
        (
            r"\frac{(L-Nb)^N}{N!}\left(\frac{m}{2\pi\hbar^2\beta}\right)^{\frac{N}{2}}",
            {"L": 100, "N": 10, "b": 1, "m": 1, "hbar": 1},
            "hard-sphere-gas",
        ),
        (r"1 + e^{-\beta \epsilon}", {"epsilon": 1}, "levels"),
        (r"\beta^{-3/2}", {}, "quadratic"),
        (r"\log(1+\beta^{-1}) + 1", {}, "energy-approx"),
    ],
)
def test_model_id(latex, params, model_id):
    r = engine.derive(latex, "beta", params, 1.0, None)
    assert r["model"]["id"] == model_id


def test_ising_coupling_sign():
    r = engine.derive(ISING, "beta", {"J": -0.5, "N": 5}, 1.0, None)
    assert r["model"]["parameters"] == {"N": 5, "J": -0.5}


def test_not_ising_when_bases_mismatch():
    # a ± b가 2e^(±βJ) 꼴이 아니다
    r = engine.derive(
        r"(2\cosh(\beta J))^N + (\cosh(\beta J))^N", "beta", {"J": 1, "N": 4}, 1.0, None
    )
    assert r["model"]["id"] != "ising-1d"


def test_van_der_waals_parameters():
    params = {"V": 100, "N": 10, "b": 1, "a": 1, "m": 1, "hbar": 1}
    p = engine.derive(VDW, "beta", params, 1.0, None)["model"]["parameters"]
    assert p["f"] == 3.0
    assert p["packing"] == pytest.approx(10 * 1 / 100 / 4)
    assert p["shift"] == pytest.approx(-1.0)  # −aN²/V
