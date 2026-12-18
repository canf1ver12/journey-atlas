"""把行程裡的一個景點換成另一個（純程式，不呼叫 Claude）

換進同一個時段，換完交給 validator 重新檢查，只留下換了之後時間沒有變得更糟的組合
門票比較貴而超出預算的不直接丟掉，算出預算要加到多少，讓使用者自己決定
「需要你決定」的換景點選項和雨天備案都用這裡
"""

import math

from planner.data import start_location, to_hhmm, to_minutes, weekday_of
from planner.travel import estimate_leg
from planner.validator import validate

MAX_SWAP_OPTIONS = 4
MIN_SWAP_MIN = 20  # a swapped-in place gets at least this long, and at least half its suggested stay


def is_open(place, date_str):
    return place["hours"].get(weekday_of(date_str)) is not None and date_str not in place.get("closed_dates", [])


def planned_places(itinerary):
    return [s.get("place_id") for s in itinerary.get("stops", []) if s.get("type") == "place"]


def is_avoided(place, request):
    avoid = set(request.get("avoid", []))
    return place["id"] in avoid or bool(set(place["categories"]) & avoid)


def swap_stop(itinerary, old, new):
    """把 old 那一站換成 new，時間不變；行程重點有提到 old 的拿掉，因為已經不準了"""
    stops = []
    for s in itinerary.get("stops", []):
        if s.get("place_id") != old:
            stops.append(dict(s))
        elif s.get("type") == "place":
            stops.append({**s, "place_id": new})
        else:  # a meal eaten at the old place: it no longer has a place
            stops.append({k: v for k, v in s.items() if k != "place_id"})
    return {**itinerary, "stops": stops}


def fit_swap(itinerary, old, new, request, places, transport):
    """把 old 換成 new，必要時在原本的時段裡把開始往後挪、結束往前挪，讓出移動時間、配合開門和關門

    回傳換好的行程；時段剩下的時間不夠就回傳 None。用餐視為在前一個景點附近，和 validator 一樣
    """
    stops = itinerary.get("stops", [])
    place, hours = places[new], places[new]["hours"].get(weekday_of(request["date"]))
    try:
        order = sorted(range(len(stops)), key=lambda i: (to_minutes(stops[i]["start"]), to_minutes(stops[i]["end"])))
        pos = next(k for k, i in enumerate(order) if stops[i].get("type") == "place" and stops[i].get("place_id") == old)
        start, end = to_minutes(stops[order[pos]]["start"]), to_minutes(stops[order[pos]]["end"])
        prev_loc, prev_end = places.get(start_location(request)), to_minutes(request["start_time"])
        for i in order[:pos]:
            prev_end = to_minutes(stops[i]["end"])
            if stops[i].get("type") == "place" and stops[i].get("place_id") in places:
                prev_loc = places[stops[i]["place_id"]]
    except (KeyError, ValueError, StopIteration):
        return None
    if hours is None:
        return None
    if prev_loc:
        start = max(start, prev_end + estimate_leg(prev_loc, place, transport)["minutes"])
    start = max(start, to_minutes(hours[0]))
    end = min(end, to_minutes(hours[1]))
    if pos + 1 < len(order):
        nxt = stops[order[pos + 1]]
        if nxt.get("type") == "place" and nxt.get("place_id") in places:
            end = min(end, to_minutes(nxt["start"]) - estimate_leg(place, places[nxt["place_id"]], transport)["minutes"])
    if end - start < max(MIN_SWAP_MIN, -(-place["duration_min"] // 2)):
        return None
    swapped = swap_stop(itinerary, old, new)
    swapped["stops"][order[pos]] = {**swapped["stops"][order[pos]], "start": to_hhmm(start), "end": to_hhmm(end)}
    return swapped


def drop_stale_highlights(itinerary, removed_names):
    if "highlights" not in itinerary:
        return itinerary
    keep = [h for h in itinerary["highlights"] if not any(n in h for n in removed_names)]
    return {**itinerary, "highlights": keep}


def _other_errors(validation):
    return sum(1 for e in validation["errors"] if e["code"] != "over_budget")


def needed_budget(itinerary, request, places, transport, base):
    """換完之後排不排得下：時間方面的錯誤變多就回傳 None，否則回傳需要的預算（沒超支就是原本的預算）

    base 是換之前的 validate() 結果
    """
    if itinerary is None:
        return None
    after = validate(itinerary, request, places, transport)
    if _other_errors(after) > _other_errors(base):
        return None
    return max(request["budget"], math.ceil(after["cost"]["total"]))


def candidates(itinerary, request, places, want=None, indoor=None):
    """當天有開、還沒排、不在不想去裡面的景點，符合興趣的排前面

    want 是篩選條件，indoor=True 只要室內景點
    """
    planned = set(planned_places(itinerary))
    interests = set(request.get("interests", []))
    pool = [p for p in places.values()
            if p["id"] not in planned and is_open(p, request["date"]) and not is_avoided(p, request)
            and (indoor is None or p["indoor"] == indoor) and (want is None or want(p))]
    return sorted(pool, key=lambda p: (-len(set(p["categories"]) & interests), p["name"]))


def swap_options(itinerary, request, places, transport, olds):
    """olds 裡每個景點可以換成哪些符合興趣的景點，回傳 [(舊 id, 新 id, 需要的預算)]，最多 MAX_SWAP_OPTIONS 個

    不用加預算的排前面，每個舊景點輪流挑一個，避免選項全部都在換同一個
    """
    interests = set(request.get("interests", []))
    base = validate(itinerary, request, places, transport)
    per_old = []
    for old in olds:
        fits = []
        for p in candidates(itinerary, request, places, lambda p: set(p["categories"]) & interests):
            budget = needed_budget(fit_swap(itinerary, old, p["id"], request, places, transport),
                                   request, places, transport, base)
            if budget is not None:
                fits.append((old, p["id"], budget))
        per_old.append(sorted(fits, key=lambda f: f[2]))
    picked = []
    while len(picked) < MAX_SWAP_OPTIONS and any(per_old):
        for fits in per_old:
            if fits and len(picked) < MAX_SWAP_OPTIONS:
                picked.append(fits.pop(0))
    return picked


def rain_plan(itinerary, request, places, transport):
    """下雨的話：把室外景點換成排得下的室內景點

    回傳 {"swaps": [(舊 id, 新 id)], "kept": [(舊 id, 原因)], "itinerary": 換好的行程, "budget": 需要的預算}
    一定要去的室外景點不換；時間排不下的就保留；門票比較貴的照換，budget 寫出預算要加到多少
    """
    must = set(request.get("must_visit", []))
    base = validate(itinerary, request, places, transport)
    current, swaps, kept, budget = itinerary, [], [], request["budget"]
    for pid in planned_places(itinerary):
        place = places.get(pid)
        if place is None or place["indoor"]:
            continue
        if pid in must:
            kept.append((pid, "一定要去"))
            continue
        if pid == start_location(request):
            kept.append((pid, "就是出發地點"))
            continue
        fits = []
        for p in candidates(current, request, places, indoor=True):
            need = needed_budget(fit_swap(current, pid, p["id"], request, places, transport),
                                 request, places, transport, base)
            if need is not None:
                fits.append((need, p["id"]))
        if not fits:
            kept.append((pid, "附近時段排不下室內景點"))
            continue
        budget, new = min(fits, key=lambda f: f[0])  # stable: the best interest match among the cheapest
        current = fit_swap(current, pid, new, request, places, transport)
        swaps.append((pid, new))
    current = drop_stale_highlights(current, [places[old]["name"] for old, _ in swaps])
    return {"swaps": swaps, "kept": kept, "itinerary": current, "budget": budget}
