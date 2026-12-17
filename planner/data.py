"""讀取城市、景點和交通資料，並提供時間換算和金額格式的小工具

每個城市的資料放在 data/<city>/places.json 和 data/<city>/transport.json，
城市清單和幣別在 data/cities.json。需求（request）用 city 欄位指定城市，沒寫就是預設城市
"""

import json
from datetime import date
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
