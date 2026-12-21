"""Physical analysis input, SI conversion, and dimensional validation."""

import math
import re
from typing import Literal

import sympy as sp
from pydantic import BaseModel, ConfigDict, Field

from .errors import ApiError

CONSTANTS = {"k_B": 1.380649e-23, "h": 6.62607015e-34, "c": 299792458.0, "N_A": 6.02214076e23}
SOURCE = "https://www.bipm.org/en/measurement-units/si-defining-constants/"
DIMENSIONS = {
    "dimensionless": (0, 0, 0, 0, 0, 0),
    "temperature": (0, 0, 0, 1, 0, 0),
    "energy": (1, 2, -2, 0, 0, 0),
    "volume": (0, 3, 0, 0, 0, 0),
    "pressure": (1, -1, -2, 0, 0, 0),
    "mass": (1, 0, 0, 0, 0, 0),
    "amount": (0, 0, 0, 0, 1, 0),
    "density": (1, -3, 0, 0, 0, 0),
    "molar_density": (0, -3, 0, 0, 1, 0),
    "molar_energy": (1, 2, -2, 0, -1, 0),
    "molar_mass": (1, 0, 0, 0, -1, 0),
    "length": (0, 1, 0, 0, 0, 0),
    "action": (1, 2, -1, 0, 0, 0),
    "frequency": (0, 0, -1, 0, 0, 0),
    "magnetic_field": (1, 0, -2, 0, 0, -1),
    "magnetic_moment": (0, 2, 0, 0, 0, 1),
    "boltzmann_constant": (1, 2, -2, -1, 0, 0),
}
ONE = DIMENSIONS["dimensionless"]
UNITS = {
    "dimensionless": {"1": 1},
    "temperature": {"K": 1},
    "energy": {"J": 1, "eV": 1.602176634e-19, "meV": 1.602176634e-22},
    "volume": {"m³": 1, "L": 1e-3, "cm³": 1e-6},
    "pressure": {"Pa": 1, "kPa": 1e3, "bar": 1e5},
    "mass": {"kg": 1, "g": 1e-3},
    "amount": {"mol": 1, "mmol": 1e-3},
    "density": {"kg/m³": 1, "g/cm³": 1e3},
    "molar_density": {"mol/m³": 1, "mol/L": 1e3},
    "molar_energy": {"J/mol": 1, "kJ/mol": 1e3},
    "molar_mass": {"kg/mol": 1, "g/mol": 1e-3},
    "length": {"m": 1, "cm": 1e-2, "nm": 1e-9},
    "action": {"J·s": 1},
    "frequency": {"Hz": 1, "s⁻¹": 1},
    "magnetic_field": {"T": 1},
    "magnetic_moment": {"J/T": 1},
    "boltzmann_constant": {"J/K": 1},
}


class Unit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dimension: str
    unit: str


class PhysicalUnits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["physical"]
    parameters: dict[str, Unit] = Field(default_factory=dict)
    constants: dict[Literal["k_B", "h", "c", "N_A"], float] = Field(default_factory=dict)
    basis: Literal["total", "particle", "mole", "mass"] = "total"
    particle_count: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    amount_mol: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    mass_kg: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    molar_mass_kg_per_mol: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    reference_state: str | None = Field(default=None, min_length=1, max_length=500)


class ReducedUnits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["reduced"]


def fail(code: str, field: str, reason: str):
    raise ApiError(code, reason, [{"position": None, "reason": f"{field}: {reason}"}])


def prepare(config: PhysicalUnits, parameters: dict, used: list[str]) -> tuple[dict, dict]:
    constants = CONSTANTS | config.constants
    for name, value in constants.items():
        if not math.isfinite(value) or value <= 0:
            fail("invalid-request", f"units.constants.{name}", "양의 유한한 SI 값이 필요합니다.")
    converted = {}
    for name in config.parameters.keys() - parameters.keys():
        fail("dimension-unknown", name, "값이 선언되지 않은 파라미터입니다.")
    for name in used:
        spec = config.parameters.get(name)
        value = parameters[name]
        if spec is None:
            fail("dimension-unknown", name, "차원과 단위를 선언해 주세요.")
        scale = UNITS.get(spec.dimension, {}).get(spec.unit)
        if spec.dimension == "energy":
            scale = {"K": constants["k_B"], "cm⁻¹": 100 * constants["h"] * constants["c"]}.get(
                spec.unit, scale
            )
        if scale is None:
            fail(
                "dimension-mismatch", name, f"{spec.dimension}에 쓸 수 없는 단위 {spec.unit}입니다."
            )
        if value is not None:
            converted[name] = value * scale
            if not math.isfinite(converted[name]) or (value != 0 and converted[name] == 0):
                fail("domain-error", name, "SI 단위로 표현할 수 있는 유한한 값이 필요합니다.")
        else:
            converted[name] = None
    return converted, constants


def check(expr: sp.Expr, config: PhysicalUnits) -> None:
    dimensions = {
        "T": DIMENSIONS["temperature"],
        "beta": tuple(-p for p in DIMENSIONS["energy"]),
        "e": ONE,
        "pi": ONE,
    }
    dimensions.update(
        {
            k: DIMENSIONS[v.dimension]
            for k, v in config.parameters.items()
            if v.dimension in DIMENSIONS
        }
    )

    def require(actual, expected, node):
        if any(sp.expand(a - b) != 0 for a, b in zip(actual, expected, strict=True)):
            fail(
                "dimension-mismatch", sp.sstr(node), "식의 항이나 인자의 차원이 일치하지 않습니다."
            )

    def dimension(node, bound):
        if node.is_Number or isinstance(node, sp.NumberSymbol) or node in (sp.I, sp.oo, -sp.oo):
            return ONE
        if node.is_Symbol:
            name = re.sub(r"_\{([A-Za-z0-9]+)\}$", r"_\1", node.name)
            result = bound.get(node, dimensions.get(name))
            if result is None:
                fail("dimension-unknown", str(node), "기호의 차원을 판정할 수 없습니다.")
            return result
        if isinstance(node, sp.Add):
            terms = [x for x in node.args if x != 0]
            dims = [dimension(x, bound) for x in terms]
            for other in dims[1:]:
                require(other, dims[0], node)
            return dims[0] if dims else ONE
        if isinstance(node, sp.Mul):
            return tuple(map(sum, zip(*(dimension(x, bound) for x in node.args), strict=True)))
        if isinstance(node, sp.Pow):
            base, power = node.args
            require(dimension(power, bound), ONE, power)
            dim = dimension(base, bound)
            if dim == ONE:
                return ONE
            power = sp.Rational(str(power)) if power.is_Float else power
            return tuple(p * power for p in dim)
        if isinstance(node, (sp.Sum, sp.Product)):
            local = bound | {lim[0]: ONE for lim in node.limits}
            for lim in node.limits:
                for endpoint in lim[1:]:
                    if endpoint not in (sp.oo, -sp.oo):
                        require(dimension(endpoint, local), ONE, endpoint)
            result = dimension(node.function, local)
            if isinstance(node, sp.Product):
                require(result, ONE, node)
            return result
        if node.func in (sp.exp, sp.log, sp.sinh, sp.cosh, sp.tanh, sp.factorial):
            require(dimension(node.args[0], bound), ONE, node)
            return ONE
        fail("dimension-unknown", sp.sstr(node), "이 연산의 차원을 판정할 수 없습니다.")

    require(dimension(expr, {}), ONE, expr)


ROLE_UNITS = {
    "pressure": ("volume", "Pa", False),
    "chemical_potential": ("dimensionless", "J/particle", False),
    "magnetization": ("magnetic_field", "J/T", True),
    "tension": ("length", "N", False),
}
THERMO_UNITS = {"f": "J", "u": "J", "s": "J/K", "cv": "J/K"}
DERIVED_UNITS = {"g": "J", "h": "J", "cp": "J/K", "kappa_t": "Pa⁻¹"}


def basis_divisor(config, constants, parameters, recognition, roles):
    if config.basis == "total":
        return 1.0
    particle_name = next((n for n, role in roles.items() if role == "chemical_potential"), "N")
    spec = config.parameters.get(particle_name)
    count = parameters.get(particle_name) if spec and spec.dimension == "dimensionless" else None
    if count is None and recognition["type"] == "C":
        count = recognition["inferred"]["particle_count"]
    molar_mass = config.molar_mass_kg_per_mol
    amount = config.amount_mol or (count / constants["N_A"] if count else None)
    if amount is None and config.mass_kg and molar_mass:
        amount = config.mass_kg / molar_mass
    if config.particle_count is not None:
        count = config.particle_count
        if config.amount_mol is None:
            amount = count / constants["N_A"]
    mass = config.mass_kg or (amount * molar_mass if amount and molar_mass else None)
    divisor = {
        "particle": count or (amount * constants["N_A"] if amount else None),
        "mole": amount,
        "mass": mass,
    }[config.basis]
    if divisor is None or not math.isfinite(divisor) or divisor <= 0:
        fail(
            "invalid-request",
            "units.basis",
            "요청한 기준의 입자 수·물질량·질량을 결정할 수 없습니다. "
            "질량과 물질량 사이 환산에는 몰질량이 필요합니다.",
        )
    return divisor


def apply(result, config, constants, parameters, roles, animation):
    k = constants["k_B"]
    divisor = (
        1
        if animation
        else basis_divisor(config, constants, parameters, result["recognition"], roles)
    )
    suffix = {"total": "", "particle": "/particle", "mole": "/mol", "mass": "/kg"}[config.basis]

    def scale(item, unit, factor, extensive):
        if extensive:
            factor /= divisor
            unit += suffix
        item["value"] = scaled(item["value"], factor)
        prefix = sp.latex(sp.Float(factor, 8))
        item["expression_latex"] = rf"{prefix}\left({item['expression_latex']}\right)"
        item.update(unit=unit, basis=config.basis if extensive else "intensive")

    def scaled(value, factor):
        if value is None:
            return None
        output = value * factor
        if not math.isfinite(output):
            fail("domain-error", "units.basis", "변환 결과가 유한하지 않습니다.")
        return output

    result["units"] = {
        "mode": "physical",
        "temperature": "K",
        "constants": constants,
        "constants_source": SOURCE,
        "constant_overrides": sorted(config.constants),
        "reference_state": config.reference_state,
        "reference_status": (
            "declared"
            if config.reference_state and config.reference_state.strip()
            else "unverified"
        ),
        "representative_energy": "K",
    }
    if animation:
        return
    if result["units"]["reference_status"] == "unverified":
        result["warnings"].append(
            {
                "code": "reference-state-unverified",
                "message": "정규화와 기준 상태를 확인할 수 없어 "
                "절대 자유에너지·엔트로피의 물성 검증을 보류합니다.",
            }
        )
    for key, item in result["thermodynamics"].items():
        scale(item, THERMO_UNITS[key], k, True)
        if "per_particle" in item:
            item["per_particle"] = scaled(item["per_particle"], k)
        result["curves"][key] = [scaled(x, k / divisor) for x in result["curves"][key]]
    for item in result.get("conjugates", []):
        _, label, extensive = ROLE_UNITS[item["role"]]
        scale(item, label, k, extensive)
    for key, item in result.get("derived", {}).items():
        scale(item, DERIVED_UNITS[key], 1 / k if key == "kappa_t" else k, key != "kappa_t")
    if "p" in result["curves"]:
        result["curves"]["p"] = [scaled(x, k) for x in result["curves"]["p"]]
