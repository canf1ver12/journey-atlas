"""把排好的行程輸出成一個 HTML 頁面：左邊地圖、右邊時間軸

地圖用 Leaflet + OpenStreetMap，從 CDN 載入，所以開啟時需要網路
風格參考十六湖拼貼手帳：湖水色、郵票框、牛皮紙膠帶
"""

import html
import json
import re
from urllib.parse import quote

from planner.data import ticket_price, to_minutes, weekday_of
from planner.validator import DEFAULT_START_LOCATION, MEAL_RULES, WEEKDAY_ZH

MODE_ZH = {"walk": "步行", "transit": "搭車", "none": ""}
MEAL_ICON = {"breakfast": "☕", "lunch": "🍽", "dinner": "🍷"}


def _e(text):
    return html.escape(str(text), quote=True)


def google_maps_url(place):
    """用德文名稱加城市搜尋，比座標更容易找到正確的景點頁面"""
    query = f"{place['name_de']}, München"
    return f"https://www.google.com/maps/search/?api=1&query={quote(query)}"


def highlights_of(itinerary):
    """新格式直接用 highlights，舊紀錄只有一段 summary 時切成條列

    舊的 summary 常常重複花費數字，畫面上已經有花費明細，所以把提到花費、預算的句子拿掉
    """
    if itinerary.get("highlights"):
        return [h.strip() for h in itinerary["highlights"] if h.strip()]
    text = itinerary.get("summary", "")
    parts = [p.strip(" ，,") for p in re.split(r"[。；;]", text)]
    return [p for p in parts if p and not re.search(r"花費|預算|歐元", p)]


def _ticket_html(place, date_str):
    price = ticket_price(place, date_str)
    if price == 0:
        return '<span class="ticket free">免費</span>'
    label = f'門票 {price:g} €'
    if place.get("ticket_url"):
        return (f'<span class="ticket">{label}</span>'
                f'<a href="{_e(place["ticket_url"])}" target="_blank" rel="noopener">購票網站</a>')
    return f'<span class="ticket">{label}</span><span class="onsite">{_e(place.get("ticket_note", "現場購票"))}</span>'


def _timeline(result, places, date_str):
    stops = result["itinerary"].get("stops", [])
    legs = {leg["to_stop"]: leg for leg in result["validation"]["legs"]}
    errors_by_stop = {}
    for err in result["validation"]["errors"]:
        if err.get("stop_index") is not None:
            errors_by_stop.setdefault(err["stop_index"], []).append(err["message"])

    def start_key(i):
        try:
            return to_minutes(stops[i]["start"])
        except (KeyError, ValueError):
            return 0

    items, number = [], 0
    for i in sorted(range(len(stops)), key=start_key):
        s = stops[i]
        leg = legs.get(i)
        if leg and leg["minutes"]:
            items.append(f'<li class="leg">{MODE_ZH[leg["mode"]]} {leg["minutes"]} 分鐘</li>')

        problem = "".join(f'<p class="problem">{_e(m)}</p>' for m in errors_by_stop.get(i, []))
        time_text = f'{_e(s.get("start"))} – {_e(s.get("end"))}'
        if s.get("type") == "place":
            number += 1
            p = places.get(s.get("place_id"))
            name = p["name"] if p else s.get("place_id")
            sub = p["name_en"] if p else "不在景點資料裡"
            links = ""
            if p:
                links = (f'<p class="links">{_ticket_html(p, date_str)}'
                         f'<a href="{_e(google_maps_url(p))}" target="_blank" rel="noopener">Google 地圖</a></p>')
            items.append(
                f'<li class="stop place{" has-problem" if problem else ""}">'
                f'<span class="num">{number}</span>'
                f'<div><span class="time">{time_text}</span>'
                f'<h3>{_e(name)}</h3><p class="en">{_e(sub)}</p>{links}{problem}</div></li>'
            )
        else:
            meal = s.get("meal")
            name = MEAL_RULES.get(meal, {}).get("name", meal)
            items.append(
                f'<li class="stop meal{" has-problem" if problem else ""}">'
                f'<span class="num icon">{MEAL_ICON.get(meal, "·")}</span>'
                f'<div><span class="time">{time_text}</span><h3>{_e(name)}</h3>{problem}</div></li>'
            )
    return "\n".join(items)


def _map_points(result, request, places):
    start_id = request.get("start_location") or DEFAULT_START_LOCATION
    start = places[start_id]
    points = [{"lat": start["lat"], "lng": start["lng"], "label": "出發", "name": start["name"], "start": True}]
    stops = sorted(
        (s for s in result["itinerary"].get("stops", []) if s.get("type") == "place" and s.get("place_id") in places),
        key=lambda s: s.get("start", ""),
    )
    for n, s in enumerate(stops, 1):
        p = places[s["place_id"]]
        points.append({"lat": p["lat"], "lng": p["lng"], "label": str(n), "name": p["name"],
                       "time": f'{s["start"]} – {s["end"]}', "start": False, "gmap": google_maps_url(p)})
    return points


def render_html(result, request, places):
    cost = result["validation"]["cost"]
    day_zh = WEEKDAY_ZH[weekday_of(request["date"])]
    status_ok = result["status"] == "ok"

    conflicts = ""
    if result["unresolved"]:
        rows = "".join(f"<li>{_e(m)}</li>" for m in result["unresolved"])
        conflicts = f'<section class="note conflict"><span class="tape">需要你決定</span><ul>{rows}</ul></section>'

    warnings = ""
    if result["validation"]["warnings"]:
        rows = "".join(f"<li>{_e(w['message'])}</li>" for w in result["validation"]["warnings"])
        warnings = f'<section class="note warn"><span class="tape">小提醒</span><ul>{rows}</ul></section>'

    over = cost["total"] > cost["budget"]
    highlight_items = "".join(f"<li>{_e(h)}</li>" for h in highlights_of(result["itinerary"]))
    highlights = (f'<section class="note highlights"><span class="tape">行程重點</span><ul>{highlight_items}</ul></section>'
                  if highlight_items else "")
    points_json = json.dumps(_map_points(result, request, places), ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>journey-atlas｜{_e(request['date'])} 慕尼黑一日行程</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
  :root {{
    --lake: #2f8f9d; --deep: #1d5c63; --mist: #e6f2f1; --paper: #fbf8f1;
    --kraft: #c9a877; --ink: #24313a; --muted: #6b7b83; --alert: #b5523b;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; color: var(--ink);
    font-family: -apple-system, "PingFang TC", "Noto Sans TC", "Microsoft JhengHei", sans-serif;
    background: radial-gradient(circle at 20% 10%, #d8efec 0, transparent 40%),
                radial-gradient(circle at 80% 90%, #cfe6ea 0, transparent 45%),
                linear-gradient(160deg, #e9f5f3, #dcecef);
    min-height: 100vh;
  }}
  header {{ padding: 28px 32px 8px; }}
  header .brand {{ letter-spacing: .25em; font-size: 12px; color: var(--deep); text-transform: uppercase; }}
  header h1 {{ margin: 6px 0 4px; font-size: 28px; color: var(--deep); }}
  header .meta {{ color: var(--muted); font-size: 14px; }}
  .badge {{ display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 13px; margin-left: 8px;
           background: {'#d6efe4' if status_ok else '#f6dcd3'}; color: {'#2b6e52' if status_ok else 'var(--alert)'}; }}
  main {{ display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(320px, 1fr); gap: 24px; padding: 16px 32px 40px; }}
  #map {{ height: 640px; border-radius: 6px; border: 10px solid #fff; box-shadow: 0 6px 22px rgba(29,92,99,.18); }}
  .paper {{ background: var(--paper); border-radius: 6px; padding: 22px 22px 18px; box-shadow: 0 6px 22px rgba(29,92,99,.14); }}
  ol.timeline {{ list-style: none; margin: 0; padding: 0; }}
  .stop {{ display: flex; gap: 14px; align-items: flex-start; padding: 12px 14px; margin: 0 0 4px; background: #fff;
          /* 郵票齒孔邊框 */
          border: 2px dotted #cfd8d6; border-radius: 4px; }}
  .stop.meal {{ background: #fffdf7; border-color: #e5d6bb; }}
  .stop.has-problem {{ border-color: var(--alert); }}
  .num {{ flex: 0 0 30px; height: 30px; border-radius: 50%; background: var(--lake); color: #fff;
         display: grid; place-items: center; font-weight: 700; font-size: 14px; }}
  .num.icon {{ background: var(--kraft); }}
  .stop h3 {{ margin: 2px 0 0; font-size: 16px; }}
  .stop .time {{ font-size: 12px; color: var(--deep); font-variant-numeric: tabular-nums; letter-spacing: .03em; }}
  .stop .en {{ margin: 2px 0 0; color: var(--muted); font-size: 12px; }}
  .problem {{ margin: 6px 0 0; color: var(--alert); font-size: 13px; }}
  .leg {{ margin: 0 0 4px 28px; padding: 4px 0 4px 18px; border-left: 2px dashed var(--lake); color: var(--muted); font-size: 12px; }}
  .stub {{ margin-top: 18px; padding: 14px 16px; background: #fff; border-left: 6px solid var(--kraft);
          font-size: 14px; display: grid; grid-template-columns: 1fr auto; row-gap: 4px; }}
  .stub .total {{ font-weight: 700; font-size: 16px; color: {'var(--alert)' if over else 'var(--deep)'}; }}
  .links {{ margin: 8px 0 0; display: flex; flex-wrap: wrap; gap: 6px 12px; align-items: center; font-size: 12px; }}
  .links a {{ color: var(--deep); text-decoration: none; border-bottom: 1px solid var(--lake); }}
  .links a:hover {{ color: var(--lake); }}
  .ticket {{ padding: 1px 8px; border-radius: 3px; background: #f3ead9; color: #7a5a2b; font-weight: 600; }}
  .ticket.free {{ background: #e3f1ee; color: var(--deep); }}
  .onsite {{ color: var(--muted); }}
  .highlights ul {{ padding-left: 20px; }}
  .highlights li {{ margin: 2px 0; }}
  .highlights li::marker {{ color: var(--lake); }}
  .note {{ position: relative; margin-top: 18px; padding: 18px 16px 10px; background: #fff; border-radius: 4px; font-size: 14px; }}
  .note ul {{ margin: 4px 0 0; padding-left: 18px; line-height: 1.6; }}
  .tape {{ position: absolute; top: -10px; left: 14px; padding: 2px 12px; background: var(--kraft); color: #fff;
          font-size: 12px; transform: rotate(-2deg); box-shadow: 0 1px 3px rgba(0,0,0,.15); }}
  .conflict {{ border: 1px solid #ecc5b8; }}
  .warn .tape {{ background: var(--lake); }}
  footer {{ padding: 0 32px 28px; color: var(--muted); font-size: 12px; }}
  .pin {{ width: 28px; height: 28px; border-radius: 50%; background: var(--lake); color: #fff; border: 3px solid #fff;
         display: grid; place-items: center; font: 700 13px sans-serif; box-shadow: 0 2px 6px rgba(0,0,0,.3); }}
  .pin.start {{ background: var(--kraft); width: 44px; border-radius: 14px; white-space: nowrap; font-size: 12px; }}
  @media (max-width: 900px) {{ main {{ grid-template-columns: 1fr; }} #map {{ height: 420px; }} }}
</style>
</head>
<body>
<header>
  <div class="brand">journey-atlas</div>
  <h1>慕尼黑一日行程<span class="badge">{'全部檢查通過' if status_ok else '有需要你決定的地方'}</span></h1>
  <div class="meta">{_e(request['date'])}（{day_zh}）｜{_e(request['start_time'])} 到 {_e(request['end_time'])}｜修正 {result['revisions']} 次｜呼叫 Claude {result['llm_calls']} 次</div>
</header>
<main>
  <div id="map"></div>
  <div class="paper">
    <ol class="timeline">
{_timeline(result, places, request['date'])}
    </ol>
    <div class="stub">
      <span>門票</span><span>{cost['tickets']:g} €</span>
      <span>交通</span><span>{cost['transport']:g} €</span>
      <span>餐費</span><span>{cost['meals']:g} €</span>
      <span>住宿</span><span>{cost['accommodation']:g} €</span>
      <span class="total">總計（預算 {cost['budget']:g} €）</span><span class="total">{cost['total']:g} €</span>
    </div>
    {highlights}
    {conflicts}
    {warnings}
  </div>
</main>
<footer>地圖資料 © OpenStreetMap contributors｜移動時間為直線距離估算</footer>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
  const points = {points_json};
  const map = L.map('map', {{ scrollWheelZoom: false }});
  L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
    maxZoom: 18, attribution: '&copy; OpenStreetMap contributors'
  }}).addTo(map);
  const latlngs = points.map(p => [p.lat, p.lng]);
  L.polyline(latlngs, {{ color: '#2f8f9d', weight: 4, dashArray: '8 8', opacity: .85 }}).addTo(map);
  points.forEach(p => {{
    const w = p.start ? 44 : 28;
    const icon = L.divIcon({{ className: '', html: `<div class="pin${{p.start ? ' start' : ''}}">${{p.label}}</div>`,
                             iconSize: [w, 28], iconAnchor: [w / 2, 14] }});
    let text = p.time ? `<b>${{p.name}}</b><br>${{p.time}}` : `<b>${{p.name}}</b>`;
    if (p.gmap) text += `<br><a href="${{p.gmap}}" target="_blank" rel="noopener">Google 地圖</a>`;
    L.marker([p.lat, p.lng], {{ icon }}).addTo(map).bindPopup(text);
  }});
  map.fitBounds(L.latLngBounds(latlngs).pad(0.25));
</script>
</body>
</html>
"""
