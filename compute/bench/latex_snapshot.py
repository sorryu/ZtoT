"""예제 7개의 표시용 LaTeX 스냅숏: 지금의 SymPy 경로와 Haskell symbolic을 나란히 적는다.

실행(compute 폴더에서, symbolic이 떠 있을 때): `.venv/bin/python -m bench.latex_snapshot`
결과는 `bench/latex-snapshot.md`. 두 경로의 글자 모양은 같을 필요가 없고, PR에서 눈으로 검토한다.
값이 같은지는 `tests/test_symbolic_parity.py`가 본다.
"""

import os
from pathlib import Path

import httpx
import sympy as sp

from app import engine, exprtree
from bench.examples import EXAMPLES

URL = os.environ.get("SYMBOLIC_URL", "http://127.0.0.1:8002").rstrip("/")
OUT = Path(__file__).resolve().parent / "latex-snapshot.md"
KEYS = ("f", "u", "s", "cv")
NAMES = {"f": "F", "u": "U", "s": "S", "cv": "C_V"}


def main() -> None:
    lines = [
        "# 표시용 LaTeX 스냅숏 (SymPy vs Haskell)",
        "",
        "`python -m bench.latex_snapshot`로 만든다.",
        "값은 `tests/test_symbolic_parity.py`가 검사한다.",
        "",
    ]
    for ex in EXAMPLES:
        sympy_out = engine.derive(
            ex["latex"], ex["variable"], ex["params"], ex["temperature"], None
        )
        parsed = engine.parse(ex["latex"], ex["variable"], ex["params"])
        z = engine._close_sums(
            engine._close_integrals(engine._to_beta(parsed["expr"], parsed["temp_name"]))
        )
        ln_z = sp.expand_log(sp.log(z), force=True)
        res = httpx.post(
            f"{URL}/internal/v1/derive",
            json={
                "ln_z": exprtree.to_tree(exprtree.factorial_to_gamma(ln_z)),
                "temperature_variable": parsed["temp_name"],
            },
            timeout=30.0,
        )
        res.raise_for_status()
        haskell = res.json()["display_latex"]
        lines += [f"## {ex['id']}", "", f"Z = ${ex['latex']}$", ""]
        for key in KEYS:
            lines += [
                f"- ${NAMES[key]}$",
                f"  - SymPy: ${sympy_out['thermodynamics'][key]['expression_latex']}$",
                f"  - Haskell: ${haskell[key]}$",
            ]
        lines.append("")
    OUT.write_text("\n".join(lines))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
