"""程式微調：純程式，不呼叫 Claude"""

import copy

from planner.agent import plan_trip
from planner.data import city_data, load_places, load_transport, to_minutes
from planner.llm import LLMError
from planner.plan_page import load_plan, save_plan, tune_plan
from planner.tune import daylight, tune_itinerary
from planner.validator import validate
from tests.test_agent import FakeLLM, PREF_OK
from tests.test_validator import BASE_REQUEST, VALID_ITINERARY

PLACES = load_places()
TRANSPORT = load_transport()


def changed(**times):
    """VALID_ITINERARY with other times, keyed by place id or meal"""
    it = copy.deepcopy(VALID_ITINERARY)
    for s in it["stops"]:
        key = s.get("place_id") or s["meal"]
        if key in times:
            s["start"], s["end"] = times[key]
    return it


def without(*keys):
    return {**VALID_ITINERARY, "stops": [s for s in copy.deepcopy(VALID_ITINERARY["stops"])
                                         if (s.get("place_id") or s["meal"]) not in keys]}


def tune(itinerary, **request):
    request = {**BASE_REQUEST, **request}
    tuned, changes = tune_itinerary(itinerary, request, PLACES, TRANSPORT)
    return tuned, changes, validate(tuned, request, PLACES, TRANSPORT)


def order(itinerary):
    return [s.get("place_id") or s["meal"] for s in itinerary["stops"]]


def test_good_plan_is_left_alone():
    tuned, changes, _ = tune(VALID_ITINERARY)
    assert tuned is VALID_ITINERARY and changes == []


def test_small_clash_is_fixed_without_changing_the_order():
    broken = changed(alte_pinakothek=("13:05", "15:15"))
    assert not validate(broken, BASE_REQUEST, PLACES, TRANSPORT)["ok"]
    tuned, changes, check = tune(broken)
    assert check["ok"] and not check["warnings"] and changes == ["調整各站時間"]
    assert order(tuned) == order(broken)


def test_input_is_not_modified():
    broken = changed(alte_pinakothek=("13:05", "15:15"))
    before = copy.deepcopy(broken)
    tune(broken)
    assert broken == before


def test_long_afternoon_gap_is_closed():
    it = without("englischer_garten")
    assert any(w["code"] == "long_gap" for w in validate(it, BASE_REQUEST, PLACES, TRANSPORT)["warnings"])
    _, changes, check = tune(it)
    assert changes and check["ok"] and not check["warnings"]


def test_adds_a_place_only_within_the_pace_budget_and_interests():
    it = without("residenz", "alte_pinakothek", "englischer_garten")
    tuned, changes, check = tune(it, avoid=["bmw_museum"])
    added = set(order(tuned)) - set(order(it))
    assert added and check["ok"]
    assert 1 + len(added) <= 4 and "bmw_museum" not in added
    assert all(set(PLACES[p]["categories"]) & set(BASE_REQUEST["interests"]) for p in added)
    poor = validate(it, BASE_REQUEST, PLACES, TRANSPORT)["cost"]["total"]
    _, _, check = tune(it, budget=poor)
    assert check["cost"]["total"] <= poor


def test_pace_limit_is_never_exceeded():
    it = without("alte_pinakothek", "englischer_garten")
    tuned, _, _ = tune(it, pace="relaxed")
    assert sum(s["type"] == "place" for s in tuned["stops"]) <= 3


def test_short_visit_gets_more_time():
    tuned, _, check = tune(changed(alte_pinakothek=("13:30", "13:40")))
    assert check["ok"] and not check["warnings"]
    stop = next(s for s in tuned["stops"] if s.get("place_id") == "alte_pinakothek")
    assert to_minutes(stop["end"]) - to_minutes(stop["start"]) >= PLACES["alte_pinakothek"]["duration_min"] / 2


def test_unknown_places_are_left_for_claude():
    it = copy.deepcopy(VALID_ITINERARY)
    it["stops"][1]["place_id"] = "not_a_place"
    assert tune_itinerary(it, BASE_REQUEST, PLACES, TRANSPORT) == (it, [])


def test_stale_highlights_are_replaced():
    it = {**without("englischer_garten"), "highlights": ["王宮很壯觀", "下午留白可以散步"]}
    tuned, _, _ = tune(it)
    assert "王宮很壯觀" in tuned["highlights"] and "下午留白可以散步" not in tuned["highlights"]


def test_daylight_matches_known_times():
    rise, sunset = daylight(48.137, 11.575, "2027-01-12", "Europe/Berlin")  # Munich, about 08:00 and 16:42
    assert abs(rise - 480) <= 5 and abs(sunset - 1002) <= 5
    assert daylight(69.65, 18.96, "2026-12-21", "Europe/Oslo") is None  # Tromsø, polar night


def test_outdoor_places_are_not_moved_into_the_dark():
    request = {"city": "vik", "date": "2027-02-08", "start_time": "08:00", "end_time": "21:00", "budget": 99999,
               "interests": ["nature"], "pace": "normal", "must_visit": [], "avoid": []}
    places, transport = city_data(request)
    it = {"stops": [{"type": "place", "place_id": "reynisfjara", "start": "09:30", "end": "10:30"},
                    {"type": "meal", "meal": "lunch", "start": "12:00", "end": "13:00"},
                    {"type": "meal", "meal": "dinner", "start": "18:30", "end": "19:30"}]}
    tuned, changes = tune_itinerary(it, request, places, transport)
    assert changes
    for s in tuned["stops"]:
        place = places.get(s.get("place_id"))
        if place and not place["indoor"]:
            sunset = daylight(place["lat"], place["lng"], request["date"], "Atlantic/Reykjavik")[1]
            assert to_minutes(s["end"]) <= sunset


def test_small_clash_does_not_cost_a_revision():
    fake = FakeLLM([changed(alte_pinakothek=("13:05", "15:15"))], [PREF_OK])
    result = plan_trip(BASE_REQUEST, PLACES, TRANSPORT, llm=fake)
    assert result["status"] == "ok" and result["revisions"] == 0 and result["llm_calls"] == 2
    assert result["tuned"] == ["調整各站時間"]
    first = next(s for s in result["steps"] if s["step"] == "validate")
    assert not first["output"]["ok"]  # the experiment still sees what Claude's draft got wrong


def test_a_visit_that_stays_too_short_is_revised_once(monkeypatch):
    monkeypatch.setattr("planner.agent.tune_itinerary", lambda it, *a: (it, []))
    short = changed(alte_pinakothek=("13:30", "13:40"))
    shorter = changed(alte_pinakothek=("13:30", "13:45"))
    fake = FakeLLM([short, VALID_ITINERARY], [PREF_OK, PREF_OK])
    result = plan_trip(BASE_REQUEST, PLACES, TRANSPORT, llm=fake)
    assert result["status"] == "ok" and result["revisions"] == 1
    assert "只停留 10 分鐘" in next(s for s in result["steps"] if s["step"] == "revise_1")["user"]
    assert not any(w["code"] == "short_stay" for w in result["validation"]["warnings"])

    result = plan_trip(BASE_REQUEST, PLACES, TRANSPORT, llm=FakeLLM([short, shorter], [PREF_OK, PREF_OK]))
    assert result["status"] == "ok" and result["revisions"] == 1 and result["stop_reason"] == "passed"

    result = plan_trip(BASE_REQUEST, PLACES, TRANSPORT, llm=FakeLLM([short, LLMError("逾時")], [PREF_OK]))
    assert result["status"] == "ok" and result["stop_reason"] == "passed" and result["llm_error"] is None


def test_saved_plan_is_tuned_unless_the_user_changed_it(tmp_path):
    it = without("englischer_garten")
    save_plan(tmp_path, "a", BASE_REQUEST, {"itinerary": it})
    record, error = tune_plan(tmp_path, "a")
    assert error is None and record["tuned"] and record["itinerary"] != it
    assert tune_plan(tmp_path, "a")[0] is None  # nothing left to do
    save_plan(tmp_path, "b", BASE_REQUEST, {"itinerary": it, "decided": ["保留"]})
    assert tune_plan(tmp_path, "b")[0] is None and load_plan(tmp_path, "b")["itinerary"] == it


def test_tuning_clears_solved_clashes_but_keeps_preference_issues(tmp_path):
    broken = changed(alte_pinakothek=("13:05", "15:15"))
    issue = {"rule": "interests", "message": "englischer_garten（15:35 到 16:30）不符合興趣"}
    save_plan(tmp_path, "a", BASE_REQUEST, {"itinerary": broken, "unresolved": ["時間衝突"], "pref_issues": [issue]})
    record, _ = tune_plan(tmp_path, "a")
    assert "unresolved" not in record and record["status"] == "unresolved"
    assert record["pref_issues"] == [{"rule": "interests", "message": "englischer_garten不符合興趣"}]
    save_plan(tmp_path, "b", BASE_REQUEST, {"itinerary": broken, "unresolved": ["時間衝突"], "pref_issues": []})
    assert tune_plan(tmp_path, "b")[0]["status"] == "ok"
