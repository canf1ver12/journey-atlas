"""把排好的行程變成一頁旅行手帳

- build_journal()：從行程整理出手帳需要的資料（景點、時間、門票、路線）
- write_diary()：請 Claude 寫範例日記，程式檢查，沒過就重寫（選用，會花 1 到 3 次訂閱額度）
- render_journal_html()：輸出 crayon-pantry 蠟筆風格的拼貼手帳頁，可以拖曳、改字、加照片、換主題

手帳頁不需要網路：路線小圖用 SVG 畫，不載入地圖圖磚
"""

import html
import json
import re
from pathlib import Path

from planner.data import city_info, list_cities, load_places, start_location, ticket_price, to_minutes, weekday_of
from planner.diary_check import check_diary, drop_failed
from planner.llm import LLMError, call_claude
from planner.render import google_maps_url
from planner.style import PAGE_BG
from planner.validator import MEAL_RULES, WEEKDAY_ZH

TEMPLATE = Path(__file__).resolve().parent / "templates" / "journal.html"
CRAYON_JS = Path(__file__).resolve().parent / "templates" / "crayon-stickers.js"

# 景點類別對應手帳貼紙的圖示，依照順序找第一個符合的
ICON_BY_CATEGORY = [
    ("church", "church"), ("palace", "palace"), ("art", "frame"), ("science", "gear"),
    ("technology", "gear"), ("museum", "museum"), ("nature", "tree"), ("park", "tree"),
    ("market", "market"), ("food", "market"), ("viewpoint", "tower"),
]

DIARY_SYSTEM = """你是旅行手帳的寫作助手，幫使用者寫一份「範例日記」，讓他知道手帳可以怎麼寫
用第一人稱、繁體中文、台灣用語、輕鬆口語的語氣，像真人寫在手帳上的短句
每一句 30 個字以內，不要用破折號和分號
這是示範用的虛構內容，只根據行程寫感受和小細節，不要編造具體的人名或店名
只寫行程裡有的景點，提到幾點、待多久、早上或下午時要和行程的時間一樣"""

MAX_DIARY_REWRITES = 2

DIARY_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "intro": {"type": "string"},
        "entries": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"place_id": {"type": "string"}, "text": {"type": "string"}},
                "required": ["place_id", "text"],
            },
        },
        "outro": {"type": "string"},
    },
    "required": ["title", "intro", "entries", "outro"],
}


# 依季節給一組顏色，再用城市名稱固定挑其中一個，同一座城市同一季每次都是同一個顏色
SEASON_COLORS = {
    "winter": ["#2c4a6e", "#5b5f8a", "#3d5a5c", "#6b4f6e"],
    "spring": ["#b86b7a", "#6a8f5a", "#c7864a", "#5f86a8"],
    "summer": ["#3f7d6e", "#c08a2e", "#2f7fa3", "#c0603f"],
    "autumn": ["#a8513a", "#8a6a2e", "#7a4e6e", "#4f6e48"],
}

THEME_PRESETS = ["#2c4a6e", "#5b5f8a", "#3f7d6e", "#2f7fa3", "#a8513a", "#b86b7a", "#c08a2e", "#4a4a4a"]


SEASON_ZH = {"winter": "冬天", "spring": "春天", "summer": "夏天", "autumn": "秋天"}


def season_of(date_str):
    month = int(date_str[5:7])
    return {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
            6: "summer", 7: "summer", 8: "summer"}.get(month, "autumn")


def auto_theme_color(city, date_str):
    palette = SEASON_COLORS[season_of(date_str)]
    return palette[sum(map(ord, city.lower())) % len(palette)]


def _icon_for(place):
    for category, icon in ICON_BY_CATEGORY:
        if category in place["categories"]:
            return icon
    return "landmark"


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "trip"


def build_journal(request, itinerary, places, journal_id, title=None, diary=None, theme_color=None):
    """整理成手帳資料（純資料，不呼叫 Claude），城市看 request 的 city"""
    date_str = request["date"]
    info = city_info(request)
    stops = sorted(itinerary.get("stops", []), key=lambda s: to_minutes(s["start"]))

    items = []
    for s in stops:
        if s.get("type") == "place" and s.get("place_id") in places:
            p = places[s["place_id"]]
            items.append({
                "kind": "place",
                "id": p["id"],
                "name": p["name"],
                "name_en": p["name_en"],
                "start": s["start"],
                "end": s["end"],
                "icon": _icon_for(p),
                "price": ticket_price(p, date_str),
                "lat": p["lat"],
                "lng": p["lng"],
                "gmap": google_maps_url(p, info),
                "ticket_url": p.get("ticket_url"),
                "ticket_note": p.get("ticket_note"),
            })
        elif s.get("type") == "meal":
            items.append({
                "kind": "meal",
                "meal": s.get("meal"),
                "name": MEAL_RULES.get(s.get("meal"), {}).get("name", s.get("meal")),
                "start": s["start"],
                "end": s["end"],
            })

    start = places.get(start_location(request))
    city = info["name_local"]
    return {
        "id": journal_id,
        "title": title or f"{info['name']}一日",
        "city": city,
        "city_en": info["name_en"],
        "date": date_str,
        "weekday": WEEKDAY_ZH[weekday_of(date_str)],
        "season": season_of(date_str),
        "theme_color": theme_color or auto_theme_color(city, date_str),
        "theme_presets": THEME_PRESETS,
        "start": {"name": start["name"], "lat": start["lat"], "lng": start["lng"]},
        "items": items,
        "diary": diary or {},
    }


def diary_prompt(journal):
    lines = []
    for it in journal["items"]:
        if it["kind"] == "place":
            lines.append(f"- {it['start']} 到 {it['end']}：{it['id']}（{it['name']}）")
        else:
            lines.append(f"- {it['start']} 到 {it['end']}：{it['name']}")
    return f"""旅行日期：{journal['date']}（{journal['weekday']}），城市：{journal['city']}，{SEASON_ZH[journal['season']]}

當天行程：
{chr(10).join(lines)}

請寫：
- title：這一天的手帳標題，10 個字以內
- intro：開頭一句話
- entries：每個景點一句，place_id 要和行程一樣
- outro：結尾一句話"""


def rewrite_prompt(journal, diary, issues):
    draft = {**diary, "entries": [{"place_id": k, "text": v} for k, v in diary["entries"].items()]}
    return f"""{diary_prompt(journal)}

這是上一版：
{json.dumps(draft, ensure_ascii=False, indent=2)}

程式檢查發現這些地方和行程對不上：
{chr(10).join(f"- {i['field']}：{i['message']}" for i in issues)}

請改掉這些問題，其他句子照抄，輸出完整的日記"""


def _parse_diary(out):
    return {"title": out["title"], "intro": out["intro"],
            "entries": {e["place_id"]: e["text"] for e in out["entries"]}, "outro": out["outro"]}


def write_diary(journal, llm=call_claude, max_rewrites=MAX_DIARY_REWRITES):
    """請 Claude 寫範例日記，程式檢查（diary_check.py），沒過就附上問題請它重寫，最多 max_rewrites 次

    回傳 {"title", "intro", "entries": {place_id: text}, "outro", "generated_by", "rewrites", "removed"}
    交出問題最少的一版，還是不對的句子拿掉（removed 記下原因），不放錯的內容
    第一次就失敗會丟出 LLMError，重寫時失敗就用目前最好的一版
    """
    city = next(c["id"] for c in list_cities() if c["name_local"] == journal["city"])
    places = load_places(city)
    out, _meta = llm(DIARY_SYSTEM, diary_prompt(journal), DIARY_SCHEMA)
    diary = best = _parse_diary(out)
    issues = best_issues = check_diary(journal, diary, places)
    rewrites = 0
    while issues and rewrites < max_rewrites:
        try:
            out, _meta = llm(DIARY_SYSTEM, rewrite_prompt(journal, diary, issues), DIARY_SCHEMA)
        except LLMError:
            break
        rewrites += 1
        diary = _parse_diary(out)
        issues = check_diary(journal, diary, places)
        if len(issues) < len(best_issues):
            best, best_issues = diary, issues
    return {
        **drop_failed(best, best_issues),
        "generated_by": "Claude（範例日記，可以直接修改）",
        "rewrites": rewrites,
        "removed": [i["message"] for i in best_issues],
    }


def render_journal_html(journal, plan_href=None):
    """plan_href 是對應的一日行程頁，有給的話路線小圖和時間軸可以點過去"""
    journal = {k: v for k, v in journal.items() if k != "highlights"}  # older journals stored them
    data = json.dumps({**journal, "plan": plan_href}, ensure_ascii=False).replace("</", "<\\/")
    title = journal["diary"].get("title") or journal["title"]
    page = TEMPLATE.read_text(encoding="utf-8")
    crayon = CRAYON_JS.read_text(encoding="utf-8").replace("</", "<\\/")
    return (page.replace("__TITLE__", html.escape(f"{title}｜{journal['date']}"))
                .replace("__CRAYON__", crayon)
                .replace("__PAGE__", PAGE_BG)
                .replace("__DATA__", data))
