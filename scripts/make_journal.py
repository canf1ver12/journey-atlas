"""把跑過的行程做成手帳頁，並更新旅行地圖首頁

執行方式（在專案根目錄）：
    python3 scripts/make_journal.py runs/20261210-154104-request_basic.json
    python3 scripts/make_journal.py runs/20261210-154104-request_basic.json --diary     # 請 Claude 寫範例日記（花 1 次額度）
    python3 scripts/make_journal.py experiments/results/20261210-145815/raw.json --diary  # 每個情境各做一本
    python3 scripts/make_journal.py --atlas-only                                       # 只重新產生地圖首頁

輸出：
    journals/<日期>-<名稱>.json   手帳資料
    journals/<日期>-<名稱>.html   手帳頁
    journals/index.html          旅行地圖首頁
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from planner.atlas import render_atlas_html  # noqa: E402
from planner.data import load_places  # noqa: E402
from planner.journal import build_journal, render_journal_html, slugify, write_diary  # noqa: E402
from planner.llm import LLMError  # noqa: E402

JOURNAL_DIR = ROOT / "journals"


def sources(path):
    """回傳 [(名稱, request, itinerary, 標題)]"""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        config = json.loads((ROOT / "experiments" / "scenarios.json").read_text(encoding="utf-8"))
        scenarios = {s["id"]: s for s in config["scenarios"]}
        out = []
        for row in data:
            if "itinerary" not in row:
                continue
            s = scenarios[row["scenario"]]
            out.append((row["scenario"], {**config["base"], **s["request"]}, row["itinerary"], s["title"]))
        return out
    return [(path.stem.split("-", 2)[-1], data["request"], data["itinerary"], None)]


def save_journal(journal):
    JOURNAL_DIR.mkdir(exist_ok=True)
    journal["html"] = f"{journal['id']}.html"
    (JOURNAL_DIR / f"{journal['id']}.json").write_text(json.dumps(journal, ensure_ascii=False, indent=2), encoding="utf-8")
    (JOURNAL_DIR / journal["html"]).write_text(render_journal_html(journal), encoding="utf-8")
    return JOURNAL_DIR / journal["html"]


def rebuild_atlas():
    journals = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(JOURNAL_DIR.glob("*.json"))]
    out = JOURNAL_DIR / "index.html"
    out.write_text(render_atlas_html(journals), encoding="utf-8")
    return out, len(journals)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?", help="runs/ 裡的紀錄，或 experiments/results/ 裡的 raw.json")
    parser.add_argument("--diary", action="store_true", help="請 Claude 寫範例日記（每本手帳花 1 次額度）")
    parser.add_argument("--color", help="主題色，例如 #2c4a6e，不給就依城市和季節自動配色")
    parser.add_argument("--atlas-only", action="store_true")
    args = parser.parse_args()

    if not args.atlas_only:
        if not args.path:
            parser.error("請給一個行程紀錄的路徑")
        places = load_places()
        for name, request, itinerary, title in sources(Path(args.path)):
            journal_id = f"{request['date']}-{slugify(name)}"
            journal = build_journal(request, itinerary, places, journal_id, title=title, theme_color=args.color)
            if args.diary:
                try:
                    print(f"請 Claude 寫 {journal_id} 的範例日記……")
                    journal["diary"] = write_diary(journal)
                except LLMError as e:
                    print(f"  日記沒寫成，先做空白手帳：{e}")
            print(f"手帳：{save_journal(journal).relative_to(ROOT)}")

    atlas, n = rebuild_atlas()
    print(f"旅行地圖首頁（{n} 本手帳）：{atlas.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
