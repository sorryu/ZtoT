import math

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.units import CONSTANTS

client = TestClient(app)
PATH = "/internal/v1/derivations"
KB = CONSTANTS["k_B"]


def request(expression, parameters, specs, **options):
    return {
        "partition_function": expression,
        "temperature_variable": "beta",
        "temperature": 300,
        "temperature_range": {"min": 299, "max": 301, "points": 3},
        "parameters": parameters,
        "units": {
            "mode": "physical",
            "parameters": {
                name: {"dimension": dim, "unit": unit} for name, (dim, unit) in specs.items()
            },
            **options,
        },
    }


def analyze(body):
    response = client.post(PATH, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_two_level_and_reduced_compatibility():
    body = request(r"1+e^{-\beta\epsilon}", {"epsilon": 25}, {"epsilon": ("energy", "meV")})
    out = analyze(body)
    x = 25e-3 * 1.602176634e-19 / (KB * 300)
    expected = KB * x**2 * math.exp(x) / (1 + math.exp(x)) ** 2
    assert out["thermodynamics"]["cv"]["value"] == pytest.approx(expected, rel=1e-12, abs=0)
    assert out["curves"]["cv"][1] == out["thermodynamics"]["cv"]["value"]
    assert out["recognition"]["inferred"]["levels"][1]["energy"] == pytest.approx(x * 300)
    assert out["units"]["reference_status"] == "unverified"

    body["units"] = {"mode": "reduced"}
    explicit = analyze(body)
    del body["units"]
    assert analyze(body) == explicit


def test_oscillator_molar_heat_capacity_and_mass_conversion():
    body = request(
        r"\frac{1}{2\sinh(\beta\epsilon/2)}",
        {"epsilon": 1600},
        {"epsilon": ("energy", "cm⁻¹")},
        basis="mole",
        particle_count=1,
    )
    body["temperature"] = 298.15
    x = 1600 * 100 * CONSTANTS["h"] * CONSTANTS["c"] / (KB * 298.15)
    expected = CONSTANTS["N_A"] * KB * x**2 * math.exp(x) / math.expm1(x) ** 2
    heat = analyze(body)["thermodynamics"]["cv"]
    assert heat["value"] == pytest.approx(expected, rel=1e-12)
    assert heat["unit"] == "J/K/mol"
    body["units"].update(basis="mass", molar_mass_kg_per_mol=0.028)
    assert analyze(body)["thermodynamics"]["cv"]["value"] == pytest.approx(expected / 0.028)
    del body["units"]["molar_mass_kg_per_mol"]
    assert client.post(PATH, json=body).json()["error"]["code"] == "invalid-request"


def test_ideal_gas_si_pressure_conjugate():
    body = request(
        r"\frac{V^N}{N!}\left(\frac{2\pi m}{\beta h^2}\right)^{3N/2}",
        {"V": 1, "N": 100, "m": 4.65e-26, "h": CONSTANTS["h"]},
        {
            "V": ("volume", "L"),
            "N": ("dimensionless", "1"),
            "m": ("mass", "kg"),
            "h": ("action", "J·s"),
        },
    )
    out = analyze(body)
    pressure = next(value for value in out["conjugates"] if value["role"] == "pressure")
    assert pressure["value"] == pytest.approx(100 * KB * 300 / 1e-3, rel=1e-12, abs=0)
    assert pressure["unit"] == "Pa"
    assert out["curves"]["p"][1] == pressure["value"]
    assert out["derived"]["cp"]["value"] == pytest.approx(250 * KB, rel=1e-12, abs=0)


def test_equivalent_pressure_and_molar_energy_units():
    body = request(
        r"1+e^{-\beta PV}+e^{-\beta E n}",
        {"P": 1e5, "V": 1e-26, "E": 1000, "n": 1e-24},
        {
            "P": ("pressure", "Pa"),
            "V": ("volume", "m³"),
            "E": ("molar_energy", "J/mol"),
            "n": ("amount", "mol"),
        },
    )
    body["parameter_roles"] = {"V": "none"}
    expected = analyze(body)["thermodynamics"]["u"]["value"]
    body["parameters"].update(P=1, E=1)
    body["units"]["parameters"]["P"]["unit"] = "bar"
    body["units"]["parameters"]["E"]["unit"] = "kJ/mol"
    assert analyze(body)["thermodynamics"]["u"]["value"] == expected


@pytest.mark.parametrize(
    ("expr", "spec", "code"),
    [
        (r"1+e^{-\beta P}", {}, "dimension-unknown"),
        (r"1+e^{-\beta P}", {"P": ("pressure", "Pa")}, "dimension-mismatch"),
        (r"1+P-P", {"P": ("pressure", "Pa")}, "dimension-mismatch"),
    ],
)
def test_dimension_errors_include_a_reason(expr, spec, code):
    response = client.post(PATH, json=request(expr, {"P": 1}, spec))
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["details"][0]["reason"]
