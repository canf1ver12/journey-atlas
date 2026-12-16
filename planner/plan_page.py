"""規劃行程頁（journals/plan.html）和排好的行程頁（journals/plans/<id>.html）

規劃行程頁是一張表單，送出後呼叫本機的 scripts/serve.py 排行程
在 GitHub Pages 這種靜態網站上沒有後端，送出會顯示無法排行程，但已經排好的行程頁照樣可以看
排好的行程存成 plans/<id>.json（需求和結果），頁面可以隨時用目前的規則重新畫
"""

import html
import json
import re
from datetime import date
from pathlib import Path

from planner.render import CRAYON_JS, render_html
from planner.validator import DEFAULT_START_LOCATION, validate

CATEGORY_ZH = {
    "architecture": "建築", "history": "歷史", "landmark": "地標", "church": "教堂",
    "viewpoint": "觀景", "market": "市集", "food": "美食", "local_life": "在地生活",
    "palace": "宮殿", "museum": "博物館", "art": "藝術", "nature": "自然", "park": "公園",
    "science": "科學", "technology": "科技", "design": "設計", "shopping": "購物",
}
PACE_ZH = {"relaxed": "悠閒", "normal": "剛好", "packed": "緊湊"}

DEFAULT_REQUEST = {
    "date": "2027-01-12", "start_time": "08:00", "end_time": "21:00", "budget_eur": 180,
    "breakfast_budget_eur": 10, "lunch_budget_eur": 15, "dinner_budget_eur": 25,
    "accommodation_eur": 90, "interests": [], "pace": "normal", "must_visit": [], "avoid": [],
    "start_location": DEFAULT_START_LOCATION,
}


def _e(text):
    return html.escape(str(text), quote=True)


def revalidate(request, saved, places, transport):
    """用目前的規則重新檢查一次行程，補齊畫圖需要的資料"""
    validation = validate(saved["itinerary"], request, places, transport)
    unresolved = saved.get("unresolved")
    if unresolved is None:
        unresolved = list(saved.get("conflicts", [])) + [e["message"] for e in validation["errors"]]
    return {
        "itinerary": saved["itinerary"],
        "validation": validation,
        "unresolved": unresolved,
        "status": "ok" if not unresolved else "unresolved",
        "revisions": saved.get("revisions", 0),
        "llm_calls": saved.get("llm_calls", 0),
    }


BUDGET_FIELDS = ("budget_eur", "breakfast_budget_eur", "lunch_budget_eur", "dinner_budget_eur", "accommodation_eur")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def parse_request(form, places):
    """檢查表單送來的需求，回傳 (request, None) 或 (None, 錯誤訊息)"""
    if not isinstance(form, dict):
        return None, "需求格式不對"
    try:
        date.fromisoformat(str(form.get("date", "")))
    except ValueError:
        return None, "日期格式要是 YYYY-MM-DD"
    for key in ("start_time", "end_time"):
        if not TIME_RE.match(str(form.get(key, ""))):
            return None, "時間格式要是 HH:MM"
    if form["start_time"] >= form["end_time"]:
        return None, "結束時間要晚於出發時間"
    budgets = {}
    for key in BUDGET_FIELDS:
        try:
            value = float(form.get(key, 0) or 0)
        except (TypeError, ValueError):
            return None, "預算要填數字"
        if not 0 <= value <= 100000:
            return None, "預算要填 0 以上的數字"
        budgets[key] = int(value) if value.is_integer() else value
    if form.get("pace") not in PACE_ZH:
        return None, "步調只能選悠閒、剛好或緊湊"
    start = form.get("start_location") or DEFAULT_START_LOCATION
    if start not in places:
        return None, "出發地點不在景點資料裡"
    lists = {}
    for key in ("interests", "must_visit", "avoid"):
        value = form.get(key) or []
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            return None, "興趣和景點要是清單"
        if key == "must_visit" and any(v not in places for v in value):
            return None, "一定要去的景點不在景點資料裡"
        lists[key] = [v for v in value if v in places or v in CATEGORY_ZH]
    request = {
        "date": form["date"],
        "start_time": form["start_time"],
        "end_time": form["end_time"],
        **budgets,
        **lists,
        "pace": form["pace"],
        "start_location": start,
    }
    return request, None


def default_title(request):
    tags = [CATEGORY_ZH.get(c, c) for c in request.get("interests", [])][:3]
    return "・".join(tags) + "的一天" if tags else "慕尼黑的一天"


def save_plan(site_dir, plan_id, request, saved, places, transport, title=None):
    """把一次排程存成 plans/<id>.json 和 plans/<id>.html，回傳相對於網站根目錄的連結"""
    plan_dir = Path(site_dir) / "plans"
    plan_dir.mkdir(parents=True, exist_ok=True)
    result = revalidate(request, saved, places, transport)
    record = {
        "id": plan_id,
        "title": title or default_title(request),
        "request": request,
        **{k: saved[k] for k in ("itinerary", "conflicts", "unresolved", "revisions", "llm_calls") if k in saved},
        "status": result["status"],
    }
    (plan_dir / f"{plan_id}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    (plan_dir / f"{plan_id}.html").write_text(render_html(result, request, places, home="../"), encoding="utf-8")
    return f"plans/{plan_id}.html"


def list_plans(site_dir):
    """讀出所有排好的行程，日期新的在前"""
    plans = []
    for path in sorted((Path(site_dir) / "plans").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        plans.append({
            "href": f"plans/{record['id']}.html",
            "date": record["request"]["date"],
            "title": record.get("title") or default_title(record["request"]),
            "ok": record.get("status") == "ok",
        })
    return sorted(plans, key=lambda p: (p["date"], p["href"]), reverse=True)


def _chips(name, options, checked):
    return "".join(
        f'<label class="pick"><input type="checkbox" name="{name}" value="{_e(v)}"'
        f'{" checked" if v in checked else ""}><span>{_e(label)}</span></label>'
        for v, label in options
    )


def render_plan_page(places, plans, request=None):
    """places: {id: place}；plans: list_plans() 的結果"""
    req = {**DEFAULT_REQUEST, **(request or {})}
    place_list = sorted(places.values(), key=lambda p: p["name"])
    categories = sorted({c for p in place_list for c in p["categories"]}, key=lambda c: CATEGORY_ZH.get(c, c))
    cat_opts = [(c, CATEGORY_ZH.get(c, c)) for c in categories]
    place_opts = [(p["id"], p["name"]) for p in place_list]

    pace = "".join(
        f'<label class="pick"><input type="radio" name="pace" value="{k}"{" checked" if req["pace"] == k else ""}>'
        f'<span>{v}</span></label>'
        for k, v in PACE_ZH.items()
    )
    start = "".join(
        f'<option value="{_e(i)}"{" selected" if i == req["start_location"] else ""}>{_e(n)}</option>'
        for i, n in place_opts
    )

    def num(key, label):
        return (f'<label class="field"><span>{label}</span>'
                f'<input type="number" name="{key}" min="0" step="1" value="{_e(req[key])}" required></label>')

    trips = "".join(
        f'<li><a class="trip" href="{_e(p["href"])}"><span class="d">{_e(p["date"])}</span>'
        f'<span class="t">{_e(p["title"])}</span><span class="chip {"ok" if p["ok"] else "bad"}">'
        f'{"通過" if p["ok"] else "待決定"}</span></a></li>'
        for p in plans
    )
    trips_html = (f'<section class="paper list"><span class="tape">排好的行程</span><ol>{trips}</ol></section>'
                  if trips else "")
    crayon = CRAYON_JS.read_text(encoding="utf-8").replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>journey-atlas｜規劃行程</title>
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
    background-color: var(--paper);
    background-image: radial-gradient(#d9d3c6 1px, transparent 1.3px);
    background-size: 18px 18px;
  }}
  header {{ display: flex; flex-wrap: wrap; align-items: flex-end; gap: 10px 24px; padding: 26px 32px 6px; }}
  header .brand {{ font-family: "Yellowtail", cursive; font-size: 30px; color: var(--cobalt); line-height: 1; transform: rotate(-3deg); }}
  header h1 {{ margin: 0; font-size: 26px; }}
  nav {{ margin-left: auto; display: flex; gap: 10px; }}
  .chip {{ position: relative; isolation: isolate; display: inline-block; padding: 3px 14px 5px; color: #fff; text-decoration: none;
          font: 17px "Gochi Hand", cursive; border: 0; cursor: pointer; background: none; transition: transform .15s; }}
  .chip::before {{ content: ""; position: absolute; inset: 0; z-index: -1; border-radius: 11px 15px 10px 14px;
                  background: var(--c, var(--cobalt)); filter: url(#cp-crayon); }}
  a.chip:hover, button.chip:hover {{ transform: translateY(-1px) rotate(-1.5deg); }}
  .chip.cobalt {{ --c: var(--cobalt); }} .chip.orange {{ --c: var(--orange); }}
  .chip.ok {{ --c: var(--olive); }} .chip.bad {{ --c: var(--tomato); }}
  main {{ display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(280px, 1fr); gap: 28px; padding: 18px 32px 40px; align-items: start; }}
  .paper {{ position: relative; background: #fff; border-radius: 6px 10px 7px 9px; padding: 28px 24px 22px; box-shadow: 0 6px 20px rgba(30,30,30,.12); }}
  .tape {{ position: absolute; top: -12px; left: 14px; padding: 2px 14px 3px; color: #fff; isolation: isolate;
          font: 16px "Gochi Hand", cursive; transform: rotate(-2deg); }}
  .tape::before {{ content: ""; position: absolute; inset: 0; z-index: -1; background: var(--olive); filter: url(#cp-crayon); }}
  fieldset {{ border: 0; margin: 0 0 18px; padding: 0; }}
  legend {{ padding: 0; margin-bottom: 8px; font: 18px "Gochi Hand", cursive; color: var(--cobaltD); }}
  .row {{ display: flex; flex-wrap: wrap; gap: 10px 14px; }}
  .field {{ display: flex; flex-direction: column; gap: 3px; font-size: 13px; color: var(--muted); }}
  .field input, .field select {{ font: 15px "Special Elite", monospace; color: var(--ink); padding: 6px 8px; min-width: 110px;
          background: var(--paper); border: 2px dashed var(--line); border-radius: 8px 5px 9px 6px; }}
  .field input[type=number] {{ width: 110px; }}
  .field input:focus, .field select:focus {{ outline: none; border-color: var(--cobalt); }}
  .picks {{ display: flex; flex-wrap: wrap; gap: 8px; }}
  .pick input {{ position: absolute; opacity: 0; pointer-events: none; }}
  .pick span {{ position: relative; isolation: isolate; display: inline-block; padding: 3px 12px 4px; cursor: pointer;
               font-size: 14px; border: 2px dashed var(--line); border-radius: 10px 6px 11px 7px; transition: transform .12s; }}
  .pick span::before {{ content: ""; position: absolute; inset: -2px; z-index: -1; border-radius: inherit; opacity: 0;
                       background: var(--c, var(--cobalt)); filter: url(#cp-crayon); transition: opacity .12s; }}
  .pick input:checked + span {{ color: #fff; border-color: transparent; }}
  .pick input:checked + span::before {{ opacity: 1; }}
  .pick input:focus-visible + span {{ outline: 2px solid var(--cobaltD); outline-offset: 2px; }}
  .pick span:hover {{ transform: rotate(-1.5deg); }}
  .must {{ --c: var(--olive); }} .avoid {{ --c: var(--tomato); }} .pace {{ --c: var(--orange); }}
  .actions {{ display: flex; align-items: center; gap: 16px; margin-top: 8px; }}
  .actions .chip {{ font-size: 21px; padding: 5px 22px 7px; }}
  .actions .chip[disabled] {{ cursor: progress; opacity: .7; }}
  #status {{ font: 14px "Special Elite", monospace; color: var(--muted); }}
  #status.error {{ color: var(--tomato); }}
  .list ol {{ list-style: none; margin: 0; padding: 0; }}
  .trip {{ display: grid; grid-template-columns: auto 1fr auto; gap: 10px; align-items: center; padding: 10px 6px;
          color: inherit; text-decoration: none; border-bottom: 2px dashed var(--line); }}
  .trip:hover .t {{ color: var(--cobaltD); }}
  .trip .d {{ font: 13px "Special Elite", monospace; color: var(--muted); }}
  .trip .chip {{ font-size: 14px; padding: 1px 10px 3px; }}
  @media (max-width: 900px) {{ main {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<header>
  <div class="brand">journey atlas</div>
  <h1>規劃行程</h1>
  <nav><a class="chip cobalt" href="index.html">回到地球</a></nav>
</header>
<main>
  <form class="paper" id="planForm">
    <span class="tape">慕尼黑一日</span>
    <fieldset>
      <legend>日期和時間</legend>
      <div class="row">
        <label class="field"><span>日期</span><input type="date" name="date" value="{_e(req['date'])}" required></label>
        <label class="field"><span>出發</span><input type="time" name="start_time" value="{_e(req['start_time'])}" required></label>
        <label class="field"><span>結束</span><input type="time" name="end_time" value="{_e(req['end_time'])}" required></label>
        <label class="field"><span>出發地點</span><select name="start_location">{start}</select></label>
      </div>
    </fieldset>
    <fieldset>
      <legend>預算（歐元）</legend>
      <div class="row">
        {num('budget_eur', '當天總預算')}{num('breakfast_budget_eur', '早餐')}{num('lunch_budget_eur', '午餐')}
        {num('dinner_budget_eur', '晚餐')}{num('accommodation_eur', '住宿')}
      </div>
    </fieldset>
    <fieldset>
      <legend>興趣</legend>
      <div class="picks">{_chips('interests', cat_opts, req['interests'])}</div>
    </fieldset>
    <fieldset class="pace">
      <legend>步調</legend>
      <div class="picks">{pace}</div>
    </fieldset>
    <fieldset class="must">
      <legend>一定要去</legend>
      <div class="picks">{_chips('must_visit', place_opts, req['must_visit'])}</div>
    </fieldset>
    <fieldset class="avoid">
      <legend>不想去</legend>
      <div class="picks">{_chips('avoid', cat_opts + place_opts, req['avoid'])}</div>
    </fieldset>
    <div class="actions">
      <button class="chip orange" type="submit" id="submitBtn">排行程</button>
      <span id="status" role="status" aria-live="polite"></span>
    </div>
  </form>
  {trips_html}
</main>
<script>{crayon}</script>
<script>
  document.body.insertAdjacentHTML("afterbegin", CP_DEFS);
  const form = document.getElementById("planForm");
  const btn = document.getElementById("submitBtn");
  const status = document.getElementById("status");
  const NUMS = ["budget_eur", "breakfast_budget_eur", "lunch_budget_eur", "dinner_budget_eur", "accommodation_eur"];
  const LISTS = ["interests", "must_visit", "avoid"];

  function collect() {{
    const fd = new FormData(form);
    const req = {{}};
    for (const [k, v] of fd.entries()) {{
      if (LISTS.includes(k)) continue;
      req[k] = NUMS.includes(k) ? Number(v) : v;
    }}
    for (const k of LISTS) req[k] = fd.getAll(k);
    return req;
  }}

  form.addEventListener("submit", async (ev) => {{
    ev.preventDefault();
    btn.disabled = true;
    status.className = "";
    status.textContent = "Claude 排程中……";
    try {{
      const res = await fetch("api/plan", {{
        method: "POST", headers: {{ "Content-Type": "application/json" }}, body: JSON.stringify(collect()),
      }});
      const data = await res.json().catch(() => null);
      if (!data) throw new Error("目前是靜態網頁，無法排行程");
      if (!res.ok) throw new Error(data.error || "排行程失敗");
      location.href = data.href;
    }} catch (err) {{
      status.className = "error";
      status.textContent = err instanceof TypeError ? "目前是靜態網頁，無法排行程" : err.message;
      btn.disabled = false;
    }}
  }});
</script>
</body>
</html>
"""


def write_plan_page(site_dir, places):
    out = Path(site_dir) / "plan.html"
    out.write_text(render_plan_page(places, list_plans(site_dir)), encoding="utf-8")
    return out
