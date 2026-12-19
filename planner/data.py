"""讀取城市、景點和交通資料，並提供時間換算和金額格式的小工具

每個城市的資料放在 data/<city>/places.json 和 data/<city>/transport.json，
城市清單和幣別在 data/cities.json。需求（request）用 city 欄位指定城市，沒寫就是預設城市
"""

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

# Older records stored amounts in euro-named fields (Munich was the only city)
LEGACY_KEYS = {
    "budget_eur": "budget", "breakfast_budget_eur": "breakfast_budget", "lunch_budget_eur": "lunch_budget",
    "dinner_budget_eur": "dinner_budget", "accommodation_eur": "accommodation",
}


@lru_cache(maxsize=None)
def _city_file():
    with open(DATA_DIR / "cities.json", encoding="utf-8") as f:
        return json.load(f)


def default_city():
    return _city_file()["default"]


def list_cities():
    """[{id, name, name_local, name_en, country, currency, default_start, default_request}]，依 cities.json 的順序"""
    return _city_file()["cities"]


def city_info(city=None):
    """city 可以是城市 id 或一份需求；不認得的城市丟出 KeyError"""
    if isinstance(city, dict):
        city = city.get("city")
    city = city or default_city()
    for c in list_cities():
        if c["id"] == city:
            return c
    raise KeyError(f"沒有這個城市的資料：{city}")


def load_places(city=None, path=None):
    """回傳 {place_id: place} 的字典"""
    path = Path(path) if path else DATA_DIR / city_info(city)["id"] / "places.json"
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return {p["id"]: p for p in data["places"]}


def load_transport(city=None, path=None):
    path = Path(path) if path else DATA_DIR / city_info(city)["id"] / "transport.json"
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=None)
def _city_data(city_id):
    return load_places(city_id), load_transport(city_id)


def city_data(request):
    """一份需求所在城市的 (places, transport)，同一個城市只讀一次檔案，不要修改回傳的內容"""
    return _city_data(city_info(request)["id"])


def date_range():
    """可以排的第一天和最後一天，開放時間只整理了這段期間"""
    dates = _city_file()["dates"]
    return dates["first"], dates["last"]


def unchecked_holidays(city):
    """範圍內還沒整理休館資料的節日：這個城市沒有任何景點把那天寫進 closed_dates"""
    first, last = (date.fromisoformat(d) for d in date_range())
    known = {d for p in city_data({"city": city_info(city)["id"]})[0].values() for d in p.get("closed_dates", [])}
    days = [(first + timedelta(days=n)).isoformat() for n in range((last - first).days + 1)]
    return [d for d in days if d[5:] in _city_file()["dates"]["holidays"] and d not in known]


def date_problem(city, date_str):
    """這一天為什麼不能排，可以排就回傳 None"""
    first, last = date_range()
    if not first <= date_str <= last:
        return f"目前只有冬季的開放時間，日期要在 {first} 到 {last} 之間"
    if date_str in unchecked_holidays(city):
        return f"{city_info(city)['name']}還沒整理 {date_str} 的節日休館資料，請選其他天"
    return None


def checked_counts(city):
    """(對照過官網的景點數, 全部景點數)"""
    places = city_data({"city": city_info(city)["id"]})[0].values()
    return sum(p["verified"] for p in places), len(places)


def data_note(city):
    """行程頁頁尾的一句話：這個城市的資料有沒有人對照過官網"""
    done, total = checked_counts(city)
    if done == total:
        return "景點開放時間和票價整理自官網，可能會變動，出發前請再確認"
    if done:
        return f"{total} 個景點裡有 {done} 個對照過官網，其他由 Claude 整理，還沒人工核對，出發前請再確認"
    return "開放時間和票價由 Claude 整理，還沒人工核對，出發前請再看官網"


def all_cities_note():
    """規劃行程頁的一句話：哪些城市的資料對照過官網"""
    counts = {c["name"]: checked_counts(c["id"]) for c in list_cities()}
    full = [name for name, (done, total) in counts.items() if done == total]
    part = [f"{name}對照了 {done}/{total} 個" for name, (done, total) in counts.items() if 0 < done < total]
    rest = sum(1 for done, _ in counts.values() if not done)
    text = f"{'、'.join(full)}的景點都對照過官網" + "".join(f"，{p}" for p in part)
    return f"{text}；其他 {rest} 個城市的開放時間和票價由 Claude 整理，還沒人工核對，出發前請再看官網" if rest else text


def start_location(request):
    """需求的出發地點，沒寫就用城市的預設出發地點"""
    return request.get("start_location") or city_info(request)["default_start"]


def money(amount, request):
    """依需求所在城市的幣別寫出金額：12 -> '12 €'、'£12'"""
    return city_info(request)["currency"]["format"].format(f"{amount:g}")


def currency_name(request):
    """幣別的中文名稱，例如歐元、英鎊"""
    return city_info(request)["currency"]["name"]


def normalize_request(request):
    """把舊紀錄的歐元欄位（budget_eur 等）換成現在的欄位名稱"""
    return {LEGACY_KEYS.get(k, k): v for k, v in request.items()}


def to_minutes(hhmm):
    """'09:30' -> 570。格式錯誤時丟出 ValueError"""
    hours, minutes = hhmm.split(":")
    h, m = int(hours), int(minutes)
    if not (0 <= h <= 23 and 0 <= m <= 59) or len(minutes) != 2:
        raise ValueError(f"時間格式錯誤：{hhmm}")
    return h * 60 + m


def to_hhmm(total_minutes):
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def weekday_of(date_str):
    """'2027-01-11' -> 'mon'"""
    return WEEKDAYS[date.fromisoformat(date_str).weekday()]


def ticket_price(place, date_str):
    """依照星期幾的特價規則算門票，例如老繪畫陳列館週日 1 歐元"""
    day = weekday_of(date_str)
    for rule in place.get("price_rules", []):
        if rule.get("weekday") == day:
            return rule["price"]
    return place["price"]
