"""換景點、雨天備案、行事曆、排程進度、表單休館提醒、資料待確認標記"""

import copy
import json
import re
from pathlib import Path

from planner.agent import step_progress
from planner.data import city_data, to_minutes
from planner.decisions import apply_choices
from planner.ics import to_ics
from planner.plan_page import decide, load_plan, opening_days, rain_swap, render_plan_page, revalidate, save_plan
from planner.render import google_maps_url, render_html
from planner.swaps import fit_swap, rain_plan, swap_options
from planner.validator import validate

ROOT = Path(__file__).resolve().parent.parent
BARCELONA = json.loads((ROOT / "journals" / "plans" / "2027-01-26-barcelona.json").read_text(encoding="utf-8"))
REQUEST = BARCELONA["request"]
PLACES, TRANSPORT = city_data(REQUEST)


def saved_plan(tmp_path, record=BARCELONA):
    record = copy.deepcopy(record)
    save_plan(tmp_path, record["id"], record["request"], record, title=record["title"])
    return record["id"]


def no_replan(*_):
    raise AssertionError("swapping must not call Claude")


# swaps

def test_swap_options_only_offer_swaps_that_fit_and_name_the_budget():
    olds = ["la_boqueria", "parc_ciutadella"]
    options = swap_options(BARCELONA["itinerary"], REQUEST, PLACES, TRANSPORT, olds)
    assert 0 < len(options) <= 4
    assert {old for old, _, _ in options} == set(olds)  # both places get a turn
    for old, new, budget in options:
        assert set(PLACES[new]["categories"]) & set(REQUEST["interests"])
        swapped = fit_swap(BARCELONA["itinerary"], old, new, REQUEST, PLACES, TRANSPORT)
        result = validate(swapped, {**REQUEST, "budget": budget}, PLACES, TRANSPORT)
        assert result["ok"], result["errors"]


def test_fit_swap_moves_start_for_travel_and_refuses_too_short_slots():
    itinerary = {"date": REQUEST["date"], "stops": [
        {"type": "place", "place_id": "santa_maria_del_mar", "start": "10:00", "end": "10:45"},
        {"type": "place", "place_id": "parc_ciutadella", "start": "10:57", "end": "12:00"},
    ]}
    swapped = fit_swap(itinerary, "parc_ciutadella", "casa_batllo", REQUEST, PLACES, TRANSPORT)
    stop = swapped["stops"][1]
    assert stop["place_id"] == "casa_batllo" and to_minutes(stop["start"]) >= to_minutes("10:57")
    errors = validate(swapped, {**REQUEST, "budget": 999}, PLACES, TRANSPORT)["errors"]
    assert not [e for e in errors if e["stop_index"] == 1], errors  # only the missing meals are left
    short = {"date": REQUEST["date"], "stops": [{**itinerary["stops"][1], "end": "11:10"}]}
    assert fit_swap(short, "parc_ciutadella", "mnac", REQUEST, PLACES, TRANSPORT) is None


def test_meal_at_swapped_place_loses_its_place():
    swapped = fit_swap(BARCELONA["itinerary"], "la_boqueria", "museu_picasso", REQUEST, PLACES, TRANSPORT)
    lunch = next(s for s in swapped["stops"] if s.get("meal") == "lunch")
    assert "place_id" not in lunch


def test_interest_decision_lists_swaps_and_apply_choices_checks_them():
    decisions = revalidate(REQUEST, BARCELONA, PLACES, TRANSPORT)["decisions"]
    (pref,) = [d for d in decisions if d["id"] == "pref:interests"]
    swaps = [o for o in pref["options"] if o.get("swap")]
    assert swaps and all("換成" in o["label"] for o in swaps)
    first = swaps[0]
    chosen, error = apply_choices(REQUEST, decisions, {"pref:interests": {"option": first["id"]}})
    assert error is None and chosen["swaps"] == [first["swap"]] and not chosen["replan"]
    assert chosen["request"]["budget"] == first.get("set", {}).get("budget", REQUEST["budget"])


def test_apply_choices_rejects_swap_with_replan_or_the_same_place_twice():
    swap_a = {"id": "a", "options": [{"id": "s", "label": "換", "replan": False, "accept": False, "swap": ["x", "y"]}]}
    swap_b = {"id": "b", "options": [{"id": "s", "label": "換", "replan": False, "accept": False, "swap": ["x", "z"]}]}
    retry = {"id": "c", "options": [{"id": "r", "label": "再排", "replan": True, "accept": False}]}
    pick = {"a": {"option": "s"}, "b": {"option": "s"}, "c": {"option": "r"}}
    assert apply_choices(REQUEST, [swap_a, swap_b], pick)[1]
    assert apply_choices(REQUEST, [swap_a, retry], pick)[1]


def test_decide_swap_updates_the_plan_without_claude(tmp_path):
    plan_id = saved_plan(tmp_path)
    decisions = revalidate(REQUEST, BARCELONA, PLACES, TRANSPORT)["decisions"]
    option = next(o for o in decisions[0]["options"] if o.get("swap") == ["parc_ciutadella", "museu_picasso"])
    record, error = decide(tmp_path, plan_id, {"pref:interests": {"option": option["id"]}}, no_replan)
    assert error is None
    planned = [s.get("place_id") for s in record["itinerary"]["stops"] if s["type"] == "place"]
    assert "museu_picasso" in planned and "parc_ciutadella" not in planned
    assert record["status"] == "ok" and record["swapped"] and record["request"]["budget"] == 179
    assert not any("城堡公園" in h for h in record["itinerary"].get("highlights", []))
    page = (tmp_path / "plans" / f"{plan_id}.html").read_text(encoding="utf-8")
    assert "照你的決定排好" in page and "全部檢查通過" not in page


# rain

def test_rain_plan_swaps_outdoor_places_and_keeps_must_visit():
    rain = rain_plan(BARCELONA["itinerary"], REQUEST, PLACES, TRANSPORT)
    assert rain["swaps"] == [("parc_ciutadella", "museu_picasso")]
    assert PLACES["museu_picasso"]["indoor"] and rain["budget"] == 179
    must = {**REQUEST, "must_visit": ["sagrada_familia", "parc_ciutadella"]}
    rain = rain_plan(BARCELONA["itinerary"], must, PLACES, TRANSPORT)
    assert rain["swaps"] == [] and rain["kept"] == [("parc_ciutadella", "一定要去")]


def test_rain_swap_saves_the_indoor_plan(tmp_path):
    plan_id = saved_plan(tmp_path)
    record, error = rain_swap(tmp_path, plan_id)
    assert error is None
    assert all(PLACES[s["place_id"]]["indoor"] for s in record["itinerary"]["stops"] if s["type"] == "place")
    assert record["decided"][-1].startswith("下雨改室內：城堡公園換成畢卡索美術館")
    assert record["request"]["budget"] == 179
    assert rain_swap(tmp_path, plan_id)[1]  # nothing left to swap
    assert rain_swap(tmp_path, "missing")[1]


def test_itinerary_page_shows_rain_section_only_with_outdoor_places():
    page = render_html(revalidate(REQUEST, BARCELONA, PLACES, TRANSPORT), REQUEST, PLACES, transport=TRANSPORT)
    assert "下雨的話" in page and "城堡公園 換成 畢卡索美術館" in page and "rainBtn" not in page
    page = render_html(revalidate(REQUEST, BARCELONA, PLACES, TRANSPORT), REQUEST, PLACES, transport=TRANSPORT, plan_id="p")
    assert 'id="rainBtn"' in page
    indoor = {**BARCELONA["itinerary"], "stops": [s for s in BARCELONA["itinerary"]["stops"] if s.get("place_id") != "parc_ciutadella"]}
    page = render_html(revalidate(REQUEST, {"itinerary": indoor}, PLACES, TRANSPORT), REQUEST, PLACES, transport=TRANSPORT)
    assert "下雨的話" not in page


# calendar

def test_ics_has_one_event_per_stop_in_the_city_time_zone():
    city = {"name_local": "Barcelona"}
    ics = to_ics(BARCELONA["itinerary"], REQUEST, PLACES, lambda p: google_maps_url(p, city))
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert ics.count("BEGIN:VEVENT") == len(BARCELONA["itinerary"]["stops"])
    assert "DTSTART;TZID=Europe/Madrid:20270126T090000" in ics
    assert all(len(line.encode("utf-8")) <= 75 for line in ics.split("\r\n"))
    unfolded = ics.replace("\r\n ", "")
    assert "SUMMARY:聖家堂" in unfolded and "門票 26 €" in unfolded
    assert re.search(r"LOCATION:[^\r]*Sagrada Família\\, Barcelona", unfolded)


def test_itinerary_page_links_the_calendar_file():
    page = render_html(revalidate(REQUEST, BARCELONA, PLACES, TRANSPORT), REQUEST, PLACES, transport=TRANSPORT)
    assert 'download="journey-atlas-2027-01-26-barcelona.ics"' in page and "data:text/calendar" in page


# progress

def test_step_progress_says_what_comes_next():
    assert step_progress({"step": "plan"}) == "程式檢查草稿中"
    assert "2 個問題" in step_progress({"step": "validate", "output": {"errors": [{}, {}]}})
    assert "偏好" in step_progress({"step": "validate", "output": {"errors": []}})
    assert "1 個問題" in step_progress({"step": "check_preference", "output": {"results": [{"pass": False}, {"pass": True}]}})
    assert "第 2 次" in step_progress({"step": "revise_2"})


def test_pages_poll_progress_while_waiting():
    assert "apiPostWatched" in render_plan_page([])
    page = render_html(revalidate(REQUEST, BARCELONA, PLACES, TRANSPORT), REQUEST, PLACES, transport=TRANSPORT, plan_id="p")
    assert "apiPostWatched" in page and "api/progress" in page


# closed must-visit warning on the form

def test_opening_days_match_the_data():
    days = opening_days([{"id": "london"}, {"id": "barcelona"}])
    assert "sun" not in days["london"]["st_pauls"]["days"]
    assert "2027-01-12" in days["barcelona"]["la_pedrera"]["closed"]
    page = render_plan_page([])
    assert 'id="closedHint"' in page and "OPEN_DAYS" in page


# unverified data

def test_unverified_prices_and_fares_are_marked():
    munich = {"city": "munich", "date": "2027-01-12", "start_time": "08:00", "end_time": "21:00", "budget": 180,
              "breakfast_budget": 10, "lunch_budget": 15, "dinner_budget": 25, "accommodation": 90}
    places, transport = city_data(munich)
    itinerary = {"date": "2027-01-12", "stops": [{"type": "place", "place_id": "alter_peter", "start": "10:00", "end": "10:45"}]}
    page = render_html(revalidate(munich, {"itinerary": itinerary}, places, transport), munich, places, transport=transport)
    assert "資料待確認" in page
    london = {**munich, "city": "london"}
    places, transport = city_data(london)
    itinerary = {"date": "2027-01-12", "stops": [{"type": "place", "place_id": "british_museum", "start": "10:00", "end": "11:00"}]}
    page = render_html(revalidate(london, {"itinerary": itinerary}, places, transport), london, places, transport=transport)
    assert page.count("資料待確認") == 1  # only the London day cap, every London place is verified


def test_saved_plan_round_trip_keeps_swapped(tmp_path):
    plan_id = saved_plan(tmp_path, {**BARCELONA, "swapped": True})
    assert load_plan(tmp_path, plan_id)["swapped"] is True
