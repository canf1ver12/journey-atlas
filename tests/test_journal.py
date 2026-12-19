import copy
import json

from planner.atlas import collect, render_atlas_html, render_shelf_js
from planner.data import load_places
from planner.journal import DIARY_SCHEMA, auto_theme_color, build_journal, render_journal_html, slugify, write_diary
from tests.test_validator import BASE_REQUEST, VALID_ITINERARY

PLACES = load_places()


def make(date="2027-01-12", journal_id="2027-01-12-basic", **kwargs):
    it = copy.deepcopy(VALID_ITINERARY)
    it["date"] = date
    j = build_journal({**BASE_REQUEST, "date": date}, it, PLACES, journal_id, **kwargs)
    j["html"] = f"{journal_id}.html"
    return j


def test_build_journal_items_in_time_order():
    j = make()
    kinds = [i["kind"] for i in j["items"]]
    assert kinds == ["meal", "place", "place", "meal", "place", "place", "meal"]
    assert j["weekday"] == "星期二"
    residenz = next(i for i in j["items"] if i.get("id") == "residenz")
    assert residenz["price"] == 10 and residenz["icon"] == "palace"
    assert "google.com/maps" in residenz["gmap"]


def test_sunday_ticket_price_in_journal():
    j = make(date="2027-01-10", journal_id="2027-01-10-sunday")
    pinakothek = next(i for i in j["items"] if i.get("id") == "alte_pinakothek")
    assert pinakothek["price"] == 1


def test_journal_html_embeds_data_safely():
    j = make(title="</script><b>測試</b>")
    page = render_journal_html(j)
    assert "</script><b>" not in page          # 不會被標題截斷 script
    assert "München" in page and "ENTRY" in page
    assert "__DATA__" not in page


def test_write_diary_keeps_only_known_places():
    j = make()

    def fake(system, user, schema):
        assert schema is DIARY_SCHEMA
        assert "residenz" in user
        return {"title": "冬天的王宮", "intro": "早上好冷", "outro": "晚餐很好吃",
                "entries": [{"place_id": "residenz", "text": "天花板好華麗"},
                            {"place_id": "hofbraeuhaus", "text": "這個不在行程裡"}]}, {"seconds": 0}

    diary = write_diary(j, llm=fake, max_rewrites=0)
    assert diary["entries"] == {"residenz": "天花板好華麗"}
    assert "範例日記" in diary["generated_by"]


def test_atlas_groups_by_city_and_sorts_trips():
    a = make(date="2027-01-12", journal_id="b")
    b = make(date="2027-07-10", journal_id="a")
    trips, cities, places = collect([a, b])
    assert [t["date"] for t in trips] == ["2027-01-12", "2027-07-10"]
    assert len(cities) == 1 and cities[0]["trips"] == ["b", "a"]
    residenz = next(p for p in places if p["id"] == "residenz")
    assert residenz["trips"] == ["b", "a"]
    assert trips[0]["color"] != trips[1]["color"]   # 冬天和夏天配到不同的主題色
    assert len(trips[0]["route"]) == 5              # 出發地 + 4 個景點


def test_atlas_html_renders():
    page = render_atlas_html([make()])
    assert "__DATA__" not in page and "__CRAYON__" not in page
    assert '"trips": [{' in page and "Journey Atlas" in page


def test_timeline_dots_have_a_label_with_title_and_city():
    page = render_atlas_html([make()])
    assert 'id="tip"' in page and 'id="tPicked"' in page
    assert collect([make()])[0][0]["city_zh"] == "慕尼黑"


def test_slugify():
    assert slugify("s1_monday_museums") == "s1-monday-museums"
    assert slugify("請求") == "trip"


def test_theme_color_is_automatic_but_overridable():
    assert make()["theme_color"] == auto_theme_color("München", "2027-01-12")
    assert auto_theme_color("München", "2027-01-12") == auto_theme_color("München", "2027-02-20")  # 同一季同一色
    assert make(theme_color="#123456")["theme_color"] == "#123456"


def test_journal_items_carry_ticket_links():
    residenz = next(i for i in make()["items"] if i.get("id") == "residenz")
    assert residenz["ticket_url"].startswith("https://")
    peter = build_journal({**BASE_REQUEST}, {"stops": [
        {"type": "place", "place_id": "alter_peter", "start": "09:00", "end": "09:45"}]}, PLACES, "x")["items"][0]
    assert peter["ticket_note"] == "現場購票，只收現金"


def test_shelf_lists_every_journal_newest_first():
    js = render_shelf_js([make(), make("2027-02-09", "2027-02-09-b", title="二月")])
    shelf = json.loads(js.removeprefix("window.SHELF = ").rstrip(";\n"))
    assert [t["id"] for t in shelf] == ["2027-02-09-b", "2027-01-12-basic"]
    assert shelf[0]["title"] == "二月" and shelf[0]["href"] == "2027-02-09-b.html"


def test_journal_page_has_no_highlights():
    from planner.journal import render_journal_html
    journal = make()
    assert "highlights" not in journal
    page = render_journal_html({**journal, "highlights": ["先逛舊城區"]})  # older journals stored them
    assert "行程重點" not in page and "先逛舊城區" not in page


def test_journal_page_does_not_label_the_ai_diary():
    from planner.journal import render_journal_html
    journal = make(diary={"title": "冬日", "intro": "好冷", "entries": {}, "outro": "晚安",
                          "generated_by": "Claude（範例日記，可以直接修改）"})
    assert "AI 生成" not in render_journal_html(journal)


def test_phone_shows_one_page_at_a_time():
    page = render_journal_html(make())
    assert "vw < CP_SINGLE" in page and 'classList.toggle("single"' in page
    assert "@media screen {\n    .single" in page  # printing keeps the two-page layout


def test_atlas_search_covers_city_names_country_and_diary():
    journal = {**make(), "diary": {"title": "老城散步", "intro": "今天很冷", "entries": {"residenz": "金色房間"}, "outro": "晚安"}}
    trip = collect([journal])[0][0]
    assert (trip["city_zh"], trip["city_en"], trip["country"]) == ("慕尼黑", "MUNICH", "德國")
    assert trip["notes"] == "今天很冷 金色房間 晚安"
    assert collect([make()])[0][0]["notes"] == ""
    page = render_atlas_html([journal])
    assert 'id="searchBtn"' in page and 'id="query"' in page
