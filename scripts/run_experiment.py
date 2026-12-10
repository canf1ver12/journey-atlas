"""跑實驗：比較「第一次生成的草稿」和「經過檢查修正迴圈的最後結果」

每個情境只跑一次 Agent 迴圈，草稿就是「只生成一次」的對照組，
不用另外再呼叫一次 Claude，可以省一半的訂閱額度

執行方式（在專案根目錄）：
    python3 scripts/run_experiment.py                  # 跑全部情境
    python3 scripts/run_experiment.py --only s1 s3     # 只跑部分情境
    python3 scripts/run_experiment.py --reps 2         # 每個情境跑 2 次
"""

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from planner.agent import plan_trip  # noqa: E402
from planner.data import load_places, load_transport  # noqa: E402
from planner.llm import LLMError  # noqa: E402

CODE_ZH = {
    "over_budget": "超支",
    "before_open": "開門前抵達",
    "after_last_entry": "超過最後入場",
    "after_close": "關門後才離開",
    "closed_day": "排到休館日",
    "time_conflict": "時間衝突",
    "outside_day": "超出活動時間",
    "missing_meal": "缺餐",
    "meal_window": "用餐時段錯",
    "meal_too_short": "用餐太短",
    "duplicate_place": "景點重複",
    "duplicate_meal": "餐重複",
    "unknown_place": "編造景點",
    "bad_format": "格式錯誤",
    "wrong_date": "日期錯",
}


def summarize_errors(errors):
    counts = Counter(e["code"] for e in errors)
    return "、".join(f"{CODE_ZH.get(c, c)} ×{n}" for c, n in counts.items()) or "無"


def run_one(scenario, base, places, transport, max_revisions):
    request = {**base, **scenario["request"]}
    try:
        result = plan_trip(request, places, transport, max_revisions=max_revisions)
    except LLMError as e:
        return {"scenario": scenario["id"], "error": str(e)}

    draft_check = next(s["output"] for s in result["steps"] if s["step"] == "validate")
    final = result["validation"]
    return {
        "scenario": scenario["id"],
        "title": scenario["title"],
        "expect": scenario["expect"],
        "draft_hard_errors": draft_check["errors"],
        "draft_ok": draft_check["ok"],
        "final_hard_errors": final["errors"],
        "final_status": result["status"],
        "final_cost": final["cost"],
        "final_warnings": final["warnings"],
        "unresolved": result["unresolved"],
        "revisions": result["revisions"],
        "llm_calls": result["llm_calls"],
        "seconds": result["seconds"],
        "itinerary": result["itinerary"],
        "steps": result["steps"],
    }


def write_summary(rows, path):
    lines = [
        "# 實驗結果",
        "",
        f"執行時間：{datetime.now():%Y-%m-%d %H:%M}",
        "",
        "「草稿」= 只生成一次的結果（對照組），「最後」= 經過檢查修正迴圈的結果",
        "",
        "| 情境 | 預期 | 草稿的硬性錯誤 | 最後狀態 | 最後的硬性錯誤 | 修正次數 | 呼叫次數 | 秒數 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['scenario']} | | 執行失敗：{r['error']} | | | | | |")
            continue
        lines.append(
            f"| {r['title']} | {'有解' if r['expect'] == 'feasible' else '無解'} "
            f"| {summarize_errors(r['draft_hard_errors'])} | {'通過' if r['final_status'] == 'ok' else '列出衝突'} "
            f"| {summarize_errors(r['final_hard_errors'])} | {r['revisions']} | {r['llm_calls']} | {r['seconds']} |"
        )

    done = [r for r in rows if "error" not in r]
    if done:
        draft_bad = sum(1 for r in done if not r["draft_ok"])
        final_bad = sum(1 for r in done if r["final_hard_errors"])
        correct = sum(
            1 for r in done
            if (r["expect"] == "feasible" and r["final_status"] == "ok")
            or (r["expect"] == "impossible" and r["final_status"] == "unresolved")
        )
        lines += [
            "",
            "## 總結",
            "",
            f"- 草稿違反硬性規則的比例：{draft_bad} / {len(done)}",
            f"- 最後仍違反硬性規則的比例：{final_bad} / {len(done)}",
            f"- 行為正確的比例（有解的情境通過，無解的情境誠實列出衝突）：{correct} / {len(done)}",
            f"- 平均呼叫 Claude 次數：{sum(r['llm_calls'] for r in done) / len(done):.1f}",
            f"- 平均耗時：{sum(r['seconds'] for r in done) / len(done):.1f} 秒",
        ]

        lines += ["", "## 無法解決的衝突（交給使用者的內容）", ""]
        for r in done:
            if r["unresolved"]:
                lines.append(f"**{r['title']}**")
                lines += [f"- {m}" for m in r["unresolved"]]
                lines.append("")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", help="只跑 id 開頭符合的情境，例如 s1 s3")
    parser.add_argument("--reps", type=int, default=1)
    parser.add_argument("--max-revisions", type=int, default=3)
    args = parser.parse_args()

    config = json.loads((ROOT / "experiments" / "scenarios.json").read_text(encoding="utf-8"))
    scenarios = config["scenarios"]
    if args.only:
        scenarios = [s for s in scenarios if any(s["id"].startswith(p) for p in args.only)]

    places, transport = load_places(), load_transport()
    out_dir = ROOT / "experiments" / "results" / f"{datetime.now():%Y%m%d-%H%M%S}"
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    total = len(scenarios) * args.reps
    for rep in range(args.reps):
        for s in scenarios:
            print(f"[{len(rows) + 1}/{total}] {s['title']}（陷阱：{s['trap']}）")
            row = run_one(s, config["base"], places, transport, args.max_revisions)
            rows.append(row)
            if "error" in row:
                print(f"    執行失敗：{row['error']}")
            else:
                print(f"    草稿：{summarize_errors(row['draft_hard_errors'])}")
                print(f"    最後：{row['final_status']}，修正 {row['revisions']} 次，{row['seconds']} 秒")
            # 每跑完一個就存檔，中途被用量上限擋住也不會全部白跑
            (out_dir / "raw.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
            write_summary(rows, out_dir / "summary.md")

    print(f"\n結果：{(out_dir / 'summary.md').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
