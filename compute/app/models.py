"""Z와 맞는 계 하나를 고른다(형태 목록 맞추기).

Z는 에너지 준위와 겹침수까지만 정하므로 계를 유일하게 정할 수 없다. 여기서 고르는 계는
"이 Z를 만드는 계 하나"이고, Rust 샘플러가 그 계로 표본을 뽑아 평균 에너지를 U와 비교해
맞는지 확인한다.

돌려주는 값: {"id", "label", "description", "parameters"} 또는 None.
- hard-sphere-gas: Z ∝ (V − N·b)^N · β^(−fN/2) · e^(β·c) → 배제 부피 b를 갖고 서로 부딪치는 입자 N개
  (c ≠ 0이면 평균장 인력이 있는 반데르발스 기체, f = 1이면 1차원 강체 막대 기체)
- ising-1d: Z = a^N + b^N, a ± b = 2e^(±βJ) → 고리 모양 1차원 이징 N스핀(결합 J, 외부장 없음)
- paramagnet: 독립 입자 N개, 단일 입자 준위 2개 → 2상태 스핀 N개
- oscillators: 간격이 같은 겹침 없는 준위 사다리(계 하나 또는 독립 입자 N개) → 양자 조화진동자
- ideal-gas: 독립 입자 N개, 단일 입자 이차 자유도 f = 1·2·3 → f차원 단원자 이상기체
- levels: 그 밖의 준위 목록(계 하나 또는 독립 입자 N개) → 준위 사이를 오가는 양자계
- quadratic: 이차 자유도 f인 계 하나 → 고전 진동 모드
- energy-approx: 위 어느 것도 아니면 계 그림 없이 에너지 분포를 평균 U, 분산 T²Cv인 정규분포로 근사
"""

from __future__ import annotations

import math

import sympy as sp

BETA = sp.Symbol("beta", positive=True)
CAVEAT = "같은 Z를 갖는 다른 계도 있을 수 있습니다. 이 그림은 그중 하나입니다."


def infer(z: sp.Expr, subs: dict, recognition: dict) -> dict:
    try:
        model = _ising(z, subs) or _hard_spheres(z, subs) or _from_recognition(recognition)
    except Exception:
        model = None
    return model or {
        "id": "energy-approx",
        "label": "에너지 요동 근사",
        "description": (
            "알려진 계의 형태와 맞지 않아 계 그림 없이, 열저장고와 닿은 계의 총 에너지를 "
            "평균 U, 분산 T²Cv인 정규분포로 근사해 보여 줍니다."
        ),
        "parameters": {},
    }


def _ising(z: sp.Expr, subs: dict) -> dict | None:
    terms = sp.Add.make_args(z)
    if len(terms) != 2:
        return None
    bases = []
    n_sym = None
    for term in terms:
        base, exp = term.as_base_exp()
        if not isinstance(exp, sp.Symbol) or exp not in subs:
            return None
        if n_sym is not None and exp != n_sym:
            return None
        n_sym = exp
        bases.append(base.subs(subs))
    n = subs[n_sym]
    if not (isinstance(n, sp.Integer) and n > 0):
        return None
    if any(b.free_symbols - {BETA} for b in bases):
        return None
    fa, fb = (sp.lambdify(BETA, b, "mpmath") for b in bases)
    couplings = []
    for beta in (0.7, 1.3):
        a, b = float(fa(beta)), float(fb(beta))
        if abs(b) > abs(a):
            a, b = b, a
        if a + b <= 0 or a - b <= 0:
            return None
        j_plus = math.log((a + b) / 2) / beta
        j_minus = -math.log((a - b) / 2) / beta
        if not math.isclose(j_plus, j_minus, rel_tol=1e-9, abs_tol=1e-12):
            return None
        couplings.append(j_plus)
    j = round(couplings[0], 12)
    if j == 0 or not math.isclose(j, couplings[1], rel_tol=1e-9):
        return None
    kind = "강자성" if j > 0 else "반강자성"
    return {
        "id": "ising-1d",
        "label": f"1차원 이징 고리 (스핀 {int(n)}개, J = {j:g}, {kind})",
        "description": (
            "Z = λ₊^N + λ₋^N 꼴이고 λ₊ ± λ₋ = 2e^(±βJ)라서, 이웃한 스핀끼리 에너지 −J·sᵢsᵢ₊₁로 "
            "묶인 고리로 보았습니다. 스핀 배치는 메트로폴리스 방법으로 "
            "한 프레임에 한 번씩 훑어 바꿉니다. " + CAVEAT
        ),
        "parameters": {"N": int(n), "J": j},
    }


def _hard_spheres(z: sp.Expr, subs: dict) -> dict | None:
    """Z 안의 (V − N·b)^N 인자를 배제 부피로 읽고, U = fN/(2β) − c 꼴인지 확인한다."""
    found = None
    for node in sp.preorder_traversal(z):
        if not isinstance(node, sp.Pow) or not isinstance(node.exp, sp.Symbol):
            continue
        n_sym = node.exp
        if n_sym not in subs or not node.base.has(n_sym):
            continue
        slope = sp.diff(node.base, n_sym)
        if slope.has(n_sym):
            continue
        volume = node.base.subs(n_sym, 0).subs(subs)
        b = (-slope).subs(subs)
        if volume.is_number and b.is_number and b > 0:
            found = (n_sym, float(volume), float(b))
            break
    if found is None:
        return None
    n_sym, volume, b = found
    n = subs[n_sym]
    if not (isinstance(n, sp.Integer) and n > 0) or volume <= int(n) * b:
        return None
    n = int(n)

    # 먼저 ln을 펼쳐 미분해 ln N! 항을 없앤다. 큰 N에서 N!을 정확히 계산하지 않게 한다.
    ln_z = sp.expand_log(sp.log(z), force=True)
    fu = sp.lambdify(BETA, -sp.diff(ln_z, BETA).subs(subs), "mpmath")
    u1, u2, u_half = (float(fu(beta)) for beta in (1.0, 2.0, 0.5))
    kinetic = 2 * (u1 - u2)  # fN/2
    shift = u1 - kinetic  # 위치에너지(상수)
    if not math.isclose(2 * kinetic + shift, u_half, rel_tol=1e-9, abs_tol=1e-9):
        return None
    f = round(2 * kinetic / n, 9)
    if f not in (1.0, 2.0, 3.0):
        return None
    # 실제로 입자가 차지하는 비율. 반데르발스 b는 3차원에서 입자 부피의 4배, 2차원에서 넓이의 2배다.
    packing = n * b / volume / {1.0: 1, 2.0: 2, 3.0: 4}[f]
    dim = int(f)
    if f == 1.0:
        name = "1차원 강체 막대 기체"
    elif shift != 0:
        name = "반데르발스 기체"
    else:
        name = "강체구 기체"
    u_text = ("N" if dim == 1 else f"{dim}N") + "/(2β)"
    if shift:
        u_text += f" {'−' if shift < 0 else '+'} {abs(shift):g}"
    attraction = (
        f"인력은 평균장이라 모든 배치에서 에너지를 똑같이 {shift:g}만큼 옮기므로 그림에는 힘으로 "
        "나타나지 않습니다. "
        if shift != 0
        else ""
    )
    return {
        "id": "hard-sphere-gas",
        "label": f"{name} ({dim}차원, 입자 {n}개, 점유율 {packing:.0%})",
        "description": (
            f"Z에 (V − N·b)^N 인자가 있어 입자마다 부피 b를 차지해 서로 겹치지 못하는(부딪치는) "
            f"기체로 보았고, U = {u_text}이라 "
            f"운동 자유도는 입자당 {dim}개입니다. 프레임마다 총 운동에너지를 볼츠만 분포에서 뽑고, "
            "그 사이에는 입자들이 탄성 충돌하며 에너지를 주고받습니다. " + attraction + CAVEAT
        ),
        "parameters": {"N": n, "f": f, "packing": packing, "shift": shift},
    }


def _from_recognition(rec: dict) -> dict | None:
    kind = rec.get("type")
    inferred = rec.get("inferred")
    if kind == "C":
        count = inferred["particle_count"]
        single = inferred["single_particle"]
        if single["type"] == "A":
            levels = single["inferred"]["levels"]
            if len(levels) == 2 and all(lv["degeneracy"] == 1 for lv in levels):
                lo, hi = levels[0]["energy"], levels[1]["energy"]
                symmetric = math.isclose(lo, -hi, abs_tol=1e-12)
                return {
                    "id": "paramagnet",
                    "label": (
                        f"자기장 속 스핀 1/2 {count}개 (상자성체)"
                        if symmetric
                        else f"독립 2준위 입자 {count}개"
                    ),
                    "description": (
                        f"단일 입자의 준위가 {lo:g}, {hi:g} 두 개뿐이라 "
                        "위·아래 두 상태를 갖는 스핀으로 "
                        "그렸습니다. 낮은 준위가 ↑(자기장과 나란함)입니다. "
                        "스핀끼리는 상호작용하지 않습니다. " + CAVEAT
                    ),
                    "parameters": {"N": count, "levels": [lo, hi]},
                }
            if _ladder(levels):
                return _oscillators(levels, count)
            return _generic_levels(levels, count)
        if single["type"] == "B":
            f = single["inferred"]["degrees_of_freedom"]
            if f in (1.0, 2.0, 3.0):
                return {
                    "id": "ideal-gas",
                    "label": f"{int(f)}차원 단원자 이상기체 ({count}개)",
                    "description": (
                        f"단일 입자 Z ∝ β^(−{f / 2:g})라서 운동에너지 p²/2m의 "
                        f"성분 {int(f)}개만 갖는 자유 입자로 "
                        "보았습니다. 상자 속 입자의 속력은 √E에 비례합니다. " + CAVEAT
                    ),
                    "parameters": {"N": count, "f": f},
                }
        return None
    if kind == "A":
        levels = inferred["levels"]
        if _ladder(levels):
            return _oscillators(levels, 1)
        return _generic_levels(levels, 1)
    if kind == "B":
        f = inferred["degrees_of_freedom"]
        return {
            "id": "quadratic",
            "label": f"고전 진동 모드 (이차 자유도 {f:g}개)",
            "description": (
                f"Z ∝ β^(−{f / 2:g})라서 에너지가 이차식 항 {f:g}개의 합인 "
                "고전계로 보았습니다(등분배). " + CAVEAT
            ),
            "parameters": {"f": f},
        }
    return None


def _ladder(levels: list[dict]) -> bool:
    if len(levels) < 5 or any(lv["degeneracy"] != 1 for lv in levels):
        return False
    es = [lv["energy"] for lv in levels]
    gap = es[1] - es[0]
    return gap > 0 and all(math.isclose(b - a, gap, rel_tol=1e-9) for a, b in zip(es, es[1:]))


def _oscillators(levels: list[dict], count: int) -> dict:
    gap = levels[1]["energy"] - levels[0]["energy"]
    who = "양자 조화진동자 하나" if count == 1 else f"독립 양자 조화진동자 {count}개"
    return {
        "id": "oscillators",
        "label": f"{who} (ħω = {gap:g})",
        "description": (
            f"준위가 간격 {gap:g}로 고르게 겹침 없이 이어져서 양자 조화진동자로 보았습니다. "
            "점이 있는 줄이 진동자의 양자수 n입니다. " + CAVEAT
        ),
        "parameters": {"N": count, "spacing": gap},
    }


def _generic_levels(levels: list[dict], count: int) -> dict:
    who = "양자계 하나" if count == 1 else f"독립 양자 입자 {count}개"
    return {
        "id": "levels",
        "label": f"에너지 준위 {len(levels)}개를 갖는 {who}",
        "description": (
            "Z가 g·e^(−βE) 항의 합이라 준위와 겹침수(g)를 그대로 읽어, 입자가 준위 사이를 오가는 "
            "양자계로 그렸습니다. " + CAVEAT
        ),
        "parameters": {"N": count},
    }
