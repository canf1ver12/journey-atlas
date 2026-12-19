"""把排好的行程輸出成一個 HTML 頁面：左邊地圖、右邊時間軸

地圖用 Leaflet + OpenStreetMap，從 CDN 載入，所以開啟時需要網路
風格和整個網站一致，用 crayon-pantry 的蠟筆濾鏡、色盤和字型（crayon-stickers.js）
"""

import html
import json
import re
from pathlib import Path
from urllib.parse import quote

from planner.data import city_data, city_info, data_note, money, start_location, ticket_price, to_minutes, weekday_of
from planner.decisions import CATEGORY_ZH
from planner.ics import to_ics
from planner.style import API_JS, PAPER_BG, PICK_CSS, TAPE_CSS
from planner.swaps import planned_places, rain_plan
from planner.travel import transit_label
from planner.validator import MEAL_RULES, WEEKDAY_ZH


def readable(text, places):
    """Claude 的說明常常直接寫景點 id 和類別 id（parc_ciutadella、architecture），顯示前換成中文名稱"""
    names = {**CATEGORY_ZH, **{pid: p["name"] for pid, p in places.items()}}
    pattern = re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(map(re.escape, sorted(names, key=len, reverse=True))) + r")(?![A-Za-z0-9_])")
    return pattern.sub(lambda m: names[m.group(1)], text)


CRAYON_JS = Path(__file__).resolve().parent / "templates" / "crayon-stickers.js"

MODE_ZH = {"walk": "步行", "transit": "搭車", "none": ""}
MEAL_MARK = {"breakfast": "早", "lunch": "午", "dinner": "晚"}


def _e(text):
    return html.escape(str(text), quote=True)


def google_maps_url(place, city):
    """用當地語言的名稱加城市搜尋，比座標更容易找到正確的景點頁面，city 是 city_info() 的結果"""
    query = f"{place['name_local']}, {city['name_local']}"
    return f"https://www.google.com/maps/search/?api=1&query={quote(query)}"


def highlights_of(itinerary):
    """新格式直接用 highlights，舊紀錄只有一段 summary 時切成條列

    舊的 summary 常常重複花費數字，畫面上已經有花費明細，所以把提到花費、預算的句子拿掉
    """
    if itinerary.get("highlights"):
        return [h.strip() for h in itinerary["highlights"] if h.strip()]
    text = itinerary.get("summary", "")
    parts = [p.strip(" ，,") for p in re.split(r"[。；;]", text)]
    return [p for p in parts if p and not re.search(r"花費|預算|歐元|英鎊|克朗|法郎|福林|茲羅提|€|£|\bkr\b|Kč|CZK|CHF|\bFt\b|HUF|zł|PLN", p)]


def _ticket_html(place, request):
    price = ticket_price(place, request["date"])
    if price == 0:
        return '<span class="ticket free">免費</span>'
    label = f'門票 {money(price, request)}'
    if place.get("ticket_url"):
        return (f'<span class="ticket">{label}</span>'
                f'<a href="{_e(place["ticket_url"])}" target="_blank" rel="noopener">購票網站</a>')
    return f'<span class="ticket">{label}</span><span class="onsite">{_e(place.get("ticket_note", "現場購票"))}</span>'


def _calendar_link(result, request, places):
    city = city_info(request)
    ics = to_ics(result["itinerary"], request, places, lambda p: google_maps_url(p, city))
    name = f"journey-atlas-{request['date']}-{city['id']}.ics"
    return (f'<a class="chip pink" download="{_e(name)}" '
            f'href="data:text/calendar;charset=utf-8,{quote(ics)}">加到行事曆</a>')


def _rain_section(result, request, places, transport, plan_id):
    """下雨的話：室外景點換成哪個室內景點，純程式算，行程裡沒有室外景點就不顯示

    已經改用雨天行程的話，列出改回去會恢復的景點和按鈕
    """
    before = result.get("before_rain")
    if plan_id and before:
        now = planned_places(result["itinerary"])
        back = [places[p]["name"] for p in planned_places(before["itinerary"]) if p not in now and p in places]
        return ('<section class="note rain"><span class="tape">下雨的話</span><ul><li>現在是雨天行程</li>'
                f'<li>改回去會恢復：{_e("、".join(back))}</li></ul>'
                '<div class="go"><button class="chip cobalt" type="button" id="sunBtn">改回沒下雨的行程</button>'
                '<span role="status" aria-live="polite"></span></div></section>')
    rain = rain_plan(result["itinerary"], request, places, transport)
    if not rain["swaps"] and all(reason == "就是出發地點" for _, reason in rain["kept"]):
        return ""
    slots = {s.get("place_id"): f'{s.get("start")} 到 {s.get("end")}'
             for s in rain["itinerary"].get("stops", []) if s.get("type") == "place"}
    rows = [f"<li>{_e(places[old]['name'])} 換成 {_e(places[new]['name'])}（{_e(slots.get(new, ''))}）</li>"
            for old, new in rain["swaps"]]
    rows += [f"<li>{_e(places[pid]['name'])}：{_e(reason)}，保留</li>" for pid, reason in rain["kept"]]
    if rain["budget"] > request["budget"]:
        rows.append(f"<li>室內門票比較貴，預算要加到 {_e(money(rain['budget'], request))}</li>")
    button = ""
    if plan_id and rain["swaps"]:
        button = ('<div class="go"><button class="chip cobalt" type="button" id="rainBtn">改用雨天行程</button>'
                  '<span role="status" aria-live="polite"></span></div>')
    return f'<section class="note rain"><span class="tape">下雨的話</span><ul>{"".join(rows)}</ul>{button}</section>'


def _timeline(result, places, request, transport):
    city = city_info(request)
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
            mode = transit_label(transport, MODE_ZH["transit"]) if leg["mode"] == "transit" else MODE_ZH[leg["mode"]]
            items.append(f'<li class="leg">{mode} {leg["minutes"]} 分鐘</li>')

        problem = "".join(f'<p class="problem">{_e(m)}</p>' for m in errors_by_stop.get(i, []))
        time_text = f'{_e(s.get("start"))} – {_e(s.get("end"))}'
        if s.get("type") == "place":
            number += 1
            p = places.get(s.get("place_id"))
            name = p["name"] if p else s.get("place_id")
            sub = p["name_en"] if p else "不在景點資料裡"
            links = ""
            if p:
                links = (f'<p class="links">{_ticket_html(p, request)}'
                         f'<a href="{_e(google_maps_url(p, city))}" target="_blank" rel="noopener">Google 地圖</a></p>')
            items.append(
                f'<li id="stop-{_e(s.get("place_id"))}" class="stop place{" has-problem" if problem else ""}">'
                f'<span class="num">{number}</span>'
                f'<div><span class="time">{time_text}</span>'
                f'<h3>{_e(name)}</h3><p class="en">{_e(sub)}</p>{links}{problem}</div></li>'
            )
        else:
            meal = s.get("meal")
            name = MEAL_RULES.get(meal, {}).get("name", meal)
            items.append(
                f'<li id="stop-{_e(meal)}" class="stop meal{" has-problem" if problem else ""}">'
                f'<span class="num meal-mark">{MEAL_MARK.get(meal, "餐")}</span>'
                f'<div><span class="time">{time_text}</span><h3>{_e(name)}</h3>{problem}</div></li>'
            )
    return "\n".join(items)


def _map_points(result, request, places):
    start = places[start_location(request)]
    city = city_info(request)
    points = [{"lat": start["lat"], "lng": start["lng"], "label": "出發", "name": start["name"], "start": True}]
    stops = sorted(
        (s for s in result["itinerary"].get("stops", []) if s.get("type") == "place" and s.get("place_id") in places),
        key=lambda s: s.get("start", ""),
    )
    for n, s in enumerate(stops, 1):
        p = places[s["place_id"]]
        points.append({"lat": p["lat"], "lng": p["lng"], "label": str(n), "name": p["name"],
                       "time": f'{s["start"]} – {s["end"]}', "start": False, "gmap": google_maps_url(p, city)})
    return points


DECIDE_CSS = """  .decide fieldset { border: 0; margin: 0; padding: 4px 0 14px; min-width: 0; }
  .decide fieldset + fieldset { position: relative; padding-top: 14px; }
  .decide fieldset + fieldset::before, .erow + .erow::before { content: ""; position: absolute; left: 0; right: 0; top: -1px; height: 2.5px;
          border-radius: 2px; background: #c9bb9f; filter: url(#cp-grainText); }
  .decide p { margin: 0 0 10px; line-height: 1.6; }
  .decide .pick { --c: var(--orange); }
  .decide .sub { display: none; flex-basis: 100%; margin: 2px 0 4px; padding: 8px 10px; --box: #fff; }
  .decide .sub.on { display: flex; }
  .decide .sub .pick { --c: var(--olive); }
  .decide .go { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; padding: 2px 0 8px; }
  .decide .go .chip { border: 0; background: none; cursor: pointer; font-size: 19px; padding: 4px 18px 6px; }
  .decide .go .chip:disabled { opacity: .6; cursor: progress; }
  .decide [role=status] { font: 14px "Special Elite", monospace; color: var(--muted); }
  .decide [role=status].error { color: var(--tomato); }
"""

DECIDE_JS = """<script>
  const decide = document.getElementById("decideForm"), decideBtn = decide.querySelector("button"), decideMsg = decide.querySelector("[role=status]");
  const picked = () => [...decide.querySelectorAll("input[type=radio]:checked")];
  const refresh = () => {
    decide.querySelectorAll(".sub").forEach(s => s.classList.toggle("on", document.getElementById(s.dataset.for).checked));
    decideBtn.textContent = picked().some(r => r.dataset.replan) ? "重新排行程" : "就這樣決定";
  };
  decide.addEventListener("change", refresh);
  refresh();
  decide.addEventListener("submit", async ev => {
    ev.preventDefault();
    const choices = {};
    for (const r of picked()) {
      const sub = decide.querySelector(`.sub[data-for="${r.id}"]`);
      choices[r.name] = { option: r.value, picks: sub ? [...sub.querySelectorAll("input:checked")].map(i => i.value) : [] };
    }
    decideBtn.disabled = true;
    decideMsg.className = "";
    decideMsg.textContent = picked().some(r => r.dataset.replan) ? "Claude 重新排程中……" : "";
    try {
      await apiPostWatched("../api/decide", { plan_id: decide.dataset.plan, choices }, decideMsg);
      location.reload();
    } catch (err) {
      decideMsg.className = "error";
      decideMsg.textContent = err.message;
      decideBtn.disabled = false;
    }
  });
</script>"""


EDIT_CSS = """  button.chip { border: 0; background: none; cursor: pointer; }
  button.chip:hover { transform: translateY(-1px) rotate(-1.5deg); }
  button.chip:disabled { opacity: .6; cursor: progress; transform: none; }
  .tools { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; margin: 0 0 14px; }
  .tools [role=status], .editor [role=status] { font: 14px "Special Elite", monospace; color: var(--muted); }
  .tools [role=status].error, .editor [role=status].error { color: var(--tomato); }
  .editor { margin: 0 0 6px; padding-top: 24px; --edge: #a9b1d8; }
  .editor .tape { --tc: var(--cobalt); }
  .editor[hidden], .timeline[hidden] { display: none; }
  .erow { position: relative; display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; padding: 8px 0; }
  .erow select, .erow input { font: 14px "Special Elite", monospace; color: var(--ink); padding: 5px 6px;
          background: #fff; border: 2px dashed var(--line); border-radius: 8px 5px 9px 6px; }
  .erow select { flex: 1 1 120px; min-width: 0; font-family: -apple-system, "PingFang TC", sans-serif; }
  .erow input { width: 118px; }
  .erow select:focus, .erow input:focus { outline: none; border-color: var(--cobalt); }
  .erow .del { border: 0; background: none; cursor: pointer; color: var(--tomato); font: 16px "Gochi Hand", cursive; padding: 2px 6px; }
  .editor .go { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; padding: 12px 0 6px; }
"""

EDIT_JS = """<script>
  const editData = JSON.parse(document.getElementById("editData").textContent);
  const editForm = document.getElementById("editForm"), rows = document.getElementById("editRows");
  const timeline = document.querySelector("ol.timeline"), toolMsg = document.getElementById("toolMsg");
  const editMsg = editForm.querySelector("[role=status]");
  const toMin = t => +t.slice(0, 2) * 60 + +t.slice(3, 5);
  const toHHMM = m => String(Math.floor(m / 60) % 24).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0");

  function addRow(stop) {
    const row = document.createElement("div");
    row.className = "erow";
    const what = document.createElement("select");
    what.setAttribute("aria-label", "去哪裡");
    for (const [label, opts] of [["三餐", editData.meals], ["景點", editData.places]]) {
      const g = document.createElement("optgroup");
      g.label = label;
      opts.forEach(([value, name]) => g.append(new Option(name, value)));
      what.append(g);
    }
    what.value = stop.type === "meal" ? "meal:" + stop.meal : "place:" + stop.place_id;
    const time = (value, label) => Object.assign(document.createElement("input"), { type: "time", value, required: true, ariaLabel: label });
    const del = Object.assign(document.createElement("button"), { type: "button", className: "del", textContent: "拿掉" });
    del.addEventListener("click", () => row.remove());
    row.append(what, time(stop.start, "開始"), document.createTextNode("–"), time(stop.end, "結束"), del);
    rows.append(row);
  }

  function collect() {
    return [...rows.children].map(row => {
      const [kind, id] = row.querySelector("select").value.split(":");
      const [start, end] = [...row.querySelectorAll("input")].map(i => i.value);
      return kind === "meal" ? { type: "meal", meal: id, start, end } : { type: "place", place_id: id, start, end };
    });
  }

  function openEditor(on) {
    rows.replaceChildren();
    if (on) editData.stops.forEach(addRow);
    editForm.hidden = !on;
    timeline.hidden = on;
    editMsg.textContent = "";
  }

  async function send(path, body, msg, busy, buttons) {
    buttons.forEach(b => b.disabled = true);
    msg.className = "";
    msg.textContent = busy;
    try {
      await apiPostWatched("../api/" + path, body, msg);
      location.reload();
    } catch (err) {
      msg.className = "error";
      msg.textContent = err.message;
      buttons.forEach(b => b.disabled = false);
    }
  }

  const editBtn = document.getElementById("editBtn"), replanBtn = document.getElementById("replanBtn");
  editBtn.addEventListener("click", () => openEditor(editForm.hidden));
  document.getElementById("cancelEdit").addEventListener("click", () => openEditor(false));
  document.getElementById("addStop").addEventListener("click", () => {
    const last = [...rows.children].pop();
    const start = last ? last.querySelectorAll("input")[1].value || editData.start : editData.start;
    const end = toHHMM(Math.min(toMin(start) + 60, 23 * 60 + 59));
    addRow({ type: "place", place_id: editData.places[0][0].split(":")[1], start, end });
  });
  editForm.addEventListener("submit", ev => {
    ev.preventDefault();
    send("edit", { plan_id: editData.plan, stops: collect() }, editMsg, "檢查中……", [...editForm.querySelectorAll("button"), editBtn, replanBtn]);
  });
  replanBtn.addEventListener("click", () => {
    if (!confirm("請 Claude 用同樣的需求重新排？現在的行程會被換掉，手帳的標題和日記會保留")) return;
    openEditor(false);
    send("replan", { plan_id: editData.plan }, toolMsg, "Claude 重新排程中……", [editBtn, replanBtn]);
  });
  const rainBtn = document.getElementById("rainBtn");
  if (rainBtn) rainBtn.addEventListener("click", () => {
    if (!confirm("把室外景點換成上面列的室內景點？手帳會一起更新")) return;
    openEditor(false);
    send("rain", { plan_id: editData.plan }, rainBtn.nextElementSibling, "換成室內景點中……", [rainBtn, editBtn, replanBtn]);
  });
  const sunBtn = document.getElementById("sunBtn");
  if (sunBtn) sunBtn.addEventListener("click", () => {
    openEditor(false);
    send("rain-undo", { plan_id: editData.plan }, sunBtn.nextElementSibling, "改回原本的行程中……", [sunBtn, editBtn, replanBtn]);
  });
</script>"""


def _edit_tools(result, request, places, plan_id, calendar=""):
    """行程頁上的「修改行程」和「重新排」，只在本機 scripts/serve.py 能用"""
    data = {
        "plan": plan_id,
        "start": request["start_time"],
        "stops": result["itinerary"].get("stops", []),
        "meals": [[f"meal:{k}", v["name"]] for k, v in MEAL_RULES.items()],
        "places": [[f"place:{p['id']}", p["name"]] for p in sorted(places.values(), key=lambda p: p["name"])],
    }
    data_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    tools = ('<div class="tools"><button class="chip cobalt" type="button" id="editBtn">修改行程</button>'
             '<button class="chip orange" type="button" id="replanBtn">重新排</button>'
             f'{calendar}<span id="toolMsg" role="status" aria-live="polite"></span></div>')
    editor = ('<form class="note editor" id="editForm" hidden><span class="tape">修改行程</span>'
              '<div id="editRows"></div><div class="go">'
              '<button class="chip pink" type="button" id="addStop">加一站</button>'
              '<button class="chip orange" type="submit">儲存修改</button>'
              '<button class="chip cobalt" type="button" id="cancelEdit">取消</button>'
              '<span role="status" aria-live="polite"></span></div></form>')
    return tools + editor + f'<script type="application/json" id="editData">{data_json}</script>'


def _decision_form(decisions, plan_id, places):
    """每個問題一組單選，有些選項底下還有可以勾選的項目"""
    groups = []
    for n, d in enumerate(decisions):
        options, subs = "", ""
        for m, o in enumerate(d["options"]):
            oid = f"opt-{n}-{m}"
            options += (f'<label class="pick"><input type="radio" id="{oid}" name="{_e(d["id"])}" value="{_e(o["id"])}"'
                        f'{" data-replan=1" if o["replan"] else ""} required><span>{_e(o["label"])}</span></label>')
            if o.get("picks"):
                items = "".join(f'<label class="pick"><input type="checkbox" value="{_e(i)}"><span>{_e(name)}</span></label>'
                                for i, name in o["picks"]["items"])
                subs += f'<div class="sub picks" data-for="{oid}">{items}</div>'
        text = "".join(f"<p>{_e(readable(m, places))}</p>" for m in d["messages"])
        groups.append(f'<fieldset>{text}<div class="picks">{options}{subs}</div></fieldset>')
    return (f'<form class="note conflict decide" id="decideForm" data-plan="{_e(plan_id)}"><span class="tape">需要你決定</span>'
            f'{"".join(groups)}<div class="go"><button class="chip orange" type="submit">就這樣決定</button>'
            f'<span role="status" aria-live="polite"></span></div></form>')


def render_html(result, request, places, home=None, journal_href=None, plan_id=None, transport=None):
    """home 是首頁所在資料夾的相對路徑（例如 "../"），有給才顯示回到地球、規劃行程的連結

    journal_href 是對應的手帳（相對於首頁），有給才顯示回到手帳
    plan_id 是存檔的行程，有給的話「需要你決定」會變成可以選的表單
    transport 用來檢查雨天備案排不排得下，沒給就讀行程所在城市的資料
    """
    if transport is None:
        transport = city_data(request)[1]
    calendar = _calendar_link(result, request, places)
    tools = _edit_tools(result, request, places, plan_id, calendar) if plan_id else f'<div class="tools">{calendar}</div>'
    rain = _rain_section(result, request, places, transport, plan_id)
    cost = {k: money(v, request) for k, v in result["validation"]["cost"].items()}
    city_name = city_info(request)["name"]
    day_zh = WEEKDAY_ZH[weekday_of(request["date"])]
    status_ok = result["status"] == "ok"

    conflicts = ""
    if plan_id and result.get("decisions"):
        conflicts = _decision_form(result["decisions"], plan_id, places)
    elif result["unresolved"]:
        rows = "".join(f"<li>{_e(readable(m, places))}</li>" for m in result["unresolved"])
        conflicts = f'<section class="note conflict"><span class="tape">需要你決定</span><ul>{rows}</ul></section>'

    if result.get("decided"):
        rows = "".join(f"<li>{_e(m)}</li>" for m in result["decided"])
        conflicts = f'<section class="note decided"><span class="tape">你的決定</span><ul>{rows}</ul></section>' + conflicts

    warnings = ""
    if result["validation"]["warnings"]:
        rows = "".join(f"<li>{_e(w['message'])}</li>" for w in result["validation"]["warnings"])
        warnings = f'<section class="note warn"><span class="tape">小提醒</span><ul>{rows}</ul></section>'

    status_text = ("有需要你決定的地方" if not status_ok else "照你的決定排好" if result.get("accepted") or result.get("swapped")
                   else "照你的修改排好" if result.get("edited") else "全部檢查通過")
    raw = result["validation"]["cost"]
    over = raw["total"] > raw["budget"]
    highlight_items = "".join(f"<li>{_e(h)}</li>" for h in highlights_of(result["itinerary"]))
    highlights = (f'<section class="note highlights"><span class="tape">行程重點</span><ul>{highlight_items}</ul></section>'
                  if highlight_items else "")
    points_json = json.dumps(_map_points(result, request, places), ensure_ascii=False)
    crayon = CRAYON_JS.read_text(encoding="utf-8").replace("</", "<\\/")
    nav = ""
    if home is not None:
        journal = f'<a class="chip pink" href="{_e(home + journal_href)}">回到手帳</a>' if journal_href else ""
        nav = (f'<nav>{journal}<a class="chip cobalt" href="{_e(home)}index.html">回到地球</a>'
               f'<a class="chip orange" href="{_e(home)}plan.html">規劃行程</a></nav>')

    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>journey-atlas｜{_e(request['date'])} {_e(city_name)}一日行程</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Yellowtail&family=Gochi+Hand&family=Special+Elite&display=swap">
<style>
  :root {{
    --paper: #F8F7F3; --ink: #1E1E1E; --muted: #6f6a60; --line: #d9d3c6;
    --cobalt: #6B78B8; --cobaltD: #535F9A; --tomato: #B23A2A; --butter: #E3C46E;
    --orange: #D9954A; --olive: #7B9450; --pink: #D4878F;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; color: var(--ink); min-height: 100vh;
    font-family: -apple-system, "PingFang TC", "Noto Sans TC", "Microsoft JhengHei", sans-serif;
    {PAPER_BG}
  }}
  .cp-title {{ font-family: "Yellowtail", cursive; }}
  .cp-label {{ font-family: "Gochi Hand", cursive; }}
  .cp-type {{ font-family: "Special Elite", monospace; }}
  header {{ display: flex; flex-wrap: wrap; align-items: flex-end; gap: 10px 24px; padding: 26px 32px 6px; }}
  header .brand {{ font-family: "Yellowtail", cursive; font-size: 30px; color: var(--cobalt); line-height: 1; transform: rotate(-3deg); }}
  header h1 {{ margin: 0; font-size: 26px; }}
  header .meta {{ flex-basis: 100%; color: var(--muted); font: 14px "Special Elite", monospace; }}
  nav {{ margin-left: auto; display: flex; flex-wrap: wrap; gap: 10px; }}
  .chip {{ position: relative; isolation: isolate; display: inline-block; padding: 3px 14px 5px; color: #fff; text-decoration: none;
          font: 17px "Gochi Hand", cursive; transition: transform .15s; }}
  .chip::before {{ content: ""; position: absolute; inset: 0; z-index: -1; border-radius: 11px 15px 10px 14px;
                  background: var(--c, var(--cobalt)); filter: url(#cp-crayon); }}
  a.chip:hover {{ transform: translateY(-1px) rotate(-1.5deg); }}
  .chip.cobalt {{ --c: var(--cobalt); }} .chip.orange {{ --c: var(--orange); }} .chip.pink {{ --c: var(--pink); }}
  .chip.ok {{ --c: var(--olive); }} .chip.bad {{ --c: var(--tomato); }}
  h1 .chip {{ font-size: 15px; margin-left: 10px; vertical-align: 4px; }}
  main {{ display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(320px, 1fr); gap: 28px; padding: 16px 32px 36px; }}
  .mapwrap {{ position: relative; align-self: start; }}  /* as tall as the map, so the tape stays on its corner */
  #map {{ height: 640px; border: 10px solid #fff; border-radius: 4px; box-shadow: 0 6px 20px rgba(30,30,30,.14); transform: rotate(-.4deg); }}
  .mapwrap::before, .mapwrap::after {{ content: ""; position: absolute; z-index: 500; width: 110px; height: 24px; opacity: .85;
                                      background: var(--butter); filter: url(#cp-crayon); }}
  .mapwrap::before {{ top: -10px; left: 24px; transform: rotate(-4deg); }}
  .mapwrap::after {{ bottom: -8px; right: 30px; transform: rotate(3deg); background: var(--pink); }}
  .paper {{ background: #fff; border-radius: 6px 10px 7px 9px; padding: 22px 22px 18px; box-shadow: 0 6px 20px rgba(30,30,30,.12); }}
  ol.timeline {{ list-style: none; margin: 0; padding: 0; }}
  /* crayon boxes: the fill and the outline are drawn on ::after with the grainy crayon filter */
  .stop, .stub, .note, .decide .sub {{ position: relative; isolation: isolate; background: none; border: 0; }}
  .stop::after, .stub::after, .note::after, .decide .sub::after {{
    content: ""; position: absolute; inset: 0; z-index: -1; pointer-events: none;
    border-radius: 14px 8px 16px 9px; background: var(--box, var(--paper));
    border: 2.5px solid var(--edge, #c9bb9f); filter: url(#cp-grainText); }}
  .stop {{ display: flex; gap: 14px; align-items: flex-start; padding: 12px 14px; margin: 0 0 6px; scroll-margin: 30vh 0; }}
  .stop.meal {{ --box: #fbf0d6; }}
  .stop:target {{ --box: #f6e3a8; --edge: var(--cobalt); }}  /* arrived from the journal */
  .stop.has-problem {{ --edge: var(--tomato); }}
  .num {{ flex: 0 0 34px; height: 34px; display: grid; place-items: center; position: relative; isolation: isolate;
         color: #fff; font: 19px "Gochi Hand", cursive; }}
  .num::before {{ content: ""; position: absolute; inset: 0; z-index: -1; border-radius: 50%; background: var(--cobalt); filter: url(#cp-crayon); }}
  .num.meal-mark {{ font: 600 14px -apple-system, "PingFang TC", sans-serif; }}
  .num.meal-mark::before {{ background: var(--orange); }}
  .stop h3 {{ margin: 2px 0 0; font-size: 16px; }}
  .stop .time {{ font: 13px "Special Elite", monospace; color: var(--cobaltD); }}
  .stop .en {{ margin: 2px 0 0; color: var(--muted); font: 15px "Gochi Hand", cursive; }}
  .problem {{ margin: 6px 0 0; color: var(--tomato); font-size: 13px; }}
  .leg {{ position: relative; margin: 0 0 6px 30px; padding: 4px 0 4px 18px; color: var(--muted); font-size: 12px; }}
  .leg::before {{ content: ""; position: absolute; left: 0; top: -2px; bottom: -2px; width: 3px; border-radius: 2px;
                 background: var(--cobalt); filter: url(#cp-grainText); }}
  .stub {{ margin-top: 18px; padding: 14px 16px 14px 22px; font: 14px "Special Elite", monospace;
          display: grid; grid-template-columns: 1fr auto; row-gap: 4px; }}
  .stub::before {{ content: ""; position: absolute; left: 6px; top: 10px; bottom: 10px; width: 5px; background: var(--orange); filter: url(#cp-crayon); }}
  .stub .total {{ font-weight: 700; font-size: 16px; color: {'var(--tomato)' if over else 'var(--ink)'}; }}
  .links {{ margin: 8px 0 0; display: flex; flex-wrap: wrap; gap: 6px 12px; align-items: center; font-size: 12px; }}
  .links a {{ color: var(--cobaltD); text-decoration: none; border-bottom: 1.5px dashed var(--cobalt); }}
  .links a:hover {{ color: var(--tomato); border-color: var(--tomato); }}
  .ticket {{ position: relative; isolation: isolate; padding: 1px 8px; color: #7a5a2b; font-weight: 600; }}
  .ticket::before {{ content: ""; position: absolute; inset: 0; z-index: -1; border-radius: 8px 5px 9px 6px;
                    background: var(--tk, #f1dca8); filter: url(#cp-grainText); }}
  .ticket.free {{ --tk: #d9e4c6; color: #4f6332; }}
  .onsite {{ color: var(--muted); }}
  .note {{ margin-top: 24px; padding: 20px 16px 10px; font-size: 14px; }}
  .note ul {{ margin: 4px 0 0; padding-left: 18px; line-height: 1.6; }}
  .highlights li::marker {{ color: var(--cobalt); }}
{TAPE_CSS}  .conflict {{ --edge: #d98f80; --box: #fbefe9; }}
  .decided {{ --edge: #a9b1d8; }}
  .warn {{ --edge: #e2bb8a; }}
  .rain {{ --edge: #9fb7cf; --box: #eef3f7; }}
  .rain .tape {{ --tc: var(--cobalt); }}
  .rain .go {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; padding: 10px 0 6px; }}
  .rain [role=status] {{ font: 14px "Special Elite", monospace; color: var(--muted); }}
  .rain [role=status].error {{ color: var(--tomato); }}
  .conflict .tape {{ --tc: var(--tomato); }}
  .decided .tape {{ --tc: var(--cobalt); }}
{PICK_CSS}{DECIDE_CSS}{EDIT_CSS}  .warn .tape {{ --tc: var(--orange); }}
  footer {{ padding: 0 32px 28px; color: var(--muted); font: 12px/1.8 "Special Elite", monospace; }}
  .pin {{ display: block; overflow: visible; }}
  .leaflet-popup-content {{ font-family: -apple-system, "PingFang TC", sans-serif; }}
  @media (max-width: 900px) {{ main {{ grid-template-columns: 1fr; }} #map {{ height: 420px; }} }}
</style>
</head>
<body>
<header>
  <div class="brand">journey atlas</div>
  <h1>{_e(city_name)}一日行程<span class="chip {'ok' if status_ok else 'bad'}">{status_text}</span></h1>
  {nav}
  <div class="meta">{_e(request['date'])}（{day_zh}）｜{_e(request['start_time'])} 到 {_e(request['end_time'])}</div>
</header>
<main>
  <div class="mapwrap"><div id="map"></div></div>
  <div class="paper">
    {tools}
    <ol class="timeline">
{_timeline(result, places, request, transport)}
    </ol>
    <div class="stub">
      <span>門票</span><span>{cost['tickets']}</span>
      <span>交通</span><span>{cost['transport']}</span>
      <span>餐費</span><span>{cost['meals']}</span>
      <span>住宿</span><span>{cost['accommodation']}</span>
      <span class="total">總計（預算 {cost['budget']}）</span><span class="total">{cost['total']}</span>
    </div>
    {highlights}
    {conflicts}
    {warnings}
    {rain}
  </div>
</main>
<footer>{data_note(request)}<br>地圖資料 © OpenStreetMap contributors</footer>
<script>{crayon}</script>
<script>{API_JS}</script>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
  document.body.insertAdjacentHTML("afterbegin", CP_DEFS);
  const points = {points_json};
  const map = L.map('map', {{ scrollWheelZoom: false }});
  L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
    maxZoom: 18, attribution: '&copy; OpenStreetMap contributors'
  }}).addTo(map);
  const latlngs = points.map(p => [p.lat, p.lng]);
  L.polyline(latlngs, {{ color: CP.cobalt, weight: 4, dashArray: '8 8', opacity: .85 }}).addTo(map);
  function pinSVG(p) {{
    const w = p.start ? 54 : 34, fill = p.start ? CP.orange : CP.cobalt;
    const shape = p.start
      ? `<rect x="2" y="2" width="${{w - 4}}" height="30" rx="13" fill="${{fill}}"/>`
      : `<circle cx="17" cy="17" r="15" fill="${{fill}}"/>`;
    return `<svg class="pin" width="${{w}}" height="34" viewBox="0 0 ${{w}} 34">
      <g filter="url(#cp-crayon)">${{shape}}</g>
      <text x="${{w / 2}}" y="${{p.start ? 23 : 24}}" text-anchor="middle" fill="#fff"
        style="font: ${{p.start ? '600 13px -apple-system, PingFang TC, sans-serif' : '19px Gochi Hand, cursive'}}">${{cpEsc(p.label)}}</text></svg>`;
  }}
  points.forEach(p => {{
    const w = p.start ? 54 : 34;
    const icon = L.divIcon({{ className: '', html: pinSVG(p), iconSize: [w, 34], iconAnchor: [w / 2, 17] }});
    let text = p.time ? `<b>${{cpEsc(p.name)}}</b><br>${{p.time}}` : `<b>${{cpEsc(p.name)}}</b>`;
    if (p.gmap) text += `<br><a href="${{p.gmap}}" target="_blank" rel="noopener">Google 地圖</a>`;
    L.marker([p.lat, p.lng], {{ icon }}).addTo(map).bindPopup(text);
  }});
  map.fitBounds(L.latLngBounds(latlngs).pad(0.25));
</script>
{DECIDE_JS if plan_id and result.get('decisions') else ''}
{EDIT_JS if plan_id else ''}
</body>
</html>
"""
