"""跑實驗：比較「第一次生成的草稿」和「經過檢查修正迴圈的最後結果」

每個情境只跑一次 Agent 迴圈，草稿就是「只生成一次」的對照組，
不用另外再呼叫一次 Claude，可以省一半的訂閱額度

執行方式（在專案根目錄）：
    python3 scripts/run_experiment.py                  # 跑全部情境
    python3 scripts/run_experiment.py --only s1 s3     # 只跑部分情境
    python3 scripts/run_experiment.py --reps 2         # 每個情境跑 2 次
    python3 scripts/run_experiment.py --scenarios experiments/scenarios_cities.json   # 倫敦和巴塞隆納的驗證情境
    python3 scripts/run_experiment.py --no-tools       # 消融實驗：不給開放時間和移動時間表，只看草稿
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
from planner.data import city_data  # noqa: E402
from planner.llm import LLMError  # noqa: E402

DEFAULT_SCENARIOS = ROOT / "experiments" / "scenarios.json"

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


def run_one(scenario, base, max_revisions, with_tools=True, draft_only=False):
    request = {**base, **scenario["request"]}
    places, transport = city_data(request)
    try:
        result = plan_trip(request, places, transport,
                           max_revisions=0 if draft_only else max_revisions,
                           check_preferences=not draft_only, with_tools=with_tools)
    except LLMError as e:
        return {"scenario": scenario["id"], "error": str(e)}
    if result["stop_reason"] == "llm_error":  # an unfinished loop says nothing about the loop itself
        return {"scenario": scenario["id"], "error": result["llm_error"]}

    steps = result["steps"]
    draft_check = next(s["output"] for s in steps if s["step"] == "validate")
    # 草稿沒有硬性錯誤時，第一次偏好檢查就是在檢查草稿
    draft_pref_issues = []
    if draft_check["ok"]:
        first_pref = next((s["output"] for s in steps if s["step"] == "check_preference"), None)
        if first_pref:
            draft_pref_issues = [r for r in first_pref.get("results", []) if not r.get("pass")]
    final = result["validation"]
    return {
        "draft_pref_issues": draft_pref_issues,
        "conflicts": result["conflicts"],
        "stop_reason": result["stop_reason"],
        "scenario": scenario["id"],
        "title": scenario["title"],
        "request": request,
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


STOP_ZH = {"passed": "檢查都通過", "max_revisions": "次數用完", "no_progress": "沒有進展"}


def write_draft_only_summary(rows, path, with_tools):
    lines = [
        "# 草稿實驗結果（只生成一次）",
        "",
        f"執行時間：{datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"條件：{'有' if with_tools else '沒有'}提供程式查好的當天開放時間和移動時間表",
        "",
        "| 情境 | 草稿的硬性錯誤 | 秒數 |",
        "|---|---|---|",
    ]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['scenario']} | 執行失敗：{r['error']} | |")
        else:
            lines.append(f"| {r['title']} | {summarize_errors(r['draft_hard_errors'])} | {r['seconds']} |")
    done = [r for r in rows if "error" not in r]
    if done:
        bad = sum(1 for r in done if not r["draft_ok"])
        n_err = sum(len(r["draft_hard_errors"]) for r in done)
        lines += ["", f"- 草稿違反硬性規則的比例：{bad} / {len(done)}", f"- 硬性錯誤總數：{n_err}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_summary(rows, path):
    lines = [
        "# 實驗結果",
        "",
        f"執行時間：{datetime.now():%Y-%m-%d %H:%M}",
        "",
        "「草稿」= 只生成一次的結果（對照組），「最後」= 經過檢查修正迴圈的結果",
        "",
        "| 情境 | 預期 | 需求矛盾 | 草稿的硬性錯誤 | 草稿的偏好問題 | 最後狀態 | 停止原因 | 修正次數 | 呼叫次數 | 秒數 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['scenario']} | | | 執行失敗：{r['error']} | | | | | | |")
            continue
        pref = "、".join(i["rule"] for i in r["draft_pref_issues"]) or ("無" if r["draft_ok"] else "（未檢查）")
        lines.append(
            f"| {r['title']} | {'有解' if r['expect'] == 'feasible' else '無解'} "
            f"| {'有' if r['conflicts'] else '無'} "
            f"| {summarize_errors(r['draft_hard_errors'])} | {pref} "
            f"| {'通過' if r['final_status'] == 'ok' else '列出衝突'} | {STOP_ZH[r['stop_reason']]} "
            f"| {r['revisions']} | {r['llm_calls']} | {r['seconds']} |"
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
        draft_pref_bad = sum(1 for r in done if r["draft_pref_issues"])
        lines += [
            "",
            "## 總結",
            "",
            f"- 草稿違反硬性規則的比例：{draft_bad} / {len(done)}",
            f"- 草稿沒有硬性錯誤、但偏好不符合的比例：{draft_pref_bad} / {len(done)}",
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
    parser.add_argument("--no-tools", action="store_true", help="不提供當天開放時間和移動時間表（自動只跑草稿）")
    parser.add_argument("--draft-only", action="store_true", help="只生成草稿，不檢查偏好、不修正")
    parser.add_argument("--scenarios", type=Path, default=DEFAULT_SCENARIOS, help="情境檔，預設是慕尼黑的 6 個情境")
    args = parser.parse_args()
    draft_only = args.draft_only or args.no_tools
    with_tools = not args.no_tools

    config = json.loads(args.scenarios.read_text(encoding="utf-8"))
    scenarios = config["scenarios"]
    if args.only:
        scenarios = [s for s in scenarios if any(s["id"].startswith(p) for p in args.only)]

    tag = "" if not draft_only else ("-draft-no-tools" if not with_tools else "-draft")
    if args.scenarios.resolve() != DEFAULT_SCENARIOS:
        tag += "-" + args.scenarios.stem.removeprefix("scenarios_")
    out_dir = ROOT / "experiments" / "results" / f"{datetime.now():%Y%m%d-%H%M%S}{tag}"
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    total = len(scenarios) * args.reps
    for rep in range(args.reps):
        for s in scenarios:
            print(f"[{len(rows) + 1}/{total}] {s['title']}（陷阱：{s['trap']}）")
            row = run_one(s, config["base"], args.max_revisions, with_tools, draft_only)
            rows.append(row)
            if "error" in row:
                print(f"    執行失敗：{row['error']}")
            else:
                print(f"    草稿：{summarize_errors(row['draft_hard_errors'])}")
                if not draft_only:
                    print(f"    最後：{row['final_status']}（{STOP_ZH[row['stop_reason']]}），修正 {row['revisions']} 次，{row['seconds']} 秒")
            # 每跑完一個就存檔，中途被用量上限擋住也不會全部白跑
            (out_dir / "raw.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
            if draft_only:
                write_draft_only_summary(rows, out_dir / "summary.md", with_tools)
            else:
                write_summary(rows, out_dir / "summary.md")

    print(f"\n結果：{(out_dir / 'summary.md').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
