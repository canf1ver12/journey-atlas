import copy
import json
import re

from planner.atlas import render_atlas_html
from planner.data import load_places, load_transport
from planner.plan_page import default_request, find_plan, list_plans, parse_request, render_plan_page, rerender_plan, save_plan
from planner.render import render_html
from tests.test_journal import make
from tests.test_validator import BASE_REQUEST, VALID_ITINERARY

PLACES = load_places()
TRANSPORT = load_transport()
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def form(**overrides):
    return {**copy.deepcopy(default_request()), **overrides}


def test_parse_request_accepts_valid_form():
    req, err = parse_request(form(interests=["museum"], must_visit=["residenz"], budget="200"))
    assert err is None
    assert req["interests"] == ["museum"] and req["must_visit"] == ["residenz"]
    assert req["budget"] == 200


def test_parse_request_rejects_bad_input():
    bad = [
        form(date="2027/01/12"),
        form(start_time="25:00"),
        form(start_time="21:00", end_time="08:00"),
        form(budget=-5),
        form(budget="abc"),
        form(pace="fast"),
        form(must_visit=["not_a_place"]),
        "not a dict",
    ]
    for f in bad:
        req, err = parse_request(f)
        assert req is None and err, f


def test_parse_request_only_takes_dates_the_data_covers():
    def ok(city, date):
        return parse_request({**copy.deepcopy(default_request(city)), "date": date})[1] is None

    assert ok("munich", "2026-12-01") and ok("munich", "2027-03-31")
    assert not ok("munich", "2026-11-30") and not ok("munich", "2027-04-01")
    assert not ok("munich", "20270112")
    assert ok("london", "2026-12-25") and not ok("munich", "2026-12-25")  # only London lists Christmas closures
    assert ok("munich", "2027-01-01") and not ok("prague", "2027-01-01")


def test_plan_page_limits_the_date_field():
    page = render_plan_page([])
    assert 'min="2026-12-01" max="2027-03-31"' in page
    holidays = json.loads(re.search(r"UNCHECKED_HOLIDAYS = (.*?);", page).group(1))
    assert "2026-12-25" in holidays["prague"] and "2026-12-25" not in holidays["london"]


def test_replan_refuses_dates_outside_the_data(tmp_path):
    from planner.plan_page import replan_plan
    old = {**BASE_REQUEST, "date": "2027-07-13"}
    save_plan(tmp_path, "p1", old, {"itinerary": {**copy.deepcopy(VALID_ITINERARY), "date": "2027-07-13"}})
    record, err = replan_plan(tmp_path, "p1", None)  # Claude is never asked
    assert record is None and "冬季" in err


def test_save_and_list_plans_round_trip(tmp_path):
    saved = {"itinerary": copy.deepcopy(VALID_ITINERARY), "conflicts": [], "revisions": 1, "llm_calls": 3}
    href = save_plan(tmp_path, "2027-01-12-test", BASE_REQUEST, saved, title="測試行程")
    assert href == "plans/2027-01-12-test.html"
    assert (tmp_path / "plans" / "2027-01-12-test.json").exists()
    page = (tmp_path / "plans" / "2027-01-12-test.html").read_text(encoding="utf-8")
    assert 'href="../index.html"' in page
    plans = list_plans(tmp_path)
    assert plans == [{"href": href, "date": "2027-01-12", "city": "慕尼黑", "title": "測試行程", "ok": True}]


def test_plan_page_has_form_and_trip_links():
    plans = [{"href": "plans/a.html", "date": "2027-01-12", "city": "慕尼黑", "title": "<b>行程</b>", "ok": False}]
    page = render_plan_page(plans)
    assert "<form" in page and "api/plan" in page
    assert 'href="plans/a.html"' in page and "<b>行程</b>" not in page
    assert not EMOJI.search(page)


def test_itinerary_page_nav_only_with_home(tmp_path):
    saved = {"itinerary": copy.deepcopy(VALID_ITINERARY)}
    from planner.plan_page import revalidate
    result = revalidate(BASE_REQUEST, saved, PLACES, TRANSPORT)
    assert "回到地球" not in render_html(result, BASE_REQUEST, PLACES)
    page = render_html(result, BASE_REQUEST, PLACES, home="../")
    assert "回到地球" in page and "規劃行程" in page
    assert not EMOJI.search(page)


def test_atlas_has_app_buttons():
    page = render_atlas_html([make()])
    assert "進入手帳" in page and "規劃行程" in page and "plan.html" in page


def test_back_to_globe_shows_every_trip_again():
    # a timeline pick hides later trips; the globe button has to bring them back
    page = render_atlas_html([make()])
    button = page[page.index('getElementById("globeBtn").onclick'):]
    assert "showAll();" in button[:button.index("};")]
    assert "var showAll = () =>" in page


def test_journal_links_to_the_plan_with_the_same_stops(tmp_path):
    saved = {"itinerary": copy.deepcopy(VALID_ITINERARY)}
    next(s for s in saved["itinerary"]["stops"] if s["type"] == "meal")["place_id"] = "marienplatz"  # Claude sometimes adds this
    journal = make(journal_id="2027-01-12-request-basic")
    assert find_plan(tmp_path, journal) is None

    other = copy.deepcopy(saved)
    other["itinerary"]["stops"].pop()
    save_plan(tmp_path, "2027-01-12-a-other", BASE_REQUEST, other)
    assert find_plan(tmp_path, journal) is None

    href = save_plan(tmp_path, "2027-01-12-basic", BASE_REQUEST, saved)
    assert find_plan(tmp_path, journal) == href
    assert find_plan(tmp_path, {**journal, "date": "2027-01-13"}) is None

    save_plan(tmp_path, journal["id"], BASE_REQUEST, saved)
    assert find_plan(tmp_path, journal) == f"plans/{journal['id']}.html"

    page = (tmp_path / href).read_text(encoding="utf-8")
    for item in journal["items"]:  # every link target exists on the plan page
        assert f'id="stop-{item.get("id") or item.get("meal")}"' in page


def test_plan_page_links_back_to_its_journal(tmp_path):
    saved = {"itinerary": copy.deepcopy(VALID_ITINERARY)}
    href = save_plan(tmp_path, "2027-01-12-basic", BASE_REQUEST, saved)
    assert "回到手帳" not in (tmp_path / href).read_text(encoding="utf-8")

    journal = make(journal_id="2027-01-12-request-basic")
    (tmp_path / f"{journal['id']}.json").write_text(json.dumps(journal), encoding="utf-8")
    assert rerender_plan(tmp_path, href) == href
    assert 'href="../2027-01-12-request-basic.html">回到手帳' in (tmp_path / href).read_text(encoding="utf-8")


def _saved_with_highlights():
    it = {**copy.deepcopy(VALID_ITINERARY), "highlights": ["先逛舊城區", "下午去英國花園"]}
    return {"itinerary": it, "conflicts": [], "unresolved": ["步調太緊"],
            "pref_issues": [{"rule": "pace", "message": "步調太緊"}], "revisions": 1, "llm_calls": 3}


def test_parse_stops_sorts_and_rejects_bad_input():
    from planner.plan_page import parse_stops
    stops = [{"type": "place", "place_id": "residenz", "start": "10:00", "end": "11:00", "extra": "x"},
             {"type": "meal", "meal": "breakfast", "start": "08:00", "end": "08:30"}]
    clean, err = parse_stops(stops, PLACES)
    assert err is None
    assert [s.get("meal") or s.get("place_id") for s in clean] == ["breakfast", "residenz"]
    assert "extra" not in clean[1]

    bad = [
        [],
        "not a list",
        [{"type": "place", "place_id": "not_a_place", "start": "10:00", "end": "11:00"}],
        [{"type": "meal", "meal": "brunch", "start": "10:00", "end": "11:00"}],
        [{"type": "place", "place_id": "residenz", "start": "11:00", "end": "10:00"}],
        [{"type": "place", "place_id": "residenz", "start": "9:00", "end": "10:00"}],
        [{"type": "place", "place_id": "residenz", "start": "09:00", "end": "10:00"}] * 21,
    ]
    for stops in bad:
        clean, err = parse_stops(stops, PLACES)
        assert clean is None and err, stops


def test_edit_plan_updates_the_same_plan(tmp_path):
    from planner.plan_page import edit_plan, load_plan
    save_plan(tmp_path, "p1", BASE_REQUEST, _saved_with_highlights(), title="我的行程")
    stops = [s for s in VALID_ITINERARY["stops"] if s.get("place_id") != "englischer_garten"]

    record, err = edit_plan(tmp_path, "p1", stops)
    assert err is None
    assert record == load_plan(tmp_path, "p1")
    assert record["title"] == "我的行程"
    assert "englischer_garten" not in [s.get("place_id") for s in record["itinerary"]["stops"]]
    assert "highlights" not in record["itinerary"]  # Claude's reasons were about the old order
    assert record["pref_issues"] == [] and "unresolved" not in record
    assert record["edited"] and record["status"] == "ok"
    page = (tmp_path / "plans" / "p1.html").read_text(encoding="utf-8")
    assert "照你的修改排好" in page and 'id="stop-englischer_garten"' not in page
    assert "行程重點" not in page

    record, _ = edit_plan(tmp_path, "p1", stops)
    assert record["decided"].count("手動修改行程") == 1


def test_edit_plan_still_reports_hard_errors(tmp_path):
    from planner.plan_page import edit_plan
    save_plan(tmp_path, "p1", BASE_REQUEST, {"itinerary": copy.deepcopy(VALID_ITINERARY)})
    stops = [s for s in VALID_ITINERARY["stops"] if s.get("meal") != "lunch"]
    record, err = edit_plan(tmp_path, "p1", stops)
    assert err is None and record["status"] == "unresolved"

    assert edit_plan(tmp_path, "missing", stops) == (None, "找不到這份行程")
    record, err = edit_plan(tmp_path, "p1", [])
    assert record is None and err


def test_replan_plan_asks_claude_with_the_same_request(tmp_path):
    from planner.plan_page import edit_plan, replan_plan
    saved = {**_saved_with_highlights(), "accepted": ["pref:pace"]}
    save_plan(tmp_path, "p1", BASE_REQUEST, saved, title="我的行程")
    edit_plan(tmp_path, "p1", VALID_ITINERARY["stops"][:-1])

    calls = []

    def fake_replan(request, rules):
        calls.append((request, rules))
        return {"itinerary": copy.deepcopy(VALID_ITINERARY), "conflicts": [], "unresolved": [],
                "revisions": 0, "llm_calls": 2, "preference": {"issues": []}}

    record, err = replan_plan(tmp_path, "p1", fake_replan)
    assert err is None
    assert calls == [(BASE_REQUEST, ["pace"])]
    assert record["title"] == "我的行程" and record["status"] == "ok"
    assert not record.get("edited") and record["accepted"] == ["pref:pace"]
    assert "請 Claude 重新排一次" in record["decided"]
    assert replan_plan(tmp_path, "missing", fake_replan) == (None, "找不到這份行程")


def test_only_saved_plans_have_edit_tools(tmp_path):
    from planner.plan_page import revalidate
    result = revalidate(BASE_REQUEST, {"itinerary": copy.deepcopy(VALID_ITINERARY)}, PLACES, TRANSPORT)
    assert "editForm" not in render_html(result, BASE_REQUEST, PLACES, home="../")
    page = render_html(result, BASE_REQUEST, PLACES, home="../", plan_id="p1")
    assert "修改行程" in page and "重新排" in page and "api/" in page
    assert '"place:residenz"' in page and '"meal:lunch"' in page
    assert not EMOJI.search(page)
