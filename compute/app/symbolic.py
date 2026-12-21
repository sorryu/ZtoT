"""Haskell symbolic 모듈의 열역학량·공액량 유도 호출.

환경 변수 `SYMBOLIC_URL`이 있을 때만 쓴다. 비어 있거나, 식을 식 트리로 바꿀 수 없거나,
응답이 없거나 실패하면 `None`을 돌려주고, 호출한 쪽(`engine.derive`)은 SymPy 경로로 계산한다.
어느 경로였는지는 응답에 넣지 않고 로그로만 남긴다.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request

import sympy as sp

from . import exprtree

log = logging.getLogger("ztot.compute.symbolic")

KEYS = ("f", "u", "s", "cv")
TIMEOUT = 2.0  # 초. 로컬 측정으로 예제 7개의 왕복은 2~9 ms.


def derive(ln_z: sp.Expr, temp_name: str) -> tuple[dict[str, sp.Expr], dict[str, str]] | None:
    """닫은 ln Z에서 F·U·S·Cv 식(수치 평가용)과 표시용 LaTeX. 쓸 수 없으면 None."""
    data = _request("derive", ln_z, temp_name)
    if data is None:
        return None
    try:
        exprs = {k: exprtree.from_tree(data[k]) for k in KEYS}
        latex = {k: str(data["display_latex"][k]) for k in KEYS}
    except (ValueError, KeyError, TypeError) as exc:
        log.warning("symbolic 응답 오류, SymPy 경로로 계산: %s", _reason(exc))
        return None
    log.info("symbolic 경로로 계산")
    return exprs, latex


def conjugates(
    ln_z: sp.Expr, temp_name: str, signs: dict[str, int], volume: str | None
) -> tuple[dict[str, tuple[sp.Expr, str]], dict[str, tuple[sp.Expr, str]]] | None:
    data = _request("conjugates", ln_z, temp_name, signs=signs, volume=volume)
    if data is None:
        return None

    def quantities(key: str) -> dict[str, tuple[sp.Expr, str]]:
        return {
            name: (exprtree.from_tree(item["expr"]), item["latex"])
            for name, item in data[key].items()
        }

    try:
        return quantities("conjugates"), quantities("derived")
    except (AttributeError, ValueError, KeyError, TypeError) as exc:
        log.warning("symbolic 공액량 응답 오류, SymPy 경로로 계산: %s", _reason(exc))
        return None


def _request(endpoint: str, ln_z: sp.Expr, temp_name: str, **extra) -> dict | None:
    url = os.environ.get("SYMBOLIC_URL", "").strip().rstrip("/")
    if not url:
        return None
    try:
        tree = exprtree.to_tree(exprtree.factorial_to_gamma(ln_z))
    except ValueError as exc:
        log.info("symbolic 건너뜀(식 트리로 바꿀 수 없음): %s", exc)
        return None

    body = json.dumps({"ln_z": tree, "temperature_variable": temp_name, **extra}).encode()
    req = urllib.request.Request(
        f"{url}/internal/v1/{endpoint}",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            data = json.load(res)
        if not isinstance(data, dict):
            raise ValueError("JSON 객체가 아닙니다.")
        return data
    except (OSError, ValueError, KeyError, TypeError) as exc:
        # urllib.error.URLError·HTTPError·TimeoutError는 OSError의 하위 클래스다.
        log.warning("symbolic 실패, SymPy 경로로 계산: %s", _reason(exc))
        return None


def _reason(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    return f"{type(exc).__name__}: {exc}"
