"""把已經跑過的結果重新畫成地圖 HTML，不用再呼叫 Claude、不花訂閱額度

執行方式（在專案根目錄）：
    python3 scripts/render_run.py runs/20261210-143015-request_basic.json
    python3 scripts/render_run.py experiments/results/20261210-145815/raw.json   # 每個情境各輸出一個 HTML
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from planner.data import load_places, load_transport  # noqa: E402
from planner.render import render_html  # noqa: E402
from planner.validator import validate  # noqa: E402


def rebuild(request, saved, places, transport):
    """用目前的規則重新檢查一次行程，補齊畫圖需要的資料"""
    validation = validate(saved["itinerary"], request, places, transport)
    unresolved = saved.get("unresolved")
    if unresolved is None:
        unresolved = list(saved.get("conflicts", [])) + [e["message"] for e in validation["errors"]]
    return {
        "itinerary": saved["itinerary"],
        "validation": validation,
        "unresolved": unresolved,
        "status": "ok" if not unresolved else "unresolved",
        "revisions": saved.get("revisions", 0),
        "llm_calls": saved.get("llm_calls", 0),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", help="runs/ 裡的紀錄，或 experiments/results/ 裡的 raw.json")
    args = parser.parse_args()

    path = Path(args.path)
    data = json.loads(path.read_text(encoding="utf-8"))
    places, transport = load_places(), load_transport()

    if isinstance(data, list):
        config = json.loads((ROOT / "experiments" / "scenarios.json").read_text(encoding="utf-8"))
        scenarios = {s["id"]: s for s in config["scenarios"]}
        for row in data:
            if "itinerary" not in row:
                continue
            request = {**config["base"], **scenarios[row["scenario"]]["request"]}
            out = path.parent / f"{row['scenario']}.html"
            out.write_text(render_html(rebuild(request, row, places, transport), request, places), encoding="utf-8")
            print(out)
    else:
        out = path.with_suffix(".html")
        out.write_text(render_html(rebuild(data["request"], data, places, transport), data["request"], places), encoding="utf-8")
        print(out)


if __name__ == "__main__":
    main()
