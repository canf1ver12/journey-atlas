"""讀取景點和交通資料，並提供時間換算的小工具"""

import json
from datetime import date
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def load_places(path=None):
    """回傳 {place_id: place} 的字典"""
    path = Path(path) if path else DATA_DIR / "places.json"
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return {p["id"]: p for p in data["places"]}


def load_transport(path=None):
    path = Path(path) if path else DATA_DIR / "transport.json"
    with open(path, encoding="utf-8") as f:
        return json.load(f)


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
            return rule["price_eur"]
    return place["price_eur"]
