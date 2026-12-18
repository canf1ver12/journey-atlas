"""把一日行程匯出成行事曆檔（.ics），每一站一個行程，時間用城市的時區

格式照 RFC 5545：每行用 CRLF 結尾，超過 75 個位元組要折行，文字裡的逗號、分號、反斜線、換行要跳脫
"""

from planner.data import city_info, money, ticket_price
from planner.validator import MEAL_RULES


def _escape(text):
    return (str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n"))


def _fold(line):
    """超過 75 個位元組的行切開，下一行開頭加一個空白，不切斷 UTF-8 字元"""
    out, chunk = [], ""
    for ch in line:
        limit = 75 if not out else 74
        if len((chunk + ch).encode("utf-8")) > limit:
            out.append(chunk)
            chunk = ""
        chunk += ch
    out.append(chunk)
    return "\r\n ".join(out)


def _stamp(date_str, hhmm):
    return date_str.replace("-", "") + "T" + hhmm.replace(":", "") + "00"


def to_ics(itinerary, request, places, maps_url):
    """maps_url(place) 回傳景點的 Google 地圖連結"""
    city = city_info(request)
    tz = city["timezone"]
    day = request["date"]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//journey-atlas//zh-Hant", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{_escape(city['name'] + '一日行程 ' + day)}", f"X-WR-TIMEZONE:{tz}"]
    stops = sorted(itinerary.get("stops", []), key=lambda s: (s.get("start", ""), s.get("end", "")))
    for n, s in enumerate(stops):
        if s.get("type") == "place":
            p = places.get(s.get("place_id"))
            if p is None:
                continue
            key, summary = p["id"], p["name"]
            location = f"{p['name_local']}, {city['name_local']}"
            price = ticket_price(p, day)
            ticket = "免費" if price == 0 else f"門票 {money(price, request)}"
            description = f"{p['name_en']}\n{ticket}\nGoogle 地圖：{maps_url(p)}"
        else:
            meal = s.get("meal")
            if meal not in MEAL_RULES:
                continue
            key, summary, location, description = meal, MEAL_RULES[meal]["name"], "", ""
        lines += ["BEGIN:VEVENT", f"UID:{day}-{n}-{key}@journey-atlas", f"DTSTAMP:{day.replace('-', '')}T000000Z",
                  f"DTSTART;TZID={tz}:{_stamp(day, s['start'])}", f"DTEND;TZID={tz}:{_stamp(day, s['end'])}",
                  f"SUMMARY:{_escape(summary)}"]
        if location:
            lines.append(f"LOCATION:{_escape(location)}")
        if description:
            lines.append(f"DESCRIPTION:{_escape(description)}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "".join(_fold(line) + "\r\n" for line in lines)
