"""旅行地圖首頁：把 journals/ 裡所有手帳的足跡畫在同一張地圖上

- 拉遠時以城市為單位，蠟筆旗越大代表去過越多次
- 拉近後看到每個景點和每趟的路線，路線顏色是那本手帳的主題色
- 點城市或景點，右邊滑出卡片：上面是主題色色帶，下面是手帳的縮圖預覽
- 整頁就是地球，下方有「進入手帳」「規劃行程」按鈕和橫向時間軸
- 點時間軸上的某一趟，只顯示到那一天為止的足跡，地球飛到那趟旅行
- 從首頁打開手帳時有翻開書本的轉場動畫
- 「搜尋手帳」用關鍵字找手帳，選了會飛過去，側邊欄捲到那一本
"""

import json
from pathlib import Path

from planner.data import list_cities
from planner.style import PAPER_BG

TEMPLATE = Path(__file__).resolve().parent / "templates" / "atlas.html"
CRAYON_JS = Path(__file__).resolve().parent / "templates" / "crayon-stickers.js"


def collect(journals):
    """回傳 (trips, cities, places)，trips 依日期排序"""
    trips, cities, places = [], {}, {}
    known = {c["name_local"]: c for c in list_cities()}
    for j in sorted(journals, key=lambda x: (x["date"], x["id"])):
        stops = [it for it in j["items"] if it["kind"] == "place"]
        diary = j.get("diary") or {}
        title = diary.get("title") or j["title"]
        info = known.get(j["city"], {})
        trip = {
            "id": j["id"],
            "date": j["date"],
            "weekday": j["weekday"],
            "title": title,
            "city": j["city"],
            "city_zh": info.get("name", j["city"]),
            "city_en": info.get("name_en", ""),
            "country": info.get("country", ""),
            "notes": " ".join(filter(None, [diary.get("intro"), *diary.get("entries", {}).values(), diary.get("outro")])),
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


def render_shelf_js(journals):
    """所有手帳的清單（shelf.js），手帳頁的「其他手帳」用

    獨立成一個檔案，多一本手帳時不用重畫每一本。用 script 載入，直接開檔案也能用
    """
    keys = ("id", "title", "city", "date", "weekday", "color", "href")
    shelf = [{k: t[k] for k in keys} for t in reversed(collect(journals)[0])]
    return f"window.SHELF = {json.dumps(shelf, ensure_ascii=False)};\n"


def render_atlas_html(journals):
    trips, cities, places = collect(journals)
    data = json.dumps({"trips": trips, "cities": cities, "places": places}, ensure_ascii=False).replace("</", "<\\/")
    page = TEMPLATE.read_text(encoding="utf-8")
    crayon = CRAYON_JS.read_text(encoding="utf-8").replace("</", "<\\/")
    return (page.replace("__CRAYON__", crayon)
                .replace("__PAPER__", PAPER_BG)
                .replace("__DATA__", data))
