"""用真的 Claude 排一次行程，並把每一步的紀錄存到 runs/

執行方式（在專案根目錄）：
    python3 scripts/run_plan.py examples/request_basic.json
    python3 scripts/run_plan.py examples/request_basic.json --max-revisions 0   # 只生成一次，不修正
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from planner.agent import plan_trip  # noqa: E402
from planner.data import city_data, date_problem, money, normalize_request, to_minutes  # noqa: E402
from planner.render import highlights_of, render_html  # noqa: E402
from planner.travel import transit_label  # noqa: E402
from planner.validator import MEAL_RULES  # noqa: E402

STEP_ZH = {"plan": "排出草稿", "check_preference": "偏好檢查", "validate": "程式檢查"}


def show_step(record):
    step = record["step"]
    if step == "validate":
        v = record["output"]
        if v["ok"]:
            print("  程式檢查：通過")
        else:
            print(f"  程式檢查：{len(v['errors'])} 個問題")
            for e in v["errors"]:
                print(f"    - {e['message']}")
    elif step == "precheck":
        print("需求檢查：發現矛盾")
        for m in record["output"]:
            print(f"    - {m}")
    elif step == "check_preference":
        issues = record["output"]["issues"] + record["output"]["unchecked"]
        verdict = "通過" if not issues else f"{len(issues)} 個問題"
        print(f"  偏好檢查：{verdict}" + (f"（{record['meta']['seconds']} 秒）" if "meta" in record else ""))
        for i in issues:
            print(f"    - [{i['rule']}] {i['message']}")
    else:
        name = STEP_ZH.get(step, f"第 {step.split('_')[-1]} 次修正")
        print(f"→ {name}（{record['meta']['seconds']} 秒）")


def print_itinerary(result, places, request, transport):
    legs = {leg["to_stop"]: leg for leg in result["validation"]["legs"]}
    mode_zh = {"walk": "步行", "transit": transit_label(transport, "搭車"), "none": ""}
    print("\n=== 最後的行程 ===")
    stops = result["itinerary"]["stops"]
    order = sorted(range(len(stops)), key=lambda i: to_minutes(stops[i]["start"]) if ":" in stops[i].get("start", "") else 0)
    for i in order:
        s = stops[i]
        if i in legs and legs[i]["minutes"]:
            print(f"        （{mode_zh[legs[i]['mode']]} {legs[i]['minutes']} 分鐘）")
        if s["type"] == "place":
            p = places.get(s.get("place_id"))
            label = f"{p['name']}（{p['name_en']}）" if p else f"{s.get('place_id')}（不在資料裡）"
        else:
            label = MEAL_RULES.get(s.get("meal"), {}).get("name", s.get("meal"))
        print(f"  {s['start']} 到 {s['end']}  {label}")

    c = result["validation"]["cost"]
    print(f"\n花費：門票 {c['tickets']:g} + 交通 {c['transport']:g} + 餐費 {c['meals']:g} + 住宿 {c['accommodation']:g}"
          f" = {money(c['total'], request)}（預算 {money(c['budget'], request)}）")
    print("行程重點：")
    for h in highlights_of(result["itinerary"]):
        print(f"  ・{h}")

    if result["unresolved"]:
        print("\n=== 無法自動解決，需要你決定 ===")
        for m in result["unresolved"]:
            print(f"  - {m}")
    for w in result["validation"]["warnings"]:
        print(f"  提醒：{w['message']}")

    reason = {"passed": "檢查都通過", "max_revisions": "修正次數用完", "no_progress": "修正沒有進展，提早停止",
              "llm_error": f"Claude 中途沒有回應，保留目前最好的一版：{result['llm_error']}"}[result["stop_reason"]]
    print(f"\n狀態：{result['status']}（{reason}）｜修正 {result['revisions']} 次｜呼叫 Claude {result['llm_calls']} 次｜總共 {result['seconds']} 秒")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("request", help="使用者需求的 JSON 檔")
    parser.add_argument("--max-revisions", type=int, default=3)
    args = parser.parse_args()

    with open(args.request, encoding="utf-8") as f:
        request = normalize_request(json.load(f))
    places, transport = city_data(request)
    problem = date_problem(request, request["date"])
    if problem:
        sys.exit(problem)

    print(f"開始排程：{request['date']}，最多修正 {args.max_revisions} 次")
    result = plan_trip(request, places, transport, max_revisions=args.max_revisions, on_step=show_step)
    print_itinerary(result, places, request, transport)

    out_dir = ROOT / "runs"
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / f"{datetime.now():%Y%m%d-%H%M%S}-{Path(args.request).stem}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"request": request, "max_revisions": args.max_revisions, **result}, f, ensure_ascii=False, indent=2)
    html_path = out_path.with_suffix(".html")
    html_path.write_text(render_html(result, request, places, transport=transport), encoding="utf-8")
    print(f"完整紀錄（含每一步的 Prompt）：{out_path.relative_to(ROOT)}")
    print(f"地圖和時間軸：{html_path.relative_to(ROOT)}（用瀏覽器打開）")


if __name__ == "__main__":
    main()
