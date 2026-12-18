"""把「需要你決定」的問題變成可以選的選項（純程式，不呼叫 Claude）

每個決定：{"id", "messages": [問題說明], "options": [選項]}
每個選項：
    id, label
    replan   選了要不要請 Claude 重新排，False 代表保留現在的行程
    accept   使用者接受這個問題，之後不再提醒
    set      要改的需求欄位，例如 {"date": "2027-02-10"}
    remove   要從需求清單拿掉的項目，例如 {"must_visit": ["residenz"]}
    picks    可以勾選的項目：{"field", "mode": "add" | "remove", "items": [(id, 名稱)]}
    swap     把行程裡的一個景點換成另一個 [舊 id, 新 id]，時段不變，不用請 Claude 重排

網頁只會送回選項的 id，要改什麼由伺服器重新算出來，不相信網頁送來的內容
"""

import math
from datetime import date, timedelta

from planner.agent import find_conflicts
from planner.data import date_problem, money, to_hhmm, to_minutes, weekday_of
from planner.swaps import is_avoided, is_open, swap_options
from planner.validator import MEAL_RULES, WEEKDAY_ZH, required_meals

CATEGORY_ZH = {
    "architecture": "建築", "history": "歷史", "landmark": "地標", "church": "教堂",
    "viewpoint": "觀景", "market": "市集", "food": "美食", "local_life": "在地生活",
    "palace": "宮殿", "museum": "博物館", "art": "藝術", "nature": "自然", "park": "公園",
    "science": "科學", "technology": "科技", "design": "設計", "shopping": "購物",
}
PACE_ZH = {"relaxed": "悠閒", "normal": "剛好", "packed": "緊湊"}

MAX_DATE_OPTIONS = 3
DATE_SEARCH_DAYS = 14


def _option(oid, label, replan=False, accept=False, **changes):
    return {"id": oid, "label": label, "replan": replan, "accept": accept, **changes}


def _open_dates(place, request, places):
    """往後找最近幾天這個景點有開的日子，優先選所有一定要去的景點都有開的日子"""
    first = date.fromisoformat(request["date"])
    days = [(first + timedelta(days=n)).isoformat() for n in range(1, DATE_SEARCH_DAYS + 1)]
    days = [d for d in days if is_open(place, d) and not date_problem(request, d)]
    wanted = [places[p] for p in request.get("must_visit", []) if p in places]
    return ([d for d in days if all(is_open(p, d) for p in wanted)] or days)[:MAX_DATE_OPTIONS]


def _conflict_decision(kind, pid, message, request, places):
    drop = {"remove": {"must_visit": [pid]}}
    if kind == "closed":
        options = []
        for d in _open_dates(places[pid], request, places):
            label = f"改成 {int(d[5:7])}/{int(d[8:])}（{WEEKDAY_ZH[weekday_of(d)]}）"
            options.append(_option(f"date-{d}", label, replan=True, set={"date": d}))
        options.append(_option("drop", f"日期不變，放棄{places[pid]['name']}", **drop))
    elif kind == "both":
        options = [_option("accept", "還是要去", accept=True),
                   _option("drop", "不去了", replan=True, **drop)]
    else:
        options = [_option("drop", "放棄這個景點", **drop)]
    return {"id": f"{kind}:{pid}", "messages": [message], "options": options}


def _meal_hours(request):
    """午餐和晚餐都排得下的最短活動時間"""
    start, end = to_minutes(request["start_time"]), to_minutes(request["end_time"])
    for meal in required_meals(request["start_time"], request["end_time"]):
        rule = MEAL_RULES[meal]
        start = min(start, to_minutes(rule["window"][1]) - rule["min_duration"])
        end = max(end, to_minutes(rule["window"][0]) + rule["min_duration"])
    return {"start_time": to_hhmm(start), "end_time": to_hhmm(end)}


def _hard_decisions(request, validation, places):
    groups = {}
    for e in validation["errors"]:
        kind = e["code"] if e["code"] in ("over_budget", "missing_meal") else "schedule"
        groups.setdefault(kind, []).append(e["message"])

    fewer = []
    if request.get("pace") != "relaxed":
        fewer = [_option("relaxed", "步調改悠閒，少排一點", replan=True, set={"pace": "relaxed"})]
    must = [(p, places[p]["name"]) for p in request.get("must_visit", []) if p in places]
    drop_some = [_option("drop", "拿掉一定要去的景點", replan=True,
                         picks={"field": "must_visit", "mode": "remove", "items": must})] if must else []

    for kind, messages in groups.items():
        if kind == "over_budget":
            total = math.ceil(validation["cost"]["total"])
            options = [_option("raise", f"預算加到 {money(total, request)}", replan=True, set={"budget": total})] + fewer + drop_some
        elif kind == "missing_meal":
            hours = _meal_hours(request)
            changed = {k: v for k, v in hours.items() if v != request[k]}
            options = []
            if changed:
                label = f"活動時間改成 {hours['start_time']} 到 {hours['end_time']}"
                options = [_option("hours", label, replan=True, set=changed)]
            else:
                options = [_option("retry", "再排一次", replan=True)]
            options += fewer
        else:
            options = [_option("retry", "再排一次", replan=True)] + fewer + drop_some
        yield {"id": f"hard:{kind}", "messages": messages, "options": options}


def _swaps(olds, request, itinerary, places, transport):
    """把不符合偏好的景點換掉的選項，換完由程式檢查過，排得下才列出來"""
    if transport is None:
        return []
    options = []
    for old, new, budget in swap_options(itinerary, request, places, transport, olds):
        label = f"把{places[old]['name']}換成{places[new]['name']}"
        if budget > request["budget"]:
            options.append(_option(f"swap-{old}-{new}", f"{label}，預算加到 {money(budget, request)}",
                                   swap=[old, new], set={"budget": budget}))
        else:
            options.append(_option(f"swap-{old}-{new}", label, swap=[old, new]))
    return options


def _preference_decision(rule, messages, request, itinerary, places, transport=None):
    planned = [s["place_id"] for s in itinerary.get("stops", []) if s.get("type") == "place" and s.get("place_id") in places]
    keep = _option("accept", "這樣就好，保留現在的行程", accept=True)
    retry = _option("retry", "再排一次", replan=True)
    options = [keep]
    must = set(request.get("must_visit", []))
    if rule == "interests":
        interests = request.get("interests", [])
        off_plan = [p for p in planned if p not in must and not set(places[p]["categories"]) & set(interests)]
        options += _swaps(off_plan, request, itinerary, places, transport)
        extra = sorted({c for p in planned for c in places[p]["categories"]} - set(interests))
        if extra:
            options.append(_option("widen", "多加幾個興趣", replan=True, picks={
                "field": "interests", "mode": "add", "items": [(c, CATEGORY_ZH.get(c, c)) for c in extra]}))
        off = [p for p in request.get("must_visit", []) if p in places and not set(places[p]["categories"]) & set(interests)]
        if off:
            options.append(_option("drop", "拿掉一定要去的景點", replan=True, picks={
                "field": "must_visit", "mode": "remove", "items": [(p, places[p]["name"]) for p in off]}))
        if len(options) == 1:
            options.append(retry)
    elif rule == "pace":
        options += [_option(f"pace-{k}", f"步調改成{v}", replan=True, set={"pace": k})
                    for k, v in PACE_ZH.items() if k != request.get("pace")]
    elif rule == "avoid":
        options += _swaps([p for p in planned if p not in must and is_avoided(places[p], request)],
                          request, itinerary, places, transport)
        options.append(retry)
    elif rule == "must_visit":
        missing = [p for p in request.get("must_visit", []) if p in places and p not in planned]
        if missing:
            options = [_option("drop", "放棄" + "、".join(places[p]["name"] for p in missing), remove={"must_visit": missing})]
        options.append(retry)
    else:
        options.append(retry)
    return {"id": f"pref:{rule}", "messages": messages, "options": options}


def _preference_issues(saved, conflict_messages, validation):
    if "pref_issues" in saved:
        return saved["pref_issues"]
    # 舊紀錄只存了訊息，扣掉程式找得出來的，剩下的就是偏好問題
    known = set(conflict_messages) | set(saved.get("conflicts", [])) | {e["message"] for e in validation["errors"]}
    return [{"rule": "other", "message": m} for m in saved.get("unresolved") or [] if m not in known]


def build_decisions(request, saved, validation, places, transport=None):
    """列出這份行程還需要使用者決定的事，已經接受過的不再列出

    有給 transport 才列出換景點的選項，因為要先檢查換了之後排不排得下
    """
    conflicts = find_conflicts(request, places)
    decisions = [_conflict_decision(kind, pid, message, request, places) for kind, pid, message in conflicts]
    decisions += _hard_decisions(request, validation, places)
    by_rule = {}
    for issue in _preference_issues(saved, [c[2] for c in conflicts], validation):
        by_rule.setdefault(issue["rule"], []).append(issue["message"])
    decisions += [_preference_decision(rule, messages, request, saved["itinerary"], places, transport)
                  for rule, messages in by_rule.items()]
    accepted = set(saved.get("accepted", []))
    return [d for d in decisions if d["id"] not in accepted]


def apply_choices(request, decisions, choices):
    """套用使用者的選擇，choices = {決定 id: {"option": 選項 id, "picks": [勾選的項目]}}

    回傳 (結果, None) 或 (None, 錯誤訊息)
    結果 = {"request": 新的需求, "accepted": [接受的決定 id], "replan": 要不要重排, "decided": [選了什麼],
            "swaps": [[舊 id, 新 id]]}
    """
    if not decisions:
        return None, "這份行程沒有需要決定的地方"
    if not isinstance(choices, dict):
        return None, "選擇的格式不對"
    new = {**request, **{k: list(request.get(k, [])) for k in ("interests", "must_visit", "avoid")}}
    changed, accepted, decided, replan, swaps = {}, [], [], False, []
    for d in decisions:
        choice = choices.get(d["id"])
        choice = choice if isinstance(choice, dict) else {}
        option = next((o for o in d["options"] if o["id"] == choice.get("option")), None)
        if option is None:
            return None, "每一項都要選一個"
        label = option["label"]
        for key, value in option.get("set", {}).items():
            if changed.setdefault(key, value) != value:
                return None, "選的內容互相衝突，請選一樣的" + ("日期" if key == "date" else "步調" if key == "pace" else "設定")
        for key, values in option.get("remove", {}).items():
            new[key] = [v for v in new[key] if v not in values]
        if option.get("picks"):
            picks, sent = option["picks"], choice.get("picks")
            sent = sent if isinstance(sent, list) else []
            chosen = [(i, name) for i, name in picks["items"] if i in sent]
            if not chosen:
                return None, f"「{label}」至少要勾一個"
            ids = [i for i, _ in chosen]
            field = picks["field"]
            if picks["mode"] == "add":
                new[field] += [i for i in ids if i not in new[field]]
            else:
                new[field] = [v for v in new[field] if v not in ids]
            label += "：" + "、".join(name for _, name in chosen)
        if option.get("swap"):
            old_id, new_id = option["swap"]
            if any(old_id == o or new_id == n for o, n in swaps):
                return None, "選的內容互相衝突，同一個景點只能換一次"
            swaps.append([old_id, new_id])
        if option["accept"]:
            accepted.append(d["id"])
        replan = replan or option["replan"]
        decided.append(label)
    if swaps and replan:
        return None, "換景點和請 Claude 重新排不能一起選"
    new.update(changed)
    return {"request": new, "accepted": accepted, "replan": replan, "decided": decided, "swaps": swaps}, None
