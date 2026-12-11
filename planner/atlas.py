"""旅行地圖首頁：把 journals/ 裡所有手帳的足跡畫在同一張地圖上

- 拉遠時以城市為單位，圓點上寫去過幾趟
- 拉近後看到每個景點和每趟的路線，路線顏色是那本手帳的主題色
- 點城市或景點，右邊滑出卡片：上面是主題色色帶，下面是手帳的縮圖預覽
- 地圖下方是橫向時間軸，拉動可以看到足跡隨時間增加
"""

import html
import json
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent / "templates" / "atlas.html"
CRAYON_JS = Path(__file__).resolve().parent / "templates" / "crayon-stickers.js"


def collect(journals):
    """回傳 (trips, cities, places)，trips 依日期排序"""
    trips, cities, places = [], {}, {}
    for j in sorted(journals, key=lambda x: (x["date"], x["id"])):
        stops = [it for it in j["items"] if it["kind"] == "place"]
        title = (j.get("diary") or {}).get("title") or j["title"]
        trip = {
            "id": j["id"],
            "date": j["date"],
            "weekday": j["weekday"],
            "title": title,
            "city": j["city"],
            "color": j.get("theme_color", "#2c4a6e"),
            "href": j["html"],
            "route": [[j["start"]["lat"], j["start"]["lng"]]] + [[s["lat"], s["lng"]] for s in stops],
            "count": len(stops),
        }
        trips.append(trip)

        city = cities.setdefault(j["city"], {"name": j["city"], "points": [], "trips": []})
        city["trips"].append(trip["id"])
        city["points"] += [[s["lat"], s["lng"]] for s in stops] or [[j["start"]["lat"], j["start"]["lng"]]]

        for s in stops:
            p = places.setdefault(s["id"], {"id": s["id"], "name": s["name"], "name_en": s["name_en"], "city": j["city"],
                                             "lat": s["lat"], "lng": s["lng"], "gmap": s["gmap"], "trips": []})
            if trip["id"] not in p["trips"]:
                p["trips"].append(trip["id"])

    city_list = []
    for c in cities.values():
        lat = sum(p[0] for p in c["points"]) / len(c["points"])
        lng = sum(p[1] for p in c["points"]) / len(c["points"])
        city_list.append({"name": c["name"], "lat": lat, "lng": lng, "trips": c["trips"]})
    return trips, city_list, list(places.values())


def render_atlas_html(journals):
    trips, cities, places = collect(journals)
    data = json.dumps({"trips": trips, "cities": cities, "places": places}, ensure_ascii=False).replace("</", "<\\/")
    page = TEMPLATE.read_text(encoding="utf-8")
    crayon = CRAYON_JS.read_text(encoding="utf-8").replace("</", "<\\/")
    return (page.replace("__CRAYON__", crayon)
                .replace("__COUNT__", html.escape(str(len(trips))))
                .replace("__CITIES__", html.escape(str(len(cities))))
                .replace("__DATA__", data))
