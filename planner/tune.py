"""程式微調：Claude 排完之後，用純程式解決差幾分鐘的時間衝突、太長的空檔和太短的停留

依序試三種做法，前一種解決不了才用下一種：
1. 只改時間：順延幾分鐘、往後挪、多留一點時間，順序不變
2. 把一個景點移到空檔裡
3. 在步調上限內加排一個符合興趣的景點

每一種改法都交給 validator 檢查，比原本好才採用，所以不會越改越糟
室外景點不排在日出前或日落後，原本就排在那個時間的不受影響
"""

import math
from datetime import date, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from planner.data import city_info, start_location, ticket_price, to_hhmm, to_minutes, weekday_of
from planner.prompts import PACE_RANGE
from planner.swaps import candidates
from planner.travel import estimate_leg
from planner.validator import LONG_GAP_MIN, MEAL_RULES, validate

GAP_TARGET = 60      # a gap that gets closed is closed down to this, not just under the limit
MAX_ROUNDS = 3       # one place moved or added per round
MAX_STRETCH = 1.25   # a stay grows to this many times its suggested length at most
MAX_LATE_START = 60  # the day may start this much later, more would only move the gap to the morning
LATEST_LUNCH = 13 * 60
MAX_PACKED = 7       # packed has no upper limit, stop adding here
BIG_SHIFT = 30       # below this the highlights about time of day still hold

# words in a highlight that may stop being true once the times change, and once the order changes
GAP_WORDS = ("空檔", "留白", "空等", "時間剛好", "剛好銜接", "緊接", "收尾", "留到傍晚", "晚餐")
ORDER_WORDS = GAP_WORDS + ("上午", "下午", "午後", "午餐", "早上", "一早", "中午", "最後", "銜接", "接著", "依序", "接在",
                           "順路", "步行", "轉乘", "搭車", "動線", "路線", "折返", "再去", "再上", "再沿")
COMMON_NAMES = ("博物館", "美術館", "圖書館", "大教堂", "主教座", "教座堂")


@lru_cache(maxsize=None)
def daylight(lat, lng, date_str, timezone):
    """(日出, 日落) 的當地分鐘數；永晝或永夜回傳 None。誤差幾分鐘，用來避開天黑很夠了"""
    day = date.fromisoformat(date_str)
    g = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1 + 0.5)
    equation = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                         - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    phi = math.radians(lat)
    cos_h = math.cos(math.radians(90.833)) / (math.cos(phi) * math.cos(decl)) - math.tan(phi) * math.tan(decl)
    if not -1 <= cos_h <= 1:
        return None
    half = 4 * math.degrees(math.acos(cos_h))
    offset = datetime(day.year, day.month, day.day, 12, tzinfo=ZoneInfo(timezone)).utcoffset().total_seconds() / 60
    noon = 720 - 4 * lng - equation + offset
    return math.ceil(noon - half), math.floor(noon + half)


def _ceil5(minutes):
    return -(-minutes // 5) * 5


def _read(itinerary, places):
    """每一站換成分鐘數，依時間排好；格式不對、有清單外的景點或重複就回傳 None，那些要交給 Claude 修"""
    stops, seen = [], set()
    try:
        for s in itinerary["stops"]:
            key = s["place_id"] if s["type"] == "place" else s["meal"]
            start, end = to_minutes(s["start"]), to_minutes(s["end"])
            if key in seen or key not in (places if s["type"] == "place" else MEAL_RULES) or start >= end:
                return None
            seen.add(key)
            stops.append({"key": key, "place": s["type"] == "place", "start": start, "end": end})
    except (KeyError, ValueError, AttributeError, TypeError):
        return None
    return sorted(stops, key=lambda s: (s["start"], s["end"]))


class _Day:
    """一天的限制：每一站最早、最晚可以幾點，以及照某個順序排出時間"""

    def __init__(self, request, places, transport):
        self.request, self.places, self.transport = request, places, transport
        self.first, self.last = to_minutes(request["start_time"]), to_minutes(request["end_time"])
        self.weekday = weekday_of(request["date"])
        self.timezone = city_info(request)["timezone"]
        self.home = places.get(start_location(request))

    def limits(self, stop):
        """(最早開始, 最晚開始, 最晚結束, 最短停留)"""
        if not stop["place"]:
            rule = MEAL_RULES[stop["key"]]
            lo, hi = (to_minutes(t) for t in rule["window"])
            return max(lo, self.first), self.last, min(hi, self.last), rule["min_duration"]
        place = self.places[stop["key"]]
        lo, hi = (to_minutes(t) for t in place["hours"].get(self.weekday) or ("00:00", "23:59"))
        latest = hi - place.get("last_entry_before_close_min", 0)
        sun = None if place["indoor"] else daylight(place["lat"], place["lng"], self.request["date"], self.timezone)
        if sun:  # a stop Claude already put in the dark keeps its own times as the limit
            lo = max(lo, min(sun[0], stop.get("start", sun[0])))
            hi = min(hi, max(sun[1], stop.get("end", sun[1])))
        shortest = math.ceil(place["duration_min"] / 2)
        if "start" in stop:  # fixing a clash must not eat up a visit Claude gave enough time
            shortest = max(shortest, min(stop["end"] - stop["start"], math.ceil(place["duration_min"] * 0.75)))
        return max(lo, self.first), latest, min(hi, self.last), shortest

    def travel(self, stops):
        """到每一站的移動時間，用餐視為在前一個景點附近，和 validator 一樣"""
        here, out = self.home, []
        for s in stops:
            out.append(estimate_leg(here, self.places[s["key"]], self.transport)["minutes"] if s["place"] and here else 0)
            if s["place"]:
                here = self.places[s["key"]]
        return out

    def schedule(self, stops, spread):
        """照這個順序排出每一站的時間，排不下就回傳 None

        有 start 的盡量留在原本的時間，新加或移動過的從最早可以的時間開始。spread 是要不要把太長的空檔攤開
        """
        n, travel, limits = len(stops), self.travel(stops), [self.limits(s) for s in stops]
        latest_end, bound = [0] * n, self.last
        for i in reversed(range(n)):  # the latest each stop can end and still leave room for the rest
            _, latest, hi, shortest = limits[i]
            latest_end[i] = min(hi, bound)
            bound = min(latest, latest_end[i] - shortest) - travel[i]

        out, prev = [], self.first
        for s, (lo, latest, _, shortest), leg, limit in zip(stops, limits, travel, latest_end):
            earliest = max(lo, prev + leg)
            suggested = self.places[s["key"]]["duration_min"] if s["place"] else shortest
            stay = s["end"] - s["start"] if "start" in s else suggested
            if stay < shortest:
                stay = suggested
            start = max(s.get("start", 0), _ceil5(earliest) if earliest > s.get("start", 0) else 0)
            start = min(start, latest, max(earliest, limit - stay))
            if start < earliest or start + shortest > limit:
                return None
            prev = min(start + stay, limit)
            out.append({**s, "start": start, "end": prev})
        return self._spread(out, limits, travel, stops) if spread else out

    def _spread(self, out, limits, travel, before):
        dinner = out[-1]
        if len(out) > 1 and not dinner["place"]:
            extra = dinner["start"] - out[-2]["end"] - LONG_GAP_MIN
            if extra > 0:  # an earlier dinner is the cheapest way to shorten a long afternoon
                move = min(_ceil5(extra + LONG_GAP_MIN - GAP_TARGET), max(0, dinner["start"] - limits[-1][0]))
                dinner["start"], dinner["end"] = dinner["start"] - move, dinner["end"] - move
        for i in reversed(range(len(out) - 1)):
            s, (_, latest, hi, _) = out[i], limits[i]
            gap = out[i + 1]["start"] - travel[i + 1] - s["end"]
            if gap <= LONG_GAP_MIN:
                continue
            need = (gap - GAP_TARGET) // 5 * 5
            if s["place"]:
                longest = int(self.places[s["key"]]["duration_min"] * MAX_STRETCH) // 5 * 5
                grow = max(0, min(need, longest - (s["end"] - s["start"]), hi - s["end"]))
                s["end"] += grow
                need -= grow
            elif s["key"] == "lunch":
                latest = LATEST_LUNCH
            if i == 0:
                latest = min(latest, before[0].get("start", s["start"]) + MAX_LATE_START)
            shift = max(0, min(need, latest - s["start"], hi - s["end"]))
            if shift:  # land on a round time
                shift = max(0, shift - (s["start"] + shift) % 5)
            s["start"], s["end"] = s["start"] + shift, s["end"] + shift
        return out


def _write(stops, itinerary):
    old = {s.get("place_id") if s["type"] == "place" else s["meal"]: s for s in itinerary["stops"]}
    out, here = [], None
    for s in stops:
        times = {"start": to_hhmm(s["start"]), "end": to_hhmm(s["end"])}
        if s["place"]:
            here = s["key"]
            out.append({**old.get(here, {"type": "place", "place_id": here}), **times})
        else:
            meal = {**old[s["key"]], **times}
            if meal.get("place_id") != here:
                meal.pop("place_id", None)
            out.append(meal)
    return {**itinerary, "stops": out}


def _problems(validation):
    """越小越好：硬性錯誤數、停留太短的站數、太長的空檔數、超過上限的分鐘數"""
    warnings = validation["warnings"]
    return (len(validation["errors"]), sum(w["code"] == "short_stay" for w in warnings),
            sum(w["code"] == "long_gap" for w in warnings))


def _long_gap_minutes(stops, day):
    legs = day.travel(stops)
    gaps = [b["start"] - a["end"] - leg for a, b, leg in zip(stops, stops[1:], legs[1:])]
    return sum(g - LONG_GAP_MIN for g in gaps if g > LONG_GAP_MIN)


def _cut_short(stops, places):
    """比建議停留時間少了幾分鐘，各站加總"""
    return sum(max(0, places[s["key"]]["duration_min"] - (s["end"] - s["start"])) for s in stops if s["place"])


def _orders(stops, day, itinerary):
    """要試的順序：[(做法編號, 動到的景點 id, stops)]，做法編號越小改得越少"""
    yield 0, None, stops
    yield 1, None, stops
    for i, s in enumerate(stops):
        if s["place"] and not (day.home and s["key"] == day.home["id"]):
            rest = stops[:i] + stops[i + 1:]
            for j in range(len(rest) + 1):
                if j != i:
                    yield 2, s["key"], rest[:j] + [{"key": s["key"], "place": True}] + rest[j:]
    request = day.request
    upper = PACE_RANGE[request.get("pace", "normal")][1] or MAX_PACKED
    if sum(s["place"] for s in stops) < upper:
        interests = set(request.get("interests", []))
        for p in candidates(itinerary, request, day.places,
                            lambda p: not interests or set(p["categories"]) & interests):
            for j in range(len(stops) + 1):
                yield 3, p["id"], stops[:j] + [{"key": p["id"], "place": True}] + stops[j:]


def _after_meal(stops, pid):
    """這個景點前面最近的一餐，沒有就回傳 None"""
    i = next(k for k, s in enumerate(stops) if s["key"] == pid)
    return next((MEAL_RULES[s["key"]]["name"] for s in reversed(stops[:i]) if not s["place"]), None)


def _mentions(text, name):
    """重點裡常常只寫簡稱，例如「湖畔步道」指蘇黎世湖畔步道，所以有連續三個字一樣就算提到"""
    parts = {name[i:i + 3] for i in range(len(name) - 2)} - set(COMMON_NAMES)
    return name in text or any(part in text for part in parts)


def _highlights(itinerary, moved, added, stops, big_shift, places):
    """動過的地方，原本的理由就不準了：拿掉說錯的，補上程式做了什麼"""
    if not (moved or added or big_shift):
        return itinerary.get("highlights", [])
    touched = [places[p]["name"] for p in moved + added]
    keep = [h for h in itinerary.get("highlights", [])
            if not any(_mentions(h, n) for n in touched)
            and not any(w in h for w in (ORDER_WORDS if touched else GAP_WORDS))]
    new = []
    for pid, verb in [(p, "加排") for p in added] + [(p, "") for p in moved if p not in added]:
        meal, name = _after_meal(stops, pid), places[pid]["name"]
        when = f"{meal}後" if meal else "一早先"
        new.append(f"{when}{verb}{name}" if verb else f"{name}排在{meal}後" if meal else f"一早先去{name}")
    text = [f"{n}，空檔不會太長" for n in new]
    if big_shift:
        text.append("各站時間攤開，慢慢逛不用趕")
    return (keep + text)[:4]


def tune_itinerary(itinerary, request, places, transport):
    """回傳 (微調後的行程, [做了什麼])；沒有需要改或改不了就回傳原本的行程和空清單"""
    original = _read(itinerary, places)
    if not original:
        return itinerary, []
    day = _Day(request, places, transport)
    base = _problems(validate(itinerary, request, places, transport))
    if not any(base):
        return itinerary, []

    best, stops, score = itinerary, original, (*base, _long_gap_minutes(original, day))
    moved, added = [], []
    for _ in range(MAX_ROUNDS):
        if not any(score):
            break
        choice = None
        for tier, pid, order in _orders(stops, day, best):
            timed = day.schedule(order, spread=tier > 0)
            if timed is None:
                continue
            trial = _write(timed, best)
            check = validate(trial, request, places, transport)
            now = (*_problems(check), _long_gap_minutes(timed, day))
            if now >= score:
                continue
            match = len(set(places[pid]["categories"]) & set(request.get("interests", []))) if tier == 3 else 0
            rank = (now, tier, _cut_short(timed, places), -match, sum(day.travel(timed)), check["cost"]["total"])
            if choice is None or rank < choice[0]:
                choice = (rank, tier, pid, timed, trial)
        if choice is None:
            break
        (score, *_), tier, pid, stops, best = choice
        if tier == 2 and pid not in moved + added:
            moved.append(pid)
        elif tier == 3:
            added.append(pid)
    if best is itinerary:
        return itinerary, []

    before = {s["key"]: s["start"] for s in original}
    shifts = {s["key"]: abs(s["start"] - before[s["key"]]) for s in stops if s["key"] in before}
    big_shift = any(m >= BIG_SHIFT for k, m in shifts.items() if k not in moved)
    changes = [f"加排{places[p]['name']}" for p in added] + [f"{places[p]['name']}換到別的時段" for p in moved]
    changes.append("調整各站時間")
    if "highlights" in itinerary:
        best = {**best, "highlights": _highlights(itinerary, moved, added, stops, big_shift, places)}
    return best, changes
