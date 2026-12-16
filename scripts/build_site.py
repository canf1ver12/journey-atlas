"""重新產生整個網站（journals/）：規劃行程頁、排好的行程、手帳頁、旅行地圖首頁，不花訂閱額度

執行方式（在專案根目錄）：
    python3 scripts/build_site.py

輸出：
    journals/index.html        旅行地圖首頁
    journals/plan.html         規劃行程頁
    journals/plans/<id>.html   排好的行程（實驗的 6 個情境和範例需求）
    journals/<id>.html         手帳頁（從現有的手帳 JSON 重畫，不會蓋掉日記）
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from planner.data import load_places, load_transport  # noqa: E402
from planner.journal import render_journal_html, slugify  # noqa: E402
from planner.plan_page import find_plan, load_plan, save_plan, write_plan_page  # noqa: E402

SITE = ROOT / "journals"
EXPERIMENT = ROOT / "experiments" / "results" / "20261210-145815" / "raw.json"
EXAMPLE_RUN = ROOT / "runs" / "20261210-154104-request_basic.json"


def seed_plans(places, transport):
    """把實驗情境和範例需求的結果存成排好的行程"""
    config = json.loads((ROOT / "experiments" / "scenarios.json").read_text(encoding="utf-8"))
    scenarios = {s["id"]: s for s in config["scenarios"]}
    for row in json.loads(EXPERIMENT.read_text(encoding="utf-8")):
        if "itinerary" not in row:
            continue
        s = scenarios[row["scenario"]]
        request = {**config["base"], **s["request"]}
        saved = load_plan(SITE, f"{request['date']}-{slugify(row['scenario'])}")
        if saved and saved.get("decided"):  # keep what the user decided on the page
            continue
        yield save_plan(SITE, f"{request['date']}-{slugify(row['scenario'])}", request, row, places, transport, title=s["title"])
    if EXAMPLE_RUN.exists():  # runs/ is not in git
        data = json.loads(EXAMPLE_RUN.read_text(encoding="utf-8"))
        yield save_plan(SITE, f"{data['request']['date']}-basic", data["request"], data, places, transport)


def rerender_saved_plans(places, transport, done):
    """重畫之前從網頁排的行程（plans/*.json）"""
    for path in sorted((SITE / "plans").glob("*.json")):
        href = f"plans/{path.stem}.html"
        if href in done:
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        yield save_plan(SITE, record["id"], record["request"], record, places, transport, title=record.get("title"))


def main():
    places, transport = load_places(), load_transport()
    done = set(seed_plans(places, transport))
    done |= set(rerender_saved_plans(places, transport, done))
    print(f"排好的行程：{len(done)} 份")

    from make_journal import journal_of, rebuild_atlas, sync_journal  # same scripts/ folder

    for path in sorted((SITE / "plans").glob("*.json")):  # every plan gets a journal
        if journal_of(path.stem) is None:
            print(f"新手帳：{sync_journal(path.stem, places).relative_to(ROOT)}")

    for path in sorted(SITE.glob("*.json")):
        journal = json.loads(path.read_text(encoding="utf-8"))
        (SITE / journal["html"]).write_text(render_journal_html(journal, find_plan(SITE, journal)), encoding="utf-8")

    print(f"規劃行程頁：{write_plan_page(SITE, places).relative_to(ROOT)}")

    atlas, n = rebuild_atlas()
    print(f"旅行地圖首頁（{n} 本手帳）：{atlas.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
