"""계산 결과가 열역학적으로 말이 되는지 수치로 점검한다.

S = β(U − F)로 조립하므로 F = U − TS는 항상 참이라 점검하지 않는다. 각 점검은 독립이며,
점검 하나가 예외를 내도 나머지와 전체 계산에는 영향을 주지 않는다(그 점검은 skip).
"""

from __future__ import annotations

import math
from collections.abc import Callable

Evaluate = Callable[[float], dict[str, float]]

# 수치 미분 대조: 곡선 격자에서 이만큼 건너뛰며 점을 골라, 그 점에서 따로 중앙차분한다.
DERIVATIVE_SAMPLES = 20
DERIVATIVE_STEP = 1e-5  # 상대 간격 h = 1e-5·T
DERIVATIVE_RTOL = 1e-3
LOW_T_FACTOR = 0.02  # 저온 엔트로피를 볼 온도 = 0.02 × 최소 준위 간격


def run_checks(curves: dict, recognition: dict, evaluate: Evaluate) -> list[dict]:
    """점검 목록을 돌려준다. 원소: {code, label, status: pass|fail|skip, detail}."""
    checks = [
        ("cv-matches-du-dt", "C_V = ∂U/∂T", lambda: _derivative(curves, evaluate, "cv", "u", 1)),
        ("s-matches-df-dt", "S = −∂F/∂T", lambda: _derivative(curves, evaluate, "s", "f", -1)),
        ("cv-nonnegative", "열용량 C_V ≥ 0", lambda: _cv_nonnegative(curves)),
        ("u-increasing", "U가 T에 대해 감소하지 않음", lambda: _u_increasing(curves)),
        ("low-t-entropy", "저온 S → ln g₀", lambda: _low_t_entropy(recognition, evaluate)),
        (
            "high-t-equipartition",
            "에너지 등분배 C_V = f/2",
            lambda: _equipartition(curves, recognition),
        ),
    ]
    out = []
    for code, label, run in checks:
        try:
            status, detail = run()
        except Exception as exc:  # 점검 실패가 계산 결과를 막지 않게 한다
            status, detail = "skip", f"점검 중 오류: {type(exc).__name__}"
        out.append({"code": code, "label": label, "status": status, "detail": detail})
    return out


def _tol(scale: float) -> float:
    return max(1e-6 * abs(scale), 1e-9)


def _derivative(curves: dict, evaluate: Evaluate, target: str, source: str, sign: int):
    """target = sign · ∂source/∂T를 격자 내부 점에서 중앙차분으로 대조한다."""
    grid = curves["temperature"]
    if len(grid) < 3:
        return "skip", "곡선 점이 3개 미만입니다."
    stride = max(1, (len(grid) - 2) // DERIVATIVE_SAMPLES)
    indices = range(1, len(grid) - 1, stride)
    scale = max(abs(v) for v in curves[target])
    worst, worst_t = 0.0, grid[1]
    for i in indices:
        t = grid[i]
        h = DERIVATIVE_STEP * t
        numeric = sign * (evaluate(t + h)[source] - evaluate(t - h)[source]) / (2 * h)
        err = abs(numeric - curves[target][i]) / max(abs(curves[target][i]), 1e-6 * scale, 1e-12)
        if err > worst:
            worst, worst_t = err, t
    status = "pass" if worst <= DERIVATIVE_RTOL else "fail"
    return status, f"최대 상대 오차 {worst:.2g} (T = {worst_t:.4g})"


def _cv_nonnegative(curves: dict):
    cv, grid = curves["cv"], curves["temperature"]
    i = min(range(len(cv)), key=lambda k: cv[k])
    tol = _tol(max(abs(v) for v in cv))
    status = "pass" if cv[i] >= -tol else "fail"
    return status, f"최솟값 {cv[i]:.4g} (T = {grid[i]:.4g})"


def _u_increasing(curves: dict):
    u, grid = curves["u"], curves["temperature"]
    steps = [u[k + 1] - u[k] for k in range(len(u) - 1)]
    if not steps:
        return "skip", "곡선 점이 2개 미만입니다."
    i = min(range(len(steps)), key=lambda k: steps[k])
    tol = _tol(max(abs(v) for v in u))
    status = "pass" if steps[i] >= -tol else "fail"
    return status, f"가장 작은 증가량 {steps[i]:.4g} (T = {grid[i]:.4g} → {grid[i + 1]:.4g})"


def _levels_and_count(recognition: dict):
    """유형 A면 (levels, 1), 유형 C의 단일 입자가 A면 (levels, N). 아니면 None."""
    kind = recognition.get("type")
    inferred = recognition.get("inferred") or {}
    if kind == "A":
        return inferred["levels"], 1
    if kind == "C" and inferred["single_particle"]["type"] == "A":
        return inferred["single_particle"]["inferred"]["levels"], inferred["particle_count"]
    return None


def _low_t_entropy(recognition: dict, evaluate: Evaluate):
    found = _levels_and_count(recognition)
    if found is None:
        return "skip", "준위 구조(유형 A)를 인식하지 못했습니다."
    levels, count = found
    energies = [lv["energy"] for lv in levels]
    gaps = [b - a for a, b in zip(energies, energies[1:]) if b - a > 0]
    if not gaps:
        return "skip", "준위 간격을 구할 수 없습니다."
    t = LOW_T_FACTOR * min(gaps)
    expected = count * math.log(levels[0]["degeneracy"])
    s = evaluate(t)["s"]
    status = "pass" if abs(s - expected) <= max(1e-6, 1e-6 * abs(expected)) else "fail"
    return status, f"T = {t:.4g}에서 S = {s:.6g}, 기대값 {expected:.6g}"


def _equipartition(curves: dict, recognition: dict):
    kind = recognition.get("type")
    inferred = recognition.get("inferred") or {}
    if kind == "B":
        dof, count = inferred["degrees_of_freedom"], 1
    elif kind == "C" and inferred["single_particle"]["type"] == "B":
        dof = inferred["single_particle"]["inferred"]["degrees_of_freedom"]
        count = inferred["particle_count"]
    else:
        return "skip", "이차 자유도 구조(유형 B)를 인식하지 못했습니다."
    expected = count * dof / 2
    worst = max(abs(v - expected) for v in curves["cv"])
    status = "pass" if worst <= max(1e-9, 1e-6 * abs(expected)) else "fail"
    return status, f"기대값 {expected:.6g}, 최대 차이 {worst:.2g}"
