"""排程 Agent：Planning + Tool Use + Reflection 的迴圈

流程：
    需求檢查（程式）：一定要去的景點當天休館或不存在 → 先記成衝突，排程時不再要求它
    草稿 = Claude 排程
    最多修正 max_revisions 次：
        硬性錯誤 = validator 檢查（程式）
        有硬性錯誤 → 直接修正，這輪先不做偏好檢查，省一次呼叫
        沒有硬性錯誤 → 偏好檢查（步調、一定要去、不想去由程式檢查，興趣問 Claude）
            沒有偏好問題 → 完成
            有偏好問題 → 修正
        修正後的行程和修正前一模一樣 → 沒有進展，提早停止
    草稿和每次修正之後都先做程式微調（planner/tune.py）：差幾分鐘的衝突、太長的空檔、太短的停留由程式解決
    微調之後還有景點停留不到建議時間的一半，就請 Claude 修正一次，改不了只留下提醒，不算沒通過
    交出歷次最好的一版：先比硬性錯誤數，再比偏好問題數，因為修正有可能越改越糟
    還有問題 → 列出無法解決的衝突交給使用者決定

草稿排好之後 Claude 才失敗（例如逾時），就停在那裡，交出目前最好的一版，不丟掉已經排好的行程

max_revisions=0 就是「只生成一次、不修正」，也不做程式微調
check_preferences=False 和 with_tools=False 是實驗用的開關
"""

import time

from planner import prompts
from planner.data import weekday_of
from planner.llm import LLMError, call_claude
from planner.swaps import is_avoided
from planner.tune import tune_itinerary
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
    if step == "tune":
        return "程式微調時間中"
    if step == "check_preference":
        issues = sum(1 for r in output.get("results", []) if not r.get("pass"))
        return f"偏好有 {issues} 個問題，Claude 修正中" if issues else "檢查完了，存檔中"
    return "排程中"


def _same_stops(a, b):
    def key(it):
        return [(s.get("type"), s.get("place_id"), s.get("meal"), s.get("start"), s.get("end")) for s in it.get("stops", [])]
    return key(a) == key(b)


def check_countable_preferences(request, itinerary, places):
    """步調、一定要去、不想去：數得出來的偏好由程式檢查，不交給 Claude"""
    planned = [s.get("place_id") for s in itinerary.get("stops", []) if s.get("type") == "place"]
    must = request.get("must_visit", [])

    def names(ids):
        return "、".join(places[i]["name"] if i in places else str(i) for i in ids)

    pace = request.get("pace", "normal")
    low, high = prompts.PACE_RANGE[pace]
    pace_ok = len(planned) >= low and (high is None or len(planned) <= high)
    missing = [p for p in must if p not in planned]
    # a place that is both must-visit and avoided is reported by find_conflicts, and must-visit wins
    unwanted = [p for p in planned if p in places and p not in must and is_avoided(places[p], request)]
    return [
        {"rule": "pace", "pass": pace_ok,
         "message": "符合" if pace_ok else f"排了 {len(planned)} 個景點，不符合步調（{prompts.PACE_RULES[pace]}）"},
        {"rule": "must_visit", "pass": not missing,
         "message": "符合" if not missing else f"沒有排一定要去的{names(missing)}"},
        {"rule": "avoid", "pass": not unwanted,
         "message": "符合" if not unwanted else f"排了不想去的{names(unwanted)}"},
    ]


INTEREST_ASKS = 2  # ask once more when Claude's answer has no verdict


def _check_preferences(ask, record, request, itinerary, places, accepted_rules=()):
    """興趣問 Claude，其他由程式檢查；已經接受的偏好不檢查，沒選興趣就不用問

    Claude 沒有給出結果時不當作通過，列在 unchecked，讓使用者自己看
    """
    results = [r for r in check_countable_preferences(request, itinerary, places) if r["rule"] not in accepted_rules]
    entry, unchecked, llm_error = {"step": "check_preference"}, [], None
    if request.get("interests") and "interests" not in accepted_rules:
        user = prompts.checker_prompt(request, itinerary, places)
        for _ in range(INTEREST_ASKS):
            try:
                answer, meta = ask(prompts.CHECKER_SYSTEM, user, prompts.PREFERENCE_SCHEMA)
            except LLMError as e:
                llm_error = str(e)
                unchecked = [{"rule": "interests", "message": "Claude 沒有回應，還沒檢查景點符不符合興趣，請自己看一下"}]
                break
            entry.update(system=prompts.CHECKER_SYSTEM, user=user, meta=meta)
            if isinstance(answer.get("pass"), bool):
                results.insert(0, {"rule": "interests", "pass": answer["pass"], "message": answer.get("message", "")})
                break
        else:
            unchecked = [{"rule": "interests", "message": "Claude 沒有回報景點符不符合興趣，請自己看一下"}]
    issues = [r for r in results if not r["pass"]]
    preference = {"ok": not issues and not unchecked, "issues": issues, "unchecked": unchecked, "results": results}
    if llm_error:
        preference["llm_error"] = llm_error
    record({**entry, "output": preference})
    return preference


def plan_trip(request, places, transport, max_revisions=3, llm=call_claude, on_step=None,
              check_preferences=True, with_tools=True, accepted_rules=()):
    """accepted_rules 是使用者已經接受的偏好問題（例如 interests），不再拿來要求修正

    回傳：
    {
      "status": "ok" | "unresolved",
      "itinerary": 歷次最好的行程,
      "validation": 那一版的程式檢查結果,
      "preference": 那一版的偏好檢查結果（有硬性錯誤時是 None）,
      "best_revision": 那一版是第幾次修正，0 是草稿,
      "conflicts": 需求本身的矛盾,
      "unresolved": [無法解決的問題訊息],
      "tuned": [那一版程式微調做了什麼],
      "stop_reason": "passed" | "max_revisions" | "no_progress" | "llm_error",
      "llm_error": 中途失敗的原因，沒有失敗就是 None（連草稿都排不出來時直接丟出 LLMError）,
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

    calls = 0

    def call(system, user, schema):
        nonlocal calls
        calls += 1
        return llm(system, user, schema)

    def ask(step_name, system, user, schema):
        output, meta = call(system, user, schema)
        record({"step": step_name, "system": system, "user": user, "output": output, "meta": meta})
        return output

    conflicts, plan_request = precheck(request, places)
    if conflicts:
        record({"step": "precheck", "output": conflicts})

    itinerary = ask("plan", prompts.PLANNER_SYSTEM,
                    prompts.planner_prompt(plan_request, places, transport, with_tools), prompts.ITINERARY_SCHEMA)

    revisions = 0
    best = None  # (score, revision, itinerary, validation, preference, tuned)
    stay_asked = False  # a visit that is too short is worth one revision, not all of them
    stop_reason, llm_error = "passed", None

    while True:
        validation = validate(itinerary, request, places, transport)
        record({"step": "validate", "output": validation})
        tuned = []
        if with_tools and max_revisions > 0:
            itinerary, tuned = tune_itinerary(itinerary, plan_request, places, transport)
            if tuned:
                record({"step": "tune", "output": {"changes": tuned, "itinerary": itinerary}})
                validation = validate(itinerary, request, places, transport)
                record({"step": "validate", "output": validation})

        pref_issues = []
        preference = None
        if validation["ok"] and check_preferences:
            preference = _check_preferences(call, record, plan_request, itinerary, places, accepted_rules)
            pref_issues = preference["issues"]

        short = [{"rule": "stay", "message": w["message"]} for w in validation["warnings"] if w["code"] == "short_stay"]
        score = (len(validation["errors"]), len(pref_issues), len(short))
        if best is None or score <= best[0]:  # on a tie the later one wins, it already answers some of the problems
            best = (score, revisions, itinerary, validation, preference, tuned)

        if preference and preference.get("llm_error"):
            stop_reason, llm_error = "llm_error", preference["llm_error"]
            break
        passed = validation["ok"] and not pref_issues
        if passed and (not short or stay_asked or revisions >= max_revisions):
            stop_reason = "passed"
            break
        if revisions >= max_revisions:
            stop_reason = "max_revisions"
            break

        if passed:
            stay_asked, pref_issues = True, short
        try:
            revised = ask(f"revise_{revisions + 1}", prompts.REVISER_SYSTEM,
                          prompts.reviser_prompt(plan_request, itinerary, validation["errors"], pref_issues,
                                                 places, transport, validation["warnings"], with_tools),
                          prompts.ITINERARY_SCHEMA)
        except LLMError as e:
            if not passed:  # only the optional fix failed, the plan itself is fine
                stop_reason, llm_error = "llm_error", str(e)
            break
        revisions += 1
        if _same_stops(revised, itinerary):
            # Claude 認為已經沒辦法再改，繼續問只是浪費額度
            stop_reason = "passed" if passed else "no_progress"
            break
        itinerary = revised

    _, best_revision, itinerary, validation, preference, tuned = best
    unresolved = list(conflicts)
    unresolved += [e["message"] for e in validation["errors"]]
    if preference and not preference["ok"]:
        unresolved += [i["message"] for i in preference["issues"] + preference["unchecked"]]

    return {
        "status": "ok" if not unresolved else "unresolved",
        "itinerary": itinerary,
        "validation": validation,
        "preference": preference,
        "conflicts": conflicts,
        "unresolved": unresolved,
        "tuned": tuned,
        "stop_reason": stop_reason,
        "llm_error": llm_error,
        "revisions": revisions,
        "best_revision": best_revision,
        "llm_calls": calls,
        "seconds": round(time.time() - started, 1),
        "steps": steps,
    }
