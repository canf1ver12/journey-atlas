"""排程、偏好檢查、修正三種 Prompt 和對應的 JSON Schema"""

import json

from planner.data import city_info, currency_name, start_location, ticket_price, to_hhmm, to_minutes, weekday_of
from planner.travel import estimate_leg, transit_label
from planner.validator import LONG_GAP_MIN, MEAL_RULES, WEEKDAY_ZH

# ---------- JSON Schema ----------

TIME_PATTERN = "^([01][0-9]|2[0-3]):[0-5][0-9]$"

ITINERARY_SCHEMA = {
    "type": "object",
    "properties": {
        "date": {"type": "string"},
        "stops": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": ["place", "meal"]},
                    "place_id": {"type": "string"},
                    "meal": {"type": "string", "enum": ["breakfast", "lunch", "dinner"]},
                    "start": {"type": "string", "pattern": TIME_PATTERN},
                    "end": {"type": "string", "pattern": TIME_PATTERN},
                },
                "required": ["type", "start", "end"],
            },
        },
        "highlights": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 2,
            "maxItems": 4,
        },
    },
    "required": ["date", "stops", "highlights"],
}

HIGHLIGHTS_RULE = """highlights 用 2 到 4 點條列，每點一句話、25 個字以內，用繁體中文、台灣用語
不要重複時間、花費、預算的數字，這些畫面上已經有了，只寫安排的理由，例如為什麼先去哪裡、避開了什麼"""

# interests 要看語意，交給 Claude 判斷；其他 3 條數得出來，由 planner/agent.py 用程式檢查
PREFERENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "pass": {"type": "boolean"},
        "message": {"type": "string"},
    },
    "required": ["pass", "message"],
}

PACE_RULES = {
    "relaxed": "輕鬆：2 到 3 個景點",
    "normal": "普通：3 到 4 個景點",
    "packed": "緊湊：5 個以上景點",
}
# The same rules as numbers (min, max), None means no upper limit
PACE_RANGE = {"relaxed": (2, 3), "normal": (3, 4), "packed": (5, None)}

# ---------- System prompts ----------

PLANNER_SYSTEM = """你是一日行程規劃助手，城市寫在使用者需求裡
你只能使用提供的景點清單，景點用 place_id 表示，絕對不能加入清單以外的地方
你要排出一份不超支、不撞開放時間、移動時間合理的一日行程，並且符合使用者偏好
""" + HIGHLIGHTS_RULE

CHECKER_SYSTEM = """你是旅遊行程的偏好檢查員，只檢查行程裡的景點是否符合使用者的興趣
你不需要檢查預算、時間、開放時間、景點數量、一定要去和不想去的景點，那些由程式檢查
符合就把 pass 設成 true，不符合就設成 false
不符合時，message 用繁體中文具體說明是哪個景點不符合、建議怎麼改
建議替換的景點只能從「當天有開的景點」裡面選"""

REVISER_SYSTEM = """你是一日行程規劃助手，負責修正一份有問題的行程，城市寫在使用者需求裡
你會收到原本的行程，以及程式檢查和偏好檢查找到的問題
請修正所有問題，盡量保留原本沒問題的部分
你只能使用提供的景點清單，景點用 place_id 表示，絕對不能加入清單以外的地方
""" + HIGHLIGHTS_RULE + "\n第一點寫這次改了什麼"

# ---------- 共用的情境資訊 ----------


def _places_block(request, places, with_tools=True):
    date_str = request["date"]
    day = weekday_of(date_str)
    unit = currency_name(request)
    lines = []
    for p in places.values():
        if not with_tools:
            # 對照組：不提供程式查好的當天開放時間，讓 Claude 自己判斷
            lines.append(
                f"- {p['id']}｜{p['name']}（{p['name_en']}）｜類別：{', '.join(p['categories'])}"
                f"｜門票 {ticket_price(p, date_str):g} {unit}｜建議停留 {p['duration_min']} 分鐘"
            )
            continue
        hours = p["hours"].get(day)
        if hours is None or date_str in p.get("closed_dates", []):
            hours_text = "當天休館"
        elif hours == ["00:00", "23:59"]:
            hours_text = "全天開放"
        else:
            hours_text = f"{hours[0]} 到 {hours[1]}"
            before = p.get("last_entry_before_close_min", 0)
            if before:
                hours_text += f"，最後入場 {to_hhmm(to_minutes(hours[1]) - before)}"
        lines.append(
            f"- {p['id']}｜{p['name']}（{p['name_en']}）｜類別：{', '.join(p['categories'])}"
            f"｜門票 {ticket_price(p, date_str):g} {unit}｜建議停留 {p['duration_min']} 分鐘｜{hours_text}"
        )
    return "\n".join(lines)


def _travel_block(request, places, transport):
    """事先算好的移動時間表，扮演「查距離的工具」"""
    start_id = start_location(request)
    ids = list(places)
    if start_id not in ids:
        ids.insert(0, start_id)
    mode_zh = {"walk": "步行", "transit": transit_label(transport)}
    lines = []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            leg = estimate_leg(places[a], places[b], transport)
            lines.append(f"- {a} ↔ {b}：{leg['minutes']} 分鐘（{mode_zh[leg['mode']]}）")
    return "\n".join(lines)


def interest_rule(request):
    """興趣檢查的標準，排程和修正時先講清楚，免得排好才被退回；沒選興趣就不用提"""
    if not request.get("interests"):
        return ""
    return """
- 符合興趣的景點要超過一半（剛好一半不算），一定要去的景點符合興趣也算在內
- 湊不到一半以上時，在步調範圍內少排一個不符合的景點，不要硬塞，也不要把停留時間壓到建議的一半以下"""


def _rules_block(request, transport):
    fares = transport["fares"]
    unit = currency_name(request)
    meals = "\n".join(
        f"  - {key}（{r['name']}）：{r['window'][0]} 到 {r['window'][1]} 之間，至少 {r['min_duration']} 分鐘"
        for key, r in MEAL_RULES.items()
    )
    return f"""硬性規則（程式會逐條檢查，違反就會被退回）：
1. 總花費 = 門票 + 交通 + 有排的餐的餐費 + 住宿，不能超過總預算
2. 抵達景點的時間不能早於開門、不能晚於最後入場，離開時間不能晚於關門
3. 當天休館的景點不能排
4. 前一站結束時間 + 移動時間 <= 下一站開始時間。用餐視為在前一個景點附近，用餐前後不算移動時間
5. 第一站不能早於出發時間，最後一站不能晚於結束時間
6. 早餐可以不吃，午餐和晚餐一定要排，時段如下：
{meals}
7. 同一個景點只能排一次
8. 只能用清單裡的 place_id
交通費：{fare_rule(fares, unit, transit_label(transport))}

盡量做到（不能因此違反硬性規則或步調的景點數量）：
- 兩站之間扣掉移動時間，空檔不要超過 {LONG_GAP_MIN} 分鐘，特別是下午最後一個景點到晚餐之間
- 空檔太長時，先把景點往後排或在開放時間內多留一點時間，景點數量還沒到步調上限再多排一個{interest_rule(request)}"""


def _request_block(request, places):
    def names(ids):
        return "、".join(f"{i}（{places[i]['name']}）" if i in places else i for i in ids) or "無"

    day_zh = WEEKDAY_ZH[weekday_of(request["date"])]
    start_id = start_location(request)
    city, unit = city_info(request), currency_name(request)
    return f"""使用者需求：
- 城市：{city['name']}（{city['name_local']}，{city['country']}），金額都是{unit}
- 日期：{request['date']}（{day_zh}）
- 活動時間：{request['start_time']} 到 {request['end_time']}
- 出發地點：{start_id}
- 總預算：{request['budget']:g} {unit}
- 餐費：早餐 {request.get('breakfast_budget', 0):g}、午餐 {request.get('lunch_budget', 0):g}、晚餐 {request.get('dinner_budget', 0):g} {unit}
- 住宿：{request.get('accommodation', 0):g} {unit}
- 興趣：{'、'.join(request.get('interests', [])) or '無'}
- 步調：{PACE_RULES.get(request.get('pace', 'normal'))}
- 一定要去：{names(request.get('must_visit', []))}
- 不想去（景點或類別）：{'、'.join(request.get('avoid', [])) or '無'}"""


def _context(request, places, transport, with_tools=True):
    if not with_tools:
        return f"""{_request_block(request, places)}

景點清單（place_id｜名稱｜類別｜當天門票｜建議停留）：
{_places_block(request, places, with_tools=False)}

開放時間和移動時間請依照你對{city_info(request)['name']}的了解自行判斷

{_rules_block(request, transport)}"""
    return f"""{_request_block(request, places)}

景點清單（place_id｜名稱｜類別｜當天門票｜建議停留｜當天開放時間）：
{_places_block(request, places)}

移動時間表（兩個方向相同）：
{_travel_block(request, places, transport)}

{_rules_block(request, transport)}"""


# ---------- 三種 Prompt ----------


def fare_rule(fares, unit, label="大眾運輸"):
    """交通費的算法，沒有一日票的城市就只算單程票；開車的城市每段算油錢和停車（fares.ride_name）"""
    rule = f"每段「{label}」算一次{fares.get('ride_name', '單程票')} {fares['single_ride']:g} {unit}"
    if fares.get("day_ticket") is not None:
        rule += f"，總額超過一日票 {fares['day_ticket']:g} {unit}時以一日票計算"
    return rule + "，步行免費"


def planner_prompt(request, places, transport, with_tools=True):
    return f"""{_context(request, places, transport, with_tools)}

請排出 {request['date']} 的一日行程，stops 依時間先後排列，date 填 {request['date']}"""


def checker_prompt(request, itinerary, places):
    lines = []
    for s in sorted(itinerary.get("stops", []), key=lambda x: x.get("start", "")):
        if s.get("type") == "place":
            p = places.get(s.get("place_id"))
            label = f"{p['id']}（{p['name']}，類別：{', '.join(p['categories'])}）" if p else f"{s.get('place_id')}（不在清單中）"
        else:
            label = f"用餐：{s.get('meal')}"
        lines.append(f"- {s.get('start')} 到 {s.get('end')}：{label}")
    n_places = sum(1 for s in itinerary.get("stops", []) if s.get("type") == "place")
    date_str, day = request["date"], weekday_of(request["date"])
    open_ids = [p["id"] for p in places.values()
                if p["hours"].get(day) is not None and date_str not in p.get("closed_dates", [])]

    return f"""{_request_block(request, places)}

要檢查的行程（共 {n_places} 個景點）：
{chr(10).join(lines)}

當天有開的景點：{', '.join(open_ids)}

請檢查景點類別是否大致符合使用者興趣（不用每個都符合，但要超過一半，剛好一半不算）
使用者一定要去的景點，符合興趣就算符合，不符合也不要算成問題，因為那是使用者自己選的"""


def reviser_prompt(request, itinerary, hard_errors, pref_issues, places, transport, warnings=(), with_tools=True):
    problems = [f"- [程式檢查] {e['message']}" for e in hard_errors]
    problems += [f"- [偏好檢查：{i['rule']}] {i['message']}" for i in pref_issues]
    tips = ""
    if warnings:
        tips = "\n\n可以順便改善（不是必要）：\n" + "\n".join(f"- {w['message']}" for w in warnings)
    return f"""{_context(request, places, transport, with_tools)}

原本的行程：
{json.dumps(itinerary, ensure_ascii=False, indent=2)}

找到的問題：
{chr(10).join(problems)}{tips}

請修正上面所有問題，輸出修正後的完整行程"""
