"""硬性限制檢查：整個系統的裁判，只用純程式邏輯，不准呼叫 LLM

行程格式：
{
  "date": "2027-01-12",
  "stops": [
    {"type": "meal",  "meal": "breakfast", "start": "08:00", "end": "08:30"},
    {"type": "place", "place_id": "frauenkirche", "start": "09:00", "end": "09:30"},
    ...
  ]
}

用餐地點視為在前一個景點附近，所以用餐前後不另外算移動時間
"""

from planner.data import ticket_price, to_hhmm, to_minutes, weekday_of
from planner.travel import estimate_leg, transport_cost

MEAL_RULES = {
    "breakfast": {"name": "早餐", "window": ("07:00", "10:00"), "min_duration": 30},
    "lunch": {"name": "午餐", "window": ("11:30", "14:30"), "min_duration": 45},
    "dinner": {"name": "晚餐", "window": ("17:30", "21:00"), "min_duration": 60},
}

MEAL_BUDGET_KEYS = {
    "breakfast": "breakfast_budget_eur",
    "lunch": "lunch_budget_eur",
    "dinner": "dinner_budget_eur",
}

DEFAULT_START_LOCATION = "marienplatz"

LONG_GAP_MIN = 90

WEEKDAY_ZH = {"mon": "星期一", "tue": "星期二", "wed": "星期三", "thu": "星期四",
              "fri": "星期五", "sat": "星期六", "sun": "星期日"}


def _eur(x):
    """12.0 -> '12'，12.5 -> '12.5'"""
    return f"{x:g}"


def required_meals(start_time, end_time):
    """哪些餐一定要排：早餐可以不吃，午餐和晚餐一定要吃

    參數保留 start_time / end_time，之後如果規則改成依時間判斷不用改呼叫的地方
    """
    return ["lunch", "dinner"]


def _meal_fits(meal, start_time, end_time):
    rule = MEAL_RULES[meal]
    win_start, win_end = (to_minutes(t) for t in rule["window"])
    overlap = min(to_minutes(end_time), win_end) - max(to_minutes(start_time), win_start)
    return overlap >= rule["min_duration"]


def _error(code, message, stop_index=None):
    return {"code": code, "message": message, "stop_index": stop_index}


def validate(itinerary, request, places, transport):
    """檢查行程是否符合所有硬性限制

    回傳：
    {
      "ok": bool,
      "errors": [{"code", "message", "stop_index"}],
      "warnings": [...],
      "cost": {"tickets", "transport", "meals", "accommodation", "total", "budget"},
      "legs": [{"to_stop", "mode", "minutes", "distance_km"}],
    }
    """
    errors, warnings, legs = [], [], []
    date_str = request["date"]
    stops = itinerary.get("stops", [])

    # 0. 基本格式：時間要能解析，開始要早於結束
    parsed = []
    for i, stop in enumerate(stops):
        try:
            start, end = to_minutes(stop["start"]), to_minutes(stop["end"])
        except (KeyError, ValueError, AttributeError):
            errors.append(_error("bad_format", f"第 {i + 1} 站的時間格式錯誤", i))
            continue
        if start >= end:
            errors.append(_error("bad_format", f"第 {i + 1} 站的開始時間沒有早於結束時間", i))
            continue
        parsed.append((i, stop, start, end))

    if itinerary.get("date") and itinerary["date"] != date_str:
        errors.append(_error("wrong_date", f"行程日期 {itinerary['date']} 和使用者指定的 {date_str} 不同"))

    # 依照開始時間排序，避免 LLM 給的順序亂掉
    parsed.sort(key=lambda x: x[2])

    day = weekday_of(date_str)
    day_start, day_end = to_minutes(request["start_time"]), to_minutes(request["end_time"])

    # 5. 整天行程要在活動時間內
    if parsed:
        first_i, _, first_start, _ = parsed[0]
        last_i, _, _, last_end = parsed[-1]
        if first_start < day_start:
            errors.append(_error("outside_day", f"第一站 {to_hhmm(first_start)} 開始，早於出發時間 {request['start_time']}", first_i))
        if last_end > day_end:
            errors.append(_error("outside_day", f"最後一站 {to_hhmm(last_end)} 結束，晚於結束時間 {request['end_time']}", last_i))

    start_id = request.get("start_location") or DEFAULT_START_LOCATION
    current_place = places.get(start_id)
    prev_end, prev_i = day_start, None

    seen_places = set()
    meals_seen = {}
    tickets = 0.0
    transit_rides = 0

    for i, stop, start, end in parsed:
        stop_type = stop.get("type")

        if stop_type == "place":
            pid = stop.get("place_id")
            place = places.get(pid)

            # 8. 只能用資料裡的景點
            if place is None:
                errors.append(_error("unknown_place", f"第 {i + 1} 站的景點「{pid}」不在景點資料裡", i))
                prev_end, prev_i = end, i
                continue

            name = place["name"]

            # 7. 同一個景點不重複
            if pid in seen_places:
                errors.append(_error("duplicate_place", f"{name}重複出現", i))
            seen_places.add(pid)

            # 4. 前一站結束 + 移動時間 <= 這一站開始
            leg = estimate_leg(current_place, place, transport) if current_place else {"mode": "none", "minutes": 0, "distance_km": 0.0}
            legs.append({"to_stop": i, **leg})
            if leg["mode"] == "transit":
                transit_rides += 1
            earliest = prev_end + leg["minutes"]
            if start < earliest:
                where = "出發地" if prev_i is None else f"第 {prev_i + 1} 站"
                errors.append(_error(
                    "time_conflict",
                    f"從{where}到{name}需要約 {leg['minutes']} 分鐘，最早 {to_hhmm(earliest)} 才能抵達，"
                    f"但行程排 {to_hhmm(start)} 開始",
                    i,
                ))

            # 3. 公休日
            hours = place["hours"].get(day)
            if hours is None or date_str in place.get("closed_dates", []):
                errors.append(_error("closed_day", f"{name}在 {date_str}（{WEEKDAY_ZH[day]}）休館", i))
            else:
                # 2. 開放時間和最後入場
                open_t, close_t = to_minutes(hours[0]), to_minutes(hours[1])
                last_entry = close_t - place.get("last_entry_before_close_min", 0)
                if start < open_t:
                    errors.append(_error("before_open", f"{name} {hours[0]} 才開門，但行程排 {to_hhmm(start)} 抵達", i))
                if start > last_entry:
                    errors.append(_error("after_last_entry", f"{name}最後入場是 {to_hhmm(last_entry)}，但行程排 {to_hhmm(start)} 抵達", i))
                if end > close_t:
                    errors.append(_error("after_close", f"{name} {hours[1]} 就關門，但行程排到 {to_hhmm(end)}", i))

            # 停留時間太短只給警告，不算錯誤
            if end - start < place["duration_min"] / 2:
                warnings.append(_error("short_stay", f"{name}只停留 {end - start} 分鐘，建議至少 {place['duration_min']} 分鐘", i))

            tickets += ticket_price(place, date_str)
            current_place = place

        elif stop_type == "meal":
            meal = stop.get("meal")
            rule = MEAL_RULES.get(meal)
            if rule is None:
                errors.append(_error("bad_format", f"第 {i + 1} 站的餐別「{meal}」無法辨識", i))
            else:
                if meal in meals_seen:
                    errors.append(_error("duplicate_meal", f"{rule['name']}排了兩次", i))
                meals_seen[meal] = i
                win_start, win_end = (to_minutes(t) for t in rule["window"])
                if start < win_start or end > win_end:
                    errors.append(_error(
                        "meal_window",
                        f"{rule['name']}要在 {rule['window'][0]} 到 {rule['window'][1]} 之間，"
                        f"但行程排 {stop['start']} 到 {stop['end']}",
                        i,
                    ))
                if end - start < rule["min_duration"]:
                    errors.append(_error("meal_too_short", f"{rule['name']}至少要 {rule['min_duration']} 分鐘，但只排了 {end - start} 分鐘", i))

            # 用餐地點視為在前一站附近，不算移動時間，但不能和前一站重疊
            if start < prev_end:
                errors.append(_error("time_conflict", f"第 {i + 1} 站在 {to_hhmm(start)} 開始，但前一站到 {to_hhmm(prev_end)} 才結束", i))

        else:
            errors.append(_error("bad_format", f"第 {i + 1} 站的類型「{stop_type}」無法辨識，只能是 place 或 meal", i))

        # 兩站之間空太久只給警告，例如下午逛完沒事做、一直等到晚餐
        if prev_i is not None:
            travel_min = legs[-1]["minutes"] if stop_type == "place" and legs and legs[-1]["to_stop"] == i else 0
            idle = start - prev_end - travel_min
            if idle > LONG_GAP_MIN:
                warnings.append(_error("long_gap", f"{to_hhmm(prev_end)} 到 {to_hhmm(start)} 之間有 {idle} 分鐘空檔，可以多排一個景點或休息", i))

        prev_end, prev_i = max(prev_end, end), i

    # 6. 必須的餐都要有
    for meal in required_meals(request["start_time"], request["end_time"]):
        if meal not in meals_seen:
            rule = MEAL_RULES[meal]
            message = f"缺少{rule['name']}（{rule['window'][0]} 到 {rule['window'][1]}，至少 {rule['min_duration']} 分鐘）"
            if not _meal_fits(meal, request["start_time"], request["end_time"]):
                message += f"。活動時間 {request['start_time']} 到 {request['end_time']} 排不下{rule['name']}，要調整出發或結束時間"
            errors.append(_error("missing_meal", message))

    # 1. 預算
    meals_cost = sum(request.get(MEAL_BUDGET_KEYS[m], 0) for m in meals_seen)
    transport_eur = transport_cost(transit_rides, transport)
    accommodation = request.get("accommodation_eur", 0)
    total = round(tickets + transport_eur + meals_cost + accommodation, 2)
    budget = request["budget_eur"]
    if total > budget:
        errors.append(_error(
            "over_budget",
            f"總花費 {_eur(total)} 歐元超過預算 {_eur(budget)} 歐元（門票 {_eur(tickets)}、交通 {_eur(transport_eur)}、"
            f"三餐 {_eur(meals_cost)}、住宿 {_eur(accommodation)}），超出 {_eur(round(total - budget, 2))} 歐元",
        ))

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "cost": {
            "tickets": round(tickets, 2),
            "transport": transport_eur,
            "meals": meals_cost,
            "accommodation": accommodation,
            "total": total,
            "budget": budget,
        },
        "legs": legs,
    }
