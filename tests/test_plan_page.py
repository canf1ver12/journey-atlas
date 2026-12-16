import copy
import json
import re

from planner.atlas import render_atlas_html
from planner.data import load_places, load_transport
from planner.plan_page import DEFAULT_REQUEST, find_plan, list_plans, parse_request, render_plan_page, rerender_plan, save_plan
from planner.render import render_html
from tests.test_journal import make
from tests.test_validator import BASE_REQUEST, VALID_ITINERARY

PLACES = load_places()
TRANSPORT = load_transport()
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def form(**overrides):
    return {**copy.deepcopy(DEFAULT_REQUEST), **overrides}


def test_parse_request_accepts_valid_form():
    req, err = parse_request(form(interests=["museum"], must_visit=["residenz"], budget_eur="200"), PLACES)
    assert err is None
    assert req["interests"] == ["museum"] and req["must_visit"] == ["residenz"]
    assert req["budget_eur"] == 200


def test_parse_request_rejects_bad_input():
    bad = [
        form(date="2027/01/12"),
        form(start_time="25:00"),
        form(start_time="21:00", end_time="08:00"),
        form(budget_eur=-5),
        form(budget_eur="abc"),
        form(pace="fast"),
        form(must_visit=["not_a_place"]),
        "not a dict",
    ]
    for f in bad:
        req, err = parse_request(f, PLACES)
        assert req is None and err, f


def test_save_and_list_plans_round_trip(tmp_path):
    saved = {"itinerary": copy.deepcopy(VALID_ITINERARY), "conflicts": [], "revisions": 1, "llm_calls": 3}
    href = save_plan(tmp_path, "2027-01-12-test", BASE_REQUEST, saved, PLACES, TRANSPORT, title="測試行程")
    assert href == "plans/2027-01-12-test.html"
    assert (tmp_path / "plans" / "2027-01-12-test.json").exists()
    page = (tmp_path / "plans" / "2027-01-12-test.html").read_text(encoding="utf-8")
    assert 'href="../index.html"' in page
    plans = list_plans(tmp_path)
    assert plans == [{"href": href, "date": "2027-01-12", "title": "測試行程", "ok": True}]


def test_plan_page_has_form_and_trip_links():
    plans = [{"href": "plans/a.html", "date": "2027-01-12", "title": "<b>行程</b>", "ok": False}]
    page = render_plan_page(PLACES, plans)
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


def test_journal_links_to_the_plan_with_the_same_stops(tmp_path):
    saved = {"itinerary": copy.deepcopy(VALID_ITINERARY)}
    next(s for s in saved["itinerary"]["stops"] if s["type"] == "meal")["place_id"] = "marienplatz"  # Claude sometimes adds this
    journal = make(journal_id="2027-01-12-request-basic")
    assert find_plan(tmp_path, journal) is None

    other = copy.deepcopy(saved)
    other["itinerary"]["stops"].pop()
    save_plan(tmp_path, "2027-01-12-a-other", BASE_REQUEST, other, PLACES, TRANSPORT)
    assert find_plan(tmp_path, journal) is None

    href = save_plan(tmp_path, "2027-01-12-basic", BASE_REQUEST, saved, PLACES, TRANSPORT)
    assert find_plan(tmp_path, journal) == href
    assert find_plan(tmp_path, {**journal, "date": "2027-01-13"}) is None

    save_plan(tmp_path, journal["id"], BASE_REQUEST, saved, PLACES, TRANSPORT)
    assert find_plan(tmp_path, journal) == f"plans/{journal['id']}.html"

    page = (tmp_path / href).read_text(encoding="utf-8")
    for item in journal["items"]:  # every link target exists on the plan page
        assert f'id="stop-{item.get("id") or item.get("meal")}"' in page


def test_plan_page_links_back_to_its_journal(tmp_path):
    saved = {"itinerary": copy.deepcopy(VALID_ITINERARY)}
    href = save_plan(tmp_path, "2027-01-12-basic", BASE_REQUEST, saved, PLACES, TRANSPORT)
    assert "回到手帳" not in (tmp_path / href).read_text(encoding="utf-8")

    journal = make(journal_id="2027-01-12-request-basic")
    (tmp_path / f"{journal['id']}.json").write_text(json.dumps(journal), encoding="utf-8")
    assert rerender_plan(tmp_path, href, PLACES, TRANSPORT) == href
    assert 'href="../2027-01-12-request-basic.html">回到手帳' in (tmp_path / href).read_text(encoding="utf-8")
