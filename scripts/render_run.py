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

from planner.data import city_data, normalize_request  # noqa: E402
from planner.plan_page import revalidate as rebuild  # noqa: E402
from planner.render import render_html  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", help="runs/ 裡的紀錄，或 experiments/results/ 裡的 raw.json")
    args = parser.parse_args()

    path = Path(args.path)
    data = json.loads(path.read_text(encoding="utf-8"))

    if isinstance(data, list):
        config = json.loads((ROOT / "experiments" / "scenarios.json").read_text(encoding="utf-8"))
        scenarios = {s["id"]: s for s in config["scenarios"]}
        for row in data:
            if "itinerary" not in row:
                continue
            request = normalize_request(row.get("request") or {**config["base"], **scenarios[row["scenario"]]["request"]})
            places, transport = city_data(request)
            out = path.parent / f"{row['scenario']}.html"
            out.write_text(render_html(rebuild(request, row, places, transport), request, places, transport=transport), encoding="utf-8")
            print(out)
    else:
        request = normalize_request(data["request"])
        places, transport = city_data(request)
        out = path.with_suffix(".html")
        out.write_text(render_html(rebuild(request, data, places, transport), request, places, transport=transport), encoding="utf-8")
        print(out)


if __name__ == "__main__":
    main()
