"""規劃行程頁（journals/plan.html）和排好的行程頁（journals/plans/<id>.html）

規劃行程頁是一張表單，送出後呼叫本機的 scripts/serve.py 排行程
在 GitHub Pages 這種靜態網站上沒有後端，送出會顯示無法排行程，但已經排好的行程頁照樣可以看
排好的行程存成 plans/<id>.json（需求和結果），頁面可以隨時用目前的規則重新畫
城市寫在需求的 city 欄位，存檔、決定、修改、重新排都依這份行程的城市讀景點和交通資料
"""

import html
import json
import re
from datetime import date
from pathlib import Path

from planner.agent import find_conflicts
from planner.decisions import CATEGORY_ZH, PACE_ZH, apply_choices, build_decisions, preference_issues
from planner.render import CRAYON_JS, render_html
from planner.swaps import drop_stale_highlights, fit_swap, rain_plan
from planner.style import API_JS, PAPER_BG, PICK_CSS, TAPE_CSS
from planner.tune import tune_itinerary
from planner.data import (
    all_cities_note, city_data, city_info, date_problem, date_range, default_city, list_cities, money, normalize_request, start_location,
    unchecked_holidays)
from planner.validator import MEAL_RULES, validate

DEFAULT_REQUEST = {
    "date": "2027-01-12", "start_time": "08:00", "end_time": "21:00",
    "interests": [], "pace": "normal", "must_visit": [], "avoid": [],
}


def default_request(city=None):
    """規劃行程表單的預設值，預算依城市的幣別不同"""
    info = city_info(city)
    return {**DEFAULT_REQUEST, **info["default_request"], "city": info["id"], "start_location": info["default_start"]}


def _e(text):
    return html.escape(str(text), quote=True)


def revalidate(request, saved, places, transport):
    """用目前的規則重新檢查一次行程，補齊畫圖需要的資料"""
    validation = validate(saved["itinerary"], request, places, transport)
    decisions = build_decisions(request, saved, validation, places, transport)
    return {
        "itinerary": saved["itinerary"],
        "validation": validation,
        "decisions": decisions,
        "decided": saved.get("decided", []),
        "accepted": saved.get("accepted", []),
        "edited": saved.get("edited", False),
        "swapped": saved.get("swapped", False),
        "before_rain": saved.get("before_rain"),
        "unresolved": [m for d in decisions for m in d["messages"]],
        "status": "ok" if not decisions else "unresolved",
        "revisions": saved.get("revisions", 0),
        "llm_calls": saved.get("llm_calls", 0),
    }


def decide(site_dir, plan_id, choices, replan):
    """套用使用者在行程頁選的決定，更新同一份行程，回傳 (更新後的紀錄, None) 或 (None, 錯誤訊息)

    replan(request, accepted_rules) 會請 Claude 重新排，只有選到需要重排的選項才會呼叫
    """
    record = load_plan(site_dir, plan_id)
    if record is None:
        return None, "找不到這份行程"
    places, transport = city_data(record["request"])
    current = revalidate(record["request"], record, places, transport)
    chosen, error = apply_choices(record["request"], current["decisions"], choices)
    if error:
        return None, error
    accepted = list(dict.fromkeys(record.get("accepted", []) + chosen["accepted"]))
    if chosen["replan"]:
        problem = date_problem(chosen["request"], chosen["request"]["date"])
        if problem:
            return None, problem
        saved = plan_result(replan(chosen["request"], _accepted_rules({"accepted": accepted})))
    else:
        saved = {**record, "conflicts": [], "pref_issues": []}
        saved.pop("unresolved", None)
        if chosen["swaps"]:
            itinerary = record["itinerary"]
            for old, new in chosen["swaps"]:
                itinerary = itinerary and fit_swap(itinerary, old, new, chosen["request"], places, transport)
            before = len(current["validation"]["errors"])
            if itinerary is None or len(validate(itinerary, chosen["request"], places, transport)["errors"]) > before:
                return None, "這幾個景點一起換之後時間或預算排不下，請改選其他選項"
            saved["itinerary"] = drop_stale_highlights(itinerary, [places[o]["name"] for o, _ in chosen["swaps"]])
            saved["swapped"] = True
    saved = {**saved, "accepted": accepted, "decided": record.get("decided", []) + chosen["decided"]}
    saved.pop("before_rain", None)  # the plan moved on, going back would lose this decision
    save_plan(site_dir, plan_id, chosen["request"], saved, title=record.get("title"))
    return load_plan(site_dir, plan_id), None


def _accepted_rules(record):
    return [a.split(":", 1)[1] for a in record.get("accepted", []) if a.startswith("pref:")]


def _note(record, text):
    """把這次做了什麼記到「你的決定」，同樣的事只記一次"""
    return list(dict.fromkeys(record.get("decided", []) + [text]))


# what rain_swap changes, kept in before_rain so rain_undo can put it back
RAIN_KEYS = ("request", "itinerary", "decided", "swapped")


def rain_swap(site_dir, plan_id):
    """改成雨天行程：室外景點換成排得下的室內景點，不呼叫 Claude，回傳 (更新後的紀錄, None) 或 (None, 錯誤訊息)

    換法由伺服器依存好的行程重新算，不相信網頁送來的內容。原本的行程存在 before_rain，rain_undo 可以改回來
    """
    record = load_plan(site_dir, plan_id)
    if record is None:
        return None, "找不到這份行程"
    places, transport = city_data(record["request"])
    request = record["request"]
    rain = rain_plan(record["itinerary"], request, places, transport)
    if not rain["swaps"]:
        return None, "沒有可以換成室內的景點"
    text = "下雨改室內：" + "、".join(f"{places[o]['name']}換成{places[n]['name']}" for o, n in rain["swaps"])
    if rain["budget"] > request["budget"]:
        text += f"，預算加到 {money(rain['budget'], request)}"
        request = {**request, "budget": rain["budget"]}
    saved = {**record, "itinerary": rain["itinerary"], "swapped": True, "decided": _note(record, text),
             "before_rain": record.get("before_rain") or {k: record[k] for k in RAIN_KEYS if k in record}}
    save_plan(site_dir, plan_id, request, saved, title=record.get("title"))
    return load_plan(site_dir, plan_id), None


def rain_undo(site_dir, plan_id):
    """改回沒下雨的行程：恢復改用雨天行程之前的景點、預算和決定，不呼叫 Claude"""
    record = load_plan(site_dir, plan_id)
    if record is None:
        return None, "找不到這份行程"
    before = record.get("before_rain")
    if not before:
        return None, "這份行程沒有改用雨天行程"
    saved = {**{k: v for k, v in record.items() if k not in RAIN_KEYS and k != "before_rain"}, **before}
    save_plan(site_dir, plan_id, before["request"], saved, title=record.get("title"))
    return load_plan(site_dir, plan_id), None


def replan_plan(site_dir, plan_id, replan):
    """用同樣的需求請 Claude 重新排同一份行程，回傳 (更新後的紀錄, None) 或 (None, 錯誤訊息)"""
    record = load_plan(site_dir, plan_id)
    if record is None:
        return None, "找不到這份行程"
    problem = date_problem(record["request"], record["request"]["date"])
    if problem:
        return None, problem
    saved = {**plan_result(replan(record["request"], _accepted_rules(record))),
             "accepted": record.get("accepted", []), "decided": _note(record, "請 Claude 重新排一次")}
    save_plan(site_dir, plan_id, record["request"], saved, title=record.get("title"))
    return load_plan(site_dir, plan_id), None


MAX_STOPS = 20


def parse_stops(stops, places):
    """檢查手動修改送來的每一站，回傳 (照時間排好的 stops, None) 或 (None, 錯誤訊息)

    這裡只檢查格式，時間撞不撞、預算夠不夠交給 validator
    """
    if not isinstance(stops, list) or not 0 < len(stops) <= MAX_STOPS:
        return None, f"行程要有 1 到 {MAX_STOPS} 站"
    clean = []
    for s in stops:
        if not isinstance(s, dict):
            return None, "行程格式不對"
        start, end = str(s.get("start", "")), str(s.get("end", ""))
        if not (TIME_RE.match(start) and TIME_RE.match(end)):
            return None, "時間格式要是 HH:MM"
        if start >= end:
            return None, "每一站的結束時間要晚於開始時間"
        if s.get("type") == "place" and s.get("place_id") in places:
            clean.append({"type": "place", "place_id": s["place_id"], "start": start, "end": end})
        elif s.get("type") == "meal" and s.get("meal") in MEAL_RULES:
            clean.append({"type": "meal", "meal": s["meal"], "start": start, "end": end})
        else:
            return None, "只能選景點資料裡的景點或三餐"
    return sorted(clean, key=lambda s: (s["start"], s["end"])), None


def edit_plan(site_dir, plan_id, stops):
    """套用使用者手動改的行程，不呼叫 Claude，回傳 (更新後的紀錄, None) 或 (None, 錯誤訊息)

    原本的行程重點是 Claude 對舊安排的說明，改過之後就不準了，所以拿掉
    偏好問題也是針對舊行程的，一起清掉；硬性限制照樣由 validator 重新檢查
    """
    record = load_plan(site_dir, plan_id)
    if record is None:
        return None, "找不到這份行程"
    clean, error = parse_stops(stops, city_data(record["request"])[0])
    if error:
        return None, error
    saved = {**record, "itinerary": {"date": record["request"]["date"], "stops": clean},
             "conflicts": [], "pref_issues": [], "edited": True, "decided": _note(record, "手動修改行程")}
    saved.pop("unresolved", None)
    saved.pop("swapped", None)
    saved.pop("before_rain", None)
    save_plan(site_dir, plan_id, record["request"], saved, title=record.get("title"))
    return load_plan(site_dir, plan_id), None


# "（13:47 到 14:47）" in Claude's preference message, no longer true after the times change
OLD_TIMES_RE = re.compile(r"（\d\d:\d\d 到 \d\d:\d\d）")


def tune_plan(site_dir, plan_id):
    """對存好的行程做程式微調，不呼叫 Claude，回傳 (更新後的紀錄, None) 或 (None, 沒有改的原因)

    使用者決定過或手動改過的行程不動，免得蓋掉使用者的選擇
    """
    record = load_plan(site_dir, plan_id)
    if record is None:
        return None, "找不到這份行程"
    if any(record.get(k) for k in ("decided", "edited", "swapped", "accepted")):
        return None, "使用者決定或修改過，不動"
    request = record["request"]
    places, transport = city_data(request)
    itinerary, changes = tune_itinerary(record["itinerary"], request, places, transport)
    if not changes:
        return None, "不用微調"
    saved = {**record, "itinerary": itinerary, "tuned": record.get("tuned", []) + changes}
    conflicts = [message for _, _, message in find_conflicts(request, places)]
    issues = preference_issues(record, conflicts, validate(record["itinerary"], request, places, transport))
    saved.pop("unresolved", None)  # the validator lists what is left again
    saved["pref_issues"] = [{**i, "message": OLD_TIMES_RE.sub("", i["message"])} for i in issues]
    save_plan(site_dir, plan_id, record["request"], saved, title=record.get("title"))
    return load_plan(site_dir, plan_id), None


def plan_result(result):
    """plan_trip() 的結果裡，行程頁需要存下來的部分"""
    preference = result.get("preference") or {}
    issues = preference.get("issues", []) + preference.get("unchecked", [])
    return {
        **{k: result[k] for k in ("itinerary", "conflicts", "unresolved", "revisions", "llm_calls")},
        "pref_issues": [{"rule": i["rule"], "message": i["message"]} for i in issues],
        "tuned": result.get("tuned", []),
    }


BUDGET_FIELDS = ("budget", "breakfast_budget", "lunch_budget", "dinner_budget", "accommodation")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def parse_request(form):
    """檢查表單送來的需求，回傳 (request, None) 或 (None, 錯誤訊息)，景點依 form 的城市檢查"""
    if not isinstance(form, dict):
        return None, "需求格式不對"
    try:
        city = city_info(str(form.get("city") or default_city()))["id"]
    except KeyError:
        return None, "沒有這個城市的資料"
    places = city_data({"city": city})[0]
    try:
        valid = date.fromisoformat(str(form.get("date", ""))).isoformat() == form["date"]  # 20270112 also parses
    except ValueError:
        valid = False
    if not valid:
        return None, "日期格式要是 YYYY-MM-DD"
    problem = date_problem(city, form["date"])
    if problem:
        return None, problem
    for key in ("start_time", "end_time"):
        if not TIME_RE.match(str(form.get(key, ""))):
            return None, "時間格式要是 HH:MM"
    if form["start_time"] >= form["end_time"]:
        return None, "結束時間要晚於出發時間"
    budgets = {}
    for key in BUDGET_FIELDS:
        try:
            value = float(form.get(key, 0) or 0)
        except (TypeError, ValueError):
            return None, "預算要填數字"
        if not 0 <= value <= 100000:
            return None, "預算要填 0 以上的數字"
        budgets[key] = int(value) if value.is_integer() else value
    if form.get("pace") not in PACE_ZH:
        return None, "步調只能選悠閒、剛好或緊湊"
    start = form.get("start_location") or city_info(city)["default_start"]
    if start not in places:
        return None, "出發地點不在景點資料裡"
    lists = {}
    for key in ("interests", "must_visit", "avoid"):
        value = form.get(key) or []
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            return None, "興趣和景點要是清單"
        if key == "must_visit" and any(v not in places for v in value):
            return None, "一定要去的景點不在景點資料裡"
        lists[key] = [v for v in value if v in places or v in CATEGORY_ZH]
    request = {
        "city": city,
        "date": form["date"],
        "start_time": form["start_time"],
        "end_time": form["end_time"],
        **budgets,
        **lists,
        "pace": form["pace"],
        "start_location": start,
    }
    return request, None


def default_title(request):
    tags = [CATEGORY_ZH.get(c, c) for c in request.get("interests", [])][:3]
    return "・".join(tags) + "的一天" if tags else f"{city_info(request)['name']}的一天"


def save_plan(site_dir, plan_id, request, saved, title=None):
    """把一次排程存成 plans/<id>.json 和 plans/<id>.html，回傳相對於網站根目錄的連結"""
    request = normalize_request(request)
    places, transport = city_data(request)
    plan_dir = Path(site_dir) / "plans"
    plan_dir.mkdir(parents=True, exist_ok=True)
    result = revalidate(request, saved, places, transport)
    record = {
        "id": plan_id,
        "title": title or default_title(request),
        "request": request,
        **{k: saved[k] for k in ("itinerary", "conflicts", "unresolved", "pref_issues", "accepted", "decided",
                                 "edited", "swapped", "before_rain", "tuned", "revisions", "llm_calls") if k in saved},
        "status": result["status"],
    }
    (plan_dir / f"{plan_id}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    (plan_dir / f"{plan_id}.html").write_text(
        render_html(result, request, places, transport=transport, home="../", journal_href=find_journal(site_dir, record),
                    plan_id=plan_id), encoding="utf-8")
    return f"plans/{plan_id}.html"


def load_plan(site_dir, plan_id):
    """讀一份存好的行程，沒有就回傳 None"""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", str(plan_id)):
        return None
    path = Path(site_dir) / "plans" / f"{plan_id}.json"
    if not path.exists():
        return None
    record = json.loads(path.read_text(encoding="utf-8"))
    return {**record, "request": normalize_request(record["request"])}


def _stop_keys(stops):
    """行程的內容摘要，用來比對手帳和行程頁是不是同一趟（有些用餐會附帶 place_id，所以先看餐別）"""
    return sorted((s["start"], s["end"], s.get("meal") or s.get("place_id") or s.get("id")) for s in stops)


def find_plan(site_dir, journal):
    """找出這本手帳對應的一日行程頁連結，沒有就回傳 None

    同名的就是同一趟，檔名不一樣的（例如範例需求）才比對日期和每一站
    """
    if load_plan(site_dir, journal["id"]):
        return f"plans/{journal['id']}.html"
    wanted, matches = _stop_keys(journal["items"]), []
    for path in sorted((Path(site_dir) / "plans").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if record["request"]["date"] == journal["date"] and _stop_keys(record["itinerary"].get("stops", [])) == wanted:
            matches.append(record["id"])
    return f"plans/{matches[0]}.html" if matches else None


def find_journal(site_dir, record):
    """找出這份行程對應的手帳連結，沒有就回傳 None，比對方式和 find_plan 一樣"""
    if (Path(site_dir) / f"{record['id']}.json").exists():
        return f"{record['id']}.html"
    wanted = _stop_keys(record["itinerary"].get("stops", []))
    for path in sorted(Path(site_dir).glob("*.json")):
        journal = json.loads(path.read_text(encoding="utf-8"))
        if journal["date"] == record["request"]["date"] and _stop_keys(journal["items"]) == wanted:
            return journal["html"]
    return None


def rerender_plan(site_dir, href):
    """用存好的 JSON 重畫一份行程頁，做好新手帳之後呼叫，行程頁才會有回到手帳的連結"""
    record = load_plan(site_dir, Path(href).stem)
    return save_plan(site_dir, record["id"], record["request"], record, title=record.get("title"))


def list_plans(site_dir):
    """讀出所有排好的行程，日期新的在前"""
    plans = []
    for path in sorted((Path(site_dir) / "plans").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        plans.append({
            "href": f"plans/{record['id']}.html",
            "date": record["request"]["date"],
            "city": city_info(record["request"])["name"],
            "title": record.get("title") or default_title(record["request"]),
            "ok": record.get("status") == "ok",
        })
    return sorted(plans, key=lambda p: (p["date"], p["href"]), reverse=True)


def _chips(name, options, checked):
    return "".join(
        f'<label class="pick"><input type="checkbox" name="{name}" value="{_e(v)}"'
        f'{" checked" if v in checked else ""}><span>{_e(label)}</span></label>'
        for v, label in options
    )


def _city_part(city, req, active):
    """一個城市的出發地點、興趣、一定要去、不想去

    每個城市各一組，只有選到的城市顯示，其他城市的欄位停用，送出時不會帶上
    """
    places = city_data({"city": city["id"]})[0]
    place_list = sorted(places.values(), key=lambda p: p["name"])
    categories = sorted({c for p in place_list for c in p["categories"]}, key=lambda c: CATEGORY_ZH.get(c, c))
    cat_opts = [(c, CATEGORY_ZH.get(c, c)) for c in categories]
    place_opts = [(p["id"], p["name"]) for p in place_list]
    if not active:  # another city: start from its own defaults
        req = {**req, "interests": [], "must_visit": [], "avoid": [], "start_location": city["default_start"]}
    start = "".join(
        f'<option value="{_e(i)}"{" selected" if i == req["start_location"] else ""}>{_e(n)}</option>'
        for i, n in place_opts
    )
    off = "" if active else " hidden"
    part = f"""<div class="citypart" data-city="{_e(city['id'])}"{off}>
    <fieldset>
      <legend>出發地點</legend>
      <label class="field"><select name="start_location" aria-label="出發地點">{start}</select></label>
    </fieldset>
    <fieldset>
      <legend>興趣</legend>
      <div class="picks">{_chips('interests', cat_opts, req['interests'])}</div>
    </fieldset>
    <fieldset class="must">
      <legend>一定要去</legend>
      <div class="picks">{_chips('must_visit', place_opts, req['must_visit'])}</div>
    </fieldset>
    <fieldset class="avoid">
      <legend>不想去</legend>
      <div class="picks">{_chips('avoid', cat_opts + place_opts, req['avoid'])}</div>
    </fieldset>
    </div>"""
    # inactive parts are disabled so FormData skips them, even before the script runs
    return part if active else re.sub(r"<(input|select) ", r"<\1 disabled ", part)


def opening_days(cities):
    """每個城市每個景點哪幾天有開，給表單即時提醒一定要去的景點休館，判斷方式和 find_conflicts 一樣"""
    return {c["id"]: {p["id"]: {"name": p["name"], "days": [d for d, h in p["hours"].items() if h is not None],
                                "closed": p.get("closed_dates", [])}
                      for p in city_data({"city": c["id"]})[0].values()}
            for c in cities}


def render_plan_page(plans, request=None):
    """plans: list_plans() 的結果；request 是表單的預設值，city 決定一開始選哪個城市"""
    req = {**default_request((request or {}).get("city")), **(request or {})}
    cities = list_cities()
    city_picks = "".join(
        f'<label class="pick"><input type="radio" name="city" value="{_e(c["id"])}"'
        f'{" checked" if c["id"] == req["city"] else ""}><span>{_e(c["name"])}</span></label>'
        for c in cities
    )
    city_parts = "\n    ".join(_city_part(c, req, c["id"] == req["city"]) for c in cities)
    units = "".join(
        f'<span data-city="{_e(c["id"])}"{"" if c["id"] == req["city"] else " hidden"}>{_e(c["currency"]["name"])}</span>'
        for c in cities
    )
    defaults = json.dumps({c["id"]: c["default_request"] for c in cities})
    first_day, last_day = date_range()
    holidays = json.dumps({c["id"]: unchecked_holidays(c["id"]) for c in cities})
    open_days = json.dumps(opening_days(cities), ensure_ascii=False).replace("</", "<\\/")

    pace = "".join(
        f'<label class="pick"><input type="radio" name="pace" value="{k}"{" checked" if req["pace"] == k else ""}>'
        f'<span>{v}</span></label>'
        for k, v in PACE_ZH.items()
    )

    def num(key, label):
        return (f'<label class="field"><span>{label}</span>'
                f'<input type="number" name="{key}" min="0" step="1" value="{_e(req[key])}" required></label>')

    trips = "".join(
        f'<li><a class="trip" href="{_e(p["href"])}"><span class="d">{_e(p["date"])}</span>'
        f'<span class="t">{_e(p["title"])}<small>{_e(p["city"])}</small></span><span class="chip {"ok" if p["ok"] else "bad"}">'
        f'{"通過" if p["ok"] else "待決定"}</span></a></li>'
        for p in plans
    )
    trips_html = (f'<section class="paper list"><span class="tape">排好的行程</span><ol>{trips}</ol></section>'
                  if trips else "")
    crayon = CRAYON_JS.read_text(encoding="utf-8").replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>journey-atlas｜規劃行程</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Yellowtail&family=Gochi+Hand&family=Special+Elite&display=swap">
<style>
  :root {{
    --paper: #F8F7F3; --ink: #1E1E1E; --muted: #6f6a60; --line: #d9d3c6;
    --cobalt: #6B78B8; --cobaltD: #535F9A; --tomato: #B23A2A; --butter: #E3C46E;
    --orange: #D9954A; --olive: #7B9450; --pink: #D4878F;
  }}
  * {{ box-sizing: border-box; }}
  [hidden] {{ display: none !important; }}
  body {{
    margin: 0; color: var(--ink); min-height: 100vh;
    font-family: -apple-system, "PingFang TC", "Noto Sans TC", "Microsoft JhengHei", sans-serif;
    {PAPER_BG}
  }}
  header {{ display: flex; flex-wrap: wrap; align-items: flex-end; gap: 10px 24px; padding: 26px 32px 6px; }}
  header .brand {{ font-family: "Yellowtail", cursive; font-size: 30px; color: var(--cobalt); line-height: 1; transform: rotate(-3deg); }}
  header h1 {{ margin: 0; font-size: 26px; }}
  nav {{ margin-left: auto; display: flex; gap: 10px; }}
  .chip {{ position: relative; isolation: isolate; display: inline-block; padding: 3px 14px 5px; color: #fff; text-decoration: none;
          font: 17px "Gochi Hand", cursive; border: 0; cursor: pointer; background: none; transition: transform .15s; }}
  .chip::before {{ content: ""; position: absolute; inset: 0; z-index: -1; border-radius: 11px 15px 10px 14px;
                  background: var(--c, var(--cobalt)); filter: url(#cp-crayon); }}
  a.chip:hover, button.chip:hover {{ transform: translateY(-1px) rotate(-1.5deg); }}
  .chip.cobalt {{ --c: var(--cobalt); }} .chip.orange {{ --c: var(--orange); }}
  .chip.ok {{ --c: var(--olive); }} .chip.bad {{ --c: var(--tomato); }}
  main {{ display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(280px, 1fr); gap: 28px; padding: 18px 32px 40px; align-items: start; }}
  .paper {{ position: relative; background: #fff; border-radius: 6px 10px 7px 9px; padding: 28px 24px 22px; box-shadow: 0 6px 20px rgba(30,30,30,.12); }}
{TAPE_CSS}  fieldset {{ border: 0; margin: 0 0 18px; padding: 0; }}
  legend {{ padding: 0; margin-bottom: 8px; font: 18px "Gochi Hand", cursive; color: var(--cobaltD); }}
  .row {{ display: flex; flex-wrap: wrap; gap: 10px 14px; }}
  .field {{ display: flex; flex-direction: column; gap: 3px; font-size: 13px; color: var(--muted); }}
  .field input, .field select {{ font: 15px "Special Elite", monospace; color: var(--ink); padding: 6px 8px; min-width: 110px;
          background: var(--paper); border: 2px dashed var(--line); border-radius: 8px 5px 9px 6px; }}
  .field input[type=number] {{ width: 110px; }}
  .citypart .field {{ max-width: 320px; }}
  .must .pick.closed span {{ --c: var(--tomato); color: var(--tomato); text-decoration: line-through 2px; }}
  .must .pick.closed input:checked + span {{ color: #fff; }}
  .closed-hint {{ margin: 10px 0 0; color: var(--tomato); font-size: 15px; line-height: 1.6; }}
  .closed-hint[hidden] {{ display: none; }}
  .field input:focus, .field select:focus {{ outline: none; border-color: var(--cobalt); }}
{PICK_CSS}  .must {{ --c: var(--olive); }} .avoid {{ --c: var(--tomato); }} .pace {{ --c: var(--orange); }}
  .actions {{ display: flex; align-items: center; gap: 16px; margin-top: 8px; }}
  .actions .chip {{ font-size: 21px; padding: 5px 22px 7px; }}
  .actions .chip[disabled] {{ cursor: progress; opacity: .7; }}
  #status {{ font: 14px "Special Elite", monospace; color: var(--muted); }}
  #status.error {{ color: var(--tomato); }}
  .list ol {{ list-style: none; margin: 0; padding: 0; }}
  .trip {{ display: grid; grid-template-columns: auto 1fr auto; gap: 10px; align-items: center; padding: 10px 6px;
          color: inherit; text-decoration: none; border-bottom: 2px dashed var(--line); }}
  .trip:hover .t {{ color: var(--cobaltD); }}
  .trip .d {{ font: 13px "Special Elite", monospace; color: var(--muted); }}
  .trip .t small {{ margin-left: 8px; font-size: 12px; color: var(--muted); }}
  .trip .chip {{ font-size: 14px; padding: 1px 10px 3px; }}
  footer {{ padding: 0 32px 28px; color: var(--muted); font-size: 13px; line-height: 1.7; }}
  @media (max-width: 900px) {{ main {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<header>
  <div class="brand">journey atlas</div>
  <h1>規劃行程</h1>
  <nav><a class="chip cobalt" href="index.html">回到地球</a></nav>
</header>
<main>
  <form class="paper" id="planForm">
    <span class="tape">一日行程</span>
    <fieldset class="city">
      <legend>城市</legend>
      <div class="picks">{city_picks}</div>
    </fieldset>
    <fieldset>
      <legend>日期和時間</legend>
      <div class="row">
        <label class="field"><span>日期</span><input type="date" name="date" min="{first_day}" max="{last_day}" value="{_e(req['date'])}" required></label>
        <label class="field"><span>出發</span><input type="time" name="start_time" value="{_e(req['start_time'])}" required></label>
        <label class="field"><span>結束</span><input type="time" name="end_time" value="{_e(req['end_time'])}" required></label>
      </div>
    </fieldset>
    <fieldset>
      <legend>預算（{units}）</legend>
      <div class="row">
        {num('budget', '當天總預算')}{num('breakfast_budget', '早餐')}{num('lunch_budget', '午餐')}
        {num('dinner_budget', '晚餐')}{num('accommodation', '住宿')}
      </div>
    </fieldset>
    <fieldset class="pace">
      <legend>步調</legend>
      <div class="picks">{pace}</div>
    </fieldset>
    {city_parts}
    <p class="closed-hint" id="closedHint" role="status" aria-live="polite" hidden></p>
    <div class="actions">
      <button class="chip orange" type="submit" id="submitBtn">排行程</button>
      <span id="status" role="status" aria-live="polite"></span>
    </div>
  </form>
  {trips_html}
</main>
<footer>{_e(all_cities_note())}</footer>
<script>{crayon}</script>
<script>{API_JS}</script>
<script>
  document.body.insertAdjacentHTML("afterbegin", CP_DEFS);
  const form = document.getElementById("planForm");
  const btn = document.getElementById("submitBtn");
  const status = document.getElementById("status");
  const NUMS = ["budget", "breakfast_budget", "lunch_budget", "dinner_budget", "accommodation"];
  const LISTS = ["interests", "must_visit", "avoid"];
  const CITY_DEFAULTS = {defaults};
  const OPEN_DAYS = {open_days};
  const UNCHECKED_HOLIDAYS = {holidays};  // closures on these days are not in the data yet
  const DAY_KEYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];
  const DAY_ZH = {{ sun: "星期日", mon: "星期一", tue: "星期二", wed: "星期三", thu: "星期四", fri: "星期五", sat: "星期六" }};
  const closedHint = document.getElementById("closedHint");
  let city = form.querySelector("input[name=city]:checked").value;

  function showCity(c) {{
    form.querySelectorAll("[data-city]").forEach(el => {{
      const on = el.dataset.city === c;
      el.hidden = !on;
      el.querySelectorAll("input, select").forEach(i => {{ i.disabled = !on; }});
    }});
  }}

  form.querySelectorAll("input[name=city]").forEach(r => r.addEventListener("change", () => {{
    for (const k of NUMS) {{  // budgets still at the old city's defaults follow the new currency
      const el = form.elements[k];
      if (Number(el.value) === CITY_DEFAULTS[city][k]) el.value = CITY_DEFAULTS[r.value][k];
    }}
    city = r.value;
    showCity(city);
    checkClosed();
  }}));

  // must-visit places closed on the chosen day are crossed out and named before anything is sent to Claude
  function checkClosed() {{
    const day = form.elements.date.value, key = day ? DAY_KEYS[new Date(day + "T12:00").getDay()] : null;
    const names = [];
    form.querySelectorAll(`.citypart[data-city="${{city}}"] input[name=must_visit]`).forEach(i => {{
      const p = OPEN_DAYS[city][i.value];
      const closed = Boolean(key) && (!p.days.includes(key) || p.closed.includes(day));
      i.closest(".pick").classList.toggle("closed", closed);
      if (closed && i.checked) names.push(p.name);
    }});
    const holiday = UNCHECKED_HOLIDAYS[city].includes(day) ? `還沒整理 ${{day}} 的節日休館資料，請選其他天` : "";
    form.elements.date.setCustomValidity(holiday);
    closedHint.textContent = holiday || (names.length ? `${{names.join("、")}}在 ${{day}}（${{DAY_ZH[key]}}）休館` : "");
    closedHint.hidden = !closedHint.textContent;
  }}
  form.addEventListener("change", checkClosed);
  checkClosed();

  function collect() {{
    const fd = new FormData(form);
    const req = {{}};
    for (const [k, v] of fd.entries()) {{
      if (LISTS.includes(k)) continue;
      req[k] = NUMS.includes(k) ? Number(v) : v;
    }}
    for (const k of LISTS) req[k] = fd.getAll(k);
    return req;
  }}

  form.addEventListener("submit", async (ev) => {{
    ev.preventDefault();
    btn.disabled = true;
    status.className = "";
    status.textContent = "Claude 排程中……";
    try {{
      const data = await apiPostWatched("api/plan", collect(), status);
      location.href = data.href;
    }} catch (err) {{
      status.className = "error";
      status.textContent = err.message;
      btn.disabled = false;
    }}
  }});
</script>
</body>
</html>
"""


def write_plan_page(site_dir):
    out = Path(site_dir) / "plan.html"
    out.write_text(render_plan_page(list_plans(site_dir)), encoding="utf-8")
    return out
