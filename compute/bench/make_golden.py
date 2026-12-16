"""골든 데이터 생성. 예제마다 현재 엔진의 열역학량 값과 곡선 전체를
`tests/golden/<id>.json`에 저장한다.

실행(compute 폴더에서): `.venv/bin/python -m bench.make_golden`
엔진 경로를 바꾸는 작업은 이 파일을 다시 만들지 않고 `tests/test_golden.py`로 대조한다.
값이 일부러 바뀌는 변경(버그 수정 등)일 때만 다시 만들고, 그 이유를 PR에 적는다.
"""

import json
from pathlib import Path

from app import engine
from bench.examples import EXAMPLES

GOLDEN_DIR = Path(__file__).resolve().parent.parent / "tests" / "golden"
KEYS = ("f", "u", "s", "cv")


def golden(ex: dict) -> dict:
    result = engine.derive(ex["latex"], ex["variable"], ex["params"], ex["temperature"], None)
    return {
        "input": {k: ex[k] for k in ("latex", "variable", "params", "temperature")},
        "values": {k: result["thermodynamics"][k]["value"] for k in KEYS},
        "curves": result["curves"],
    }


def main() -> None:
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    for ex in EXAMPLES:
        path = GOLDEN_DIR / f"{ex['id']}.json"
        path.write_text(json.dumps(golden(ex), ensure_ascii=False, indent=1) + "\n")
        print(path.name)


if __name__ == "__main__":
    main()
