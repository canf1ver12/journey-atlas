"""排程 Agent：Planning + Tool Use + Reflection 的迴圈

流程：
    草稿 = Claude 排程
    最多修正 max_revisions 次：
        硬性錯誤 = validator 檢查（程式）
        有硬性錯誤 → 直接修正，這輪先不做偏好檢查，省一次呼叫
        沒有硬性錯誤 → Claude 偏好檢查
            沒有偏好問題 → 完成
            有偏好問題 → 修正
    次數用完還有問題 → 列出無法解決的衝突交給使用者決定

max_revisions=0 就是「只生成一次、不修正」，實驗時拿來當對照組
"""

import time

from planner import prompts
from planner.llm import call_claude
from planner.validator import validate


def plan_trip(request, places, transport, max_revisions=3, llm=call_claude, on_step=None):
    """回傳：
    {
      "status": "ok" | "unresolved",
      "itinerary": 最後的行程,
      "validation": 最後一次程式檢查結果,
      "preference": 最後一次偏好檢查結果（可能是 None）,
      "unresolved": [無法解決的問題訊息],
      "revisions": 修正次數,
      "llm_calls": 呼叫 Claude 的次數,
      "seconds": 總耗時,
      "steps": [每一步的紀錄，包含 prompt 和輸出],
    }
    llm 可以換成假的函式，讓測試不用真的呼叫 Claude
    on_step 會在每一步完成時被呼叫，讓命令列可以即時顯示進度
    """
    steps = []
    started = time.time()

    def ask(step_name, system, user, schema):
        output, meta = llm(system, user, schema)
        record = {"step": step_name, "system": system, "user": user, "output": output, "meta": meta}
        steps.append(record)
        if on_step:
            on_step(record)
        return output

    itinerary = ask("plan", prompts.PLANNER_SYSTEM,
                    prompts.planner_prompt(request, places, transport), prompts.ITINERARY_SCHEMA)

    revisions = 0
    validation, preference = None, None

    while True:
        validation = validate(itinerary, request, places, transport)
        steps.append({"step": "validate", "output": validation})
        if on_step:
            on_step(steps[-1])

        pref_issues = []
        if validation["ok"]:
            preference = ask("check_preference", prompts.CHECKER_SYSTEM,
                             prompts.checker_prompt(request, itinerary, places), prompts.PREFERENCE_SCHEMA)
            pref_issues = [] if preference["ok"] else preference["issues"]
            if not pref_issues:
                break
        else:
            preference = None

        if revisions >= max_revisions:
            break

        revisions += 1
        itinerary = ask(f"revise_{revisions}", prompts.REVISER_SYSTEM,
                        prompts.reviser_prompt(request, itinerary, validation["errors"], pref_issues, places, transport),
                        prompts.ITINERARY_SCHEMA)

    unresolved = [e["message"] for e in validation["errors"]]
    if preference and not preference["ok"]:
        unresolved += [i["message"] for i in preference["issues"]]

    return {
        "status": "ok" if not unresolved else "unresolved",
        "itinerary": itinerary,
        "validation": validation,
        "preference": preference,
        "unresolved": unresolved,
        "revisions": revisions,
        "llm_calls": sum(1 for s in steps if s["step"] != "validate"),
        "seconds": round(time.time() - started, 1),
        "steps": steps,
    }
