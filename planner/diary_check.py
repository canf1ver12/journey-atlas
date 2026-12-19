"""範例日記的程式檢查：日記寫的景點和時間要和行程對得上（純程式，不呼叫 Claude）

和 validator.py 一樣是裁判，只看得出數得出來的錯：
- 每個景點都有寫到，沒有多寫行程以外的景點
- 沒有提到同一座城市裡、但這天沒排的景點
- 幾點、待多久、早上或下午，要和那一站的時間對得上
感受寫得好不好、資料裡沒有的地名，程式看不出來
"""

import re

from planner.data import to_minutes

CLOCK_SLACK_MIN = 15      # "八點" for a stop that starts at 08:10 is fine
DURATION_SLACK_MIN = 30   # "兩個小時" for a 100-minute visit is fine
MIN_PART_LEN = 4          # shorter pieces of a name (觀景台, 老城區) are ordinary words

DIGITS = {"零": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
NUM = r"(?:\d{1,2}|[一二兩三四五六七八九十]{1,3})"
PERIOD = r"(凌晨|清晨|早上|上午|中午|下午|傍晚|晚上)?"
CLOCK_RE = re.compile(rf"{PERIOD}\s*(?:(\d{{1,2}})[:：](\d{{2}})|({NUM})\s*點(半)?(?!點))")
DURATION_RE = re.compile(rf"({NUM})\s*(個半|個)?\s*(小時|鐘頭|分鐘)(半)?|(半)\s*個?\s*(?:小時|鐘頭)")
STAY_RE = re.compile(r"(待|逛|停留|參觀)[^，。、！？\s]{0,4}$")

# the stop has to overlap this part of the day
DAY_PARTS = {
    "一早": (0, 630), "清晨": (0, 540), "早上": (0, 720), "上午": (0, 720), "中午": (660, 840),
    "下午": (720, 1080), "傍晚": (960, 1200), "黃昏": (960, 1200), "晚上": (1020, 1440),
}


def _number(text):
    """'12'、'十二'、'兩' -> 數字"""
    if text.isdigit():
        return int(text)
    tens, has_ten, ones = text.partition("十")
    if not has_ten:
        return DIGITS.get(text, 0)
    return (DIGITS.get(tens, 1) if tens else 1) * 10 + DIGITS.get(ones, 0)


def clock_times(text):
    """文字裡提到的幾點：[(原文, [可能的分鐘數])]，沒寫上午下午時兩種都算"""
    found = []
    for m in CLOCK_RE.finditer(text):
        period, h, minute, spoken, half = m.groups()
        if spoken == "一" and not half and period not in ("中午", "下午", "凌晨"):
            continue  # 「有一點累」不是時間
        hour = int(h) if h else _number(spoken)
        if hour > 24:
            continue
        base = hour * 60 + (int(minute) if minute else 30 if half else 0)
        if hour >= 12 or period in ("凌晨", "清晨", "早上", "上午"):
            options = [base]
        elif period in ("下午", "傍晚", "晚上") or (period == "中午" and hour < 11):
            options = [base + 720]
        else:
            options = [base] if h else [base, base + 720]
        found.append((m.group(0).strip(), options))
    return found


def durations(text):
    """文字裡提到的時間長度：[(原文, 分鐘數, 是不是在說停留多久)]，「排隊十分鐘」不算停留"""
    found = []
    for m in DURATION_RE.finditer(text):
        num, unit, kind, half_after, half_only = m.groups()
        if half_only:
            minutes = 30
        else:
            minutes = _number(num) * (1 if kind == "分鐘" else 60)
            if kind != "分鐘" and (unit == "個半" or half_after):
                minutes += 30
        stay = bool(STAY_RE.search(text[:m.start()]))
        found.append((m.group(0).strip(), minutes, stay))
    return found


def name_parts(place):
    """日記可能怎麼稱呼這個景點：全名、拿掉括號、用「與」「和」拆開的每一段、英文和當地文名稱"""
    name = place["name"]
    bare = re.sub(r"（.*?）", "", name)
    parts = {name, bare, *re.findall(r"（(.*?)）", name), *re.split(r"[與和、]", bare)}
    parts |= {place.get("name_en", ""), place.get("name_local", "")}
    return {p.strip().lower() for p in parts if len(p.strip()) >= MIN_PART_LEN} | {name.lower()}


def _issue(field, message):
    return {"field": field, "message": message}


def check_diary(journal, diary, places):
    """回傳 [{"field": "title" | "intro" | "outro" | 景點 id, "message"}]，空的就是通過

    places 是這座城市的景點資料，用來認出這天沒排的景點
    """
    stops = {it["id"]: it for it in journal["items"] if it["kind"] == "place"}
    entries = diary.get("entries", {})
    issues = []

    for pid, stop in stops.items():
        if not entries.get(pid, "").strip():
            issues.append(_issue(pid, f"行程有「{stop['name']}」，日記沒有寫到"))
    for pid in entries:
        if pid not in stops:
            issues.append(_issue(pid, f"「{pid}」不在這天的行程裡"))

    planned = " ".join(" ".join((s["name"], s.get("name_en", ""))) for s in stops.values()).lower()
    planned += " " + " ".join(" ".join(name_parts(places[p])) for p in stops if p in places)
    absent = [(p["name"], sorted((n for n in name_parts(p) if n not in planned), key=len, reverse=True))
              for pid, p in places.items() if pid not in stops]

    texts = {k: diary.get(k) or "" for k in ("title", "intro", "outro")}
    texts |= {pid: t for pid, t in entries.items() if pid in stops}
    times = [to_minutes(t) for it in journal["items"] for t in (it["start"], it["end"])]
    for field, text in texts.items():
        for name, parts in absent:
            hit = next((n for n in parts if n in text.lower()), None)
            if hit:
                issues.append(_issue(field, f"提到「{hit}」，但是這天沒有排「{name}」"))

        stop = stops.get(field)
        label = f"「{stop['name']}」是 {stop['start']} 到 {stop['end']}" if stop else "當天的行程"
        start, end = (to_minutes(stop["start"]), to_minutes(stop["end"])) if stop else (min(times), max(times))
        for said, options in clock_times(text):
            if not any(start - CLOCK_SLACK_MIN <= t <= end + CLOCK_SLACK_MIN for t in options):
                issues.append(_issue(field, f"寫「{said}」，和{label}對不上"))
        for said, minutes, stay in durations(text):
            too_short = stop and stay and minutes < end - start - DURATION_SLACK_MIN
            if too_short or minutes > end - start + DURATION_SLACK_MIN:
                issues.append(_issue(field, f"寫「{said}」，和{label}（共 {end - start} 分鐘）對不上"))
        if stop:
            for word, (lo, hi) in DAY_PARTS.items():
                if word in text and not (start < hi and end > lo):
                    issues.append(_issue(field, f"寫「{word}」，和{label}對不上"))
    return issues


def drop_failed(diary, issues):
    """重寫之後還是不對的句子拿掉，留給使用者自己寫，不放錯的內容"""
    bad = {i["field"] for i in issues}
    return {**diary,
            **{k: "" for k in ("title", "intro", "outro") if k in bad},
            "entries": {pid: t for pid, t in diary["entries"].items() if pid not in bad}}
