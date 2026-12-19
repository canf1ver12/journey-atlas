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
    journals/shelf.js            所有手帳的清單，手帳頁的「其他手帳」用
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from planner.atlas import render_atlas_html, render_shelf_js  # noqa: E402
from planner.data import city_data, normalize_request  # noqa: E402
from planner.journal import build_journal, render_journal_html, slugify, write_diary  # noqa: E402
from planner.llm import LLMError  # noqa: E402
from planner.plan_page import default_title, find_journal, find_plan, load_plan, rerender_plan  # noqa: E402
from planner.swaps import planned_places  # noqa: E402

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
            # newer rows carry their own request, older ones are all from scenarios.json
            request = row.get("request") or {**config["base"], **scenarios[row["scenario"]]["request"]}
            out.append((row["scenario"], normalize_request(request), row["itinerary"], row["title"]))
        return out
    return [(path.stem.split("-", 2)[-1], normalize_request(data["request"]), data["itinerary"], None)]


def save_journal(journal):
    JOURNAL_DIR.mkdir(exist_ok=True)
    journal["html"] = f"{journal['id']}.html"
    (JOURNAL_DIR / f"{journal['id']}.json").write_text(json.dumps(journal, ensure_ascii=False, indent=2), encoding="utf-8")
    plan_href = find_plan(JOURNAL_DIR, journal)
    (JOURNAL_DIR / journal["html"]).write_text(render_journal_html(journal, plan_href), encoding="utf-8")
    if plan_href:
        rerender_plan(JOURNAL_DIR, plan_href)
    return JOURNAL_DIR / journal["html"]


def journal_of(plan_id):
    """這份行程目前的手帳，還沒做就回傳 None"""
    href = find_journal(JOURNAL_DIR, load_plan(JOURNAL_DIR, plan_id))
    return json.loads((JOURNAL_DIR / href).with_suffix(".json").read_text(encoding="utf-8")) if href else None


def sync_journal(plan_id, old=None):
    """照排好的行程開一本手帳，old 是改行程之前的手帳，有給就更新同一本，保留標題和日記"""
    record = load_plan(JOURNAL_DIR, plan_id)
    request, old = record["request"], old or {}
    title = old.get("title") or record.get("title") or default_title(request)
    places = city_data(request)[0]
    journal = build_journal(request, record["itinerary"], places, old.get("id") or plan_id, title=title)
    if old.get("diary"):
        planned = {it["id"] for it in journal["items"] if it["kind"] == "place"}
        planned |= set(planned_places(record.get("before_rain", {}).get("itinerary", {})))  # may come back after the rain
        entries = {p: text for p, text in old["diary"].get("entries", {}).items() if p in planned}
        journal["diary"] = {**old["diary"], "entries": entries}
    return save_journal(journal)


def rebuild_atlas():
    journals = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(JOURNAL_DIR.glob("*.json"))]
    out = JOURNAL_DIR / "index.html"
    out.write_text(render_atlas_html(journals), encoding="utf-8")
    (JOURNAL_DIR / "shelf.js").write_text(render_shelf_js(journals), encoding="utf-8")
    return out, len(journals)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?", help="runs/ 裡的紀錄，或 experiments/results/ 裡的 raw.json")
    parser.add_argument("--diary", action="store_true", help="請 Claude 寫範例日記（每本手帳花 1 到 3 次額度，程式檢查沒過會重寫）")
    parser.add_argument("--color", help="主題色，例如 #2c4a6e，不給就依城市和季節自動配色")
    parser.add_argument("--atlas-only", action="store_true")
    args = parser.parse_args()

    if not args.atlas_only:
        if not args.path:
            parser.error("請給一個行程紀錄的路徑")
        for name, request, itinerary, title in sources(Path(args.path)):
            journal_id = f"{request['date']}-{slugify(name)}"
            journal = build_journal(request, itinerary, city_data(request)[0], journal_id, title=title, theme_color=args.color)
            if args.diary:
                try:
                    print(f"請 Claude 寫 {journal_id} 的範例日記……")
                    journal["diary"] = write_diary(journal)
                    print(f"  程式檢查後重寫 {journal['diary']['rewrites']} 次")
                    for message in journal["diary"]["removed"]:
                        print(f"  還是不對，拿掉這一句：{message}")
                except LLMError as e:
                    print(f"  日記沒寫成，先做空白手帳：{e}")
            print(f"手帳：{save_journal(journal).relative_to(ROOT)}")

    atlas, n = rebuild_atlas()
    print(f"旅行地圖首頁（{n} 本手帳）：{atlas.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
