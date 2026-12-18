"""排程 Agent：Planning + Tool Use + Reflection 的迴圈

流程：
    需求檢查（程式）：一定要去的景點當天休館或不存在 → 先記成衝突，排程時不再要求它
    草稿 = Claude 排程
    最多修正 max_revisions 次：
        硬性錯誤 = validator 檢查（程式）
        有硬性錯誤 → 直接修正，這輪先不做偏好檢查，省一次呼叫
        沒有硬性錯誤 → Claude 偏好檢查（4 條各回報 pass，是否全部通過由程式判斷）
            沒有偏好問題 → 完成
            有偏好問題 → 修正
        修正後的行程和修正前一模一樣 → 沒有進展，提早停止
    還有問題 → 列出無法解決的衝突交給使用者決定

max_revisions=0 就是「只生成一次、不修正」
check_preferences=False 和 with_tools=False 是實驗用的開關
"""

import time

from planner import prompts
from planner.data import weekday_of
from planner.llm import call_claude
from planner.validator import WEEKDAY_ZH, validate


def find_conflicts(request, places):
    """需求本身的矛盾，回傳 [(種類, 景點 id, 訊息)]，種類是 unknown、closed 或 both"""
    date_str = request["date"]
    day = weekday_of(date_str)
    avoid = set(request.get("avoid", []))
    conflicts = []
    for pid in request.get("must_visit", []):
        place = places.get(pid)
        if place is None:
            conflicts.append(("unknown", pid, f"一定要去的「{pid}」不在景點資料裡，已先排其他景點"))
        elif place["hours"].get(day) is None or date_str in place.get("closed_dates", []):
            conflicts.append(("closed", pid,
                              f"一定要去的{place['name']}在 {date_str}（{WEEKDAY_ZH[day]}）休館，"
                              f"已先排其他景點，請決定要換日期還是放棄這個景點"))
        elif pid in avoid or set(place["categories"]) & avoid:
            conflicts.append(("both", pid, f"{place['name']}同時出現在「一定要去」和「不想去」，已先照一定要去處理"))
    return conflicts


def precheck(request, places):
    """在呼叫 Claude 之前，先用程式找出需求本身的矛盾

    回傳 (衝突訊息清單, 排程時改用的需求)
    """
    conflicts = find_conflicts(request, places)
    impossible = {pid for kind, pid, _ in conflicts if kind != "both"}
    keep = [pid for pid in request.get("must_visit", []) if pid not in impossible]
    return [message for _, _, message in conflicts], {**request, "must_visit": keep}


def step_progress(entry):
    """排程進行到哪裡，給網頁顯示的一句話；entry 是 plan_trip 剛做完的那一步，回傳接下來在做什麼"""
    step, output = entry["step"], entry.get("output")
    if step == "precheck":
        return "程式先找到需求的矛盾，Claude 排草稿中"
    if step == "plan":
        return "程式檢查草稿中"
    if step.startswith("revise_"):
        return f"程式檢查第 {step.split('_')[1]} 次修正中"
    if step == "validate":
        errors = len(output["errors"])
        return f"程式找到 {errors} 個問題，Claude 修正中" if errors else "程式檢查通過，Claude 檢查偏好中"
    if step == "check_preference":
        issues = sum(1 for r in output.get("results", []) if not r.get("pass"))
        return f"偏好有 {issues} 個問題，Claude 修正中" if issues else "全部檢查通過，存檔中"
    return "排程中"


def _same_stops(a, b):
    def key(it):
        return [(s.get("type"), s.get("place_id"), s.get("meal"), s.get("start"), s.get("end")) for s in it.get("stops", [])]
    return key(a) == key(b)


def _check_preferences(ask, request, itinerary, places, accepted_rules=()):
    raw = ask("check_preference", prompts.CHECKER_SYSTEM,
              prompts.checker_prompt(request, itinerary, places), prompts.PREFERENCE_SCHEMA)
    results = raw.get("results", [])
    issues = [r for r in results if not r.get("pass") and r.get("rule") not in accepted_rules]
    missing = set(prompts.PREFERENCE_RULES) - {r.get("rule") for r in results}
    # Claude 漏掉某條沒回報時，不當作問題，只記錄下來
    return {"ok": not issues, "issues": issues, "results": results, "missing_rules": sorted(missing)}


def plan_trip(request, places, transport, max_revisions=3, llm=call_claude, on_step=None,
              check_preferences=True, with_tools=True, accepted_rules=()):
    """accepted_rules 是使用者已經接受的偏好問題（例如 interests），不再拿來要求修正

    回傳：
    {
      "status": "ok" | "unresolved",
      "itinerary": 最後的行程,
      "validation": 最後一次程式檢查結果,
      "preference": 最後一次偏好檢查結果（可能是 None）,
      "conflicts": 需求本身的矛盾,
      "unresolved": [無法解決的問題訊息],
      "stop_reason": "passed" | "max_revisions" | "no_progress",
      "revisions": 修正次數,
      "llm_calls": 呼叫 Claude 的次數,
      "seconds": 總耗時,
      "steps": [每一步的紀錄，包含 prompt 和輸出],
    }
    """
    steps = []
    started = time.time()

    def record(entry):
        steps.append(entry)
        if on_step:
            on_step(entry)

    def ask(step_name, system, user, schema):
        output, meta = llm(system, user, schema)
        record({"step": step_name, "system": system, "user": user, "output": output, "meta": meta})
        return output

    conflicts, plan_request = precheck(request, places)
    if conflicts:
        record({"step": "precheck", "output": conflicts})

    itinerary = ask("plan", prompts.PLANNER_SYSTEM,
                    prompts.planner_prompt(plan_request, places, transport, with_tools), prompts.ITINERARY_SCHEMA)

    revisions = 0
    validation, preference = None, None
    stop_reason = "passed"

    while True:
        validation = validate(itinerary, request, places, transport)
        record({"step": "validate", "output": validation})

        pref_issues = []
        preference = None
        if validation["ok"] and check_preferences:
            preference = _check_preferences(ask, plan_request, itinerary, places, accepted_rules)
            pref_issues = preference["issues"]

        if validation["ok"] and not pref_issues:
            stop_reason = "passed"
            break
        if revisions >= max_revisions:
            stop_reason = "max_revisions"
            break

        revisions += 1
        revised = ask(f"revise_{revisions}", prompts.REVISER_SYSTEM,
                      prompts.reviser_prompt(plan_request, itinerary, validation["errors"], pref_issues,
                                             places, transport, validation["warnings"], with_tools),
                      prompts.ITINERARY_SCHEMA)
        if _same_stops(revised, itinerary):
            # Claude 認為已經沒辦法再改，繼續問只是浪費額度
            stop_reason = "no_progress"
            itinerary = revised
            break
        itinerary = revised

    unresolved = list(conflicts)
    unresolved += [e["message"] for e in validation["errors"]]
    if preference and not preference["ok"]:
        unresolved += [i["message"] for i in preference["issues"]]

    return {
        "status": "ok" if not unresolved else "unresolved",
        "itinerary": itinerary,
        "validation": validation,
        "preference": preference,
        "conflicts": conflicts,
        "unresolved": unresolved,
        "stop_reason": stop_reason,
        "revisions": revisions,
        "llm_calls": sum(1 for s in steps if "meta" in s),
        "seconds": round(time.time() - started, 1),
        "steps": steps,
    }
