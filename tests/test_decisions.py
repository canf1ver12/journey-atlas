"""需要使用者決定的選項，全部用程式產生，不會呼叫 Claude"""

import copy

import pytest

from planner.data import load_places, load_transport
from planner.decisions import apply_choices, build_decisions
from planner.plan_page import decide, load_plan, save_plan
from planner.validator import validate
from tests.test_agent import PREF_OK, FakeLLM
from tests.test_validator import BASE_REQUEST, VALID_ITINERARY

PLACES = load_places()
TRANSPORT = load_transport()


def decisions_for(request=None, itinerary=VALID_ITINERARY, **saved):
    request = {**BASE_REQUEST, **(request or {})}
    record = {"itinerary": copy.deepcopy(itinerary), "pref_issues": [], **saved}
    return request, build_decisions(request, record, validate(itinerary, request, PLACES, TRANSPORT), PLACES)


def option(decision, oid):
    return next(o for o in decision["options"] if o["id"] == oid)


def test_good_plan_has_nothing_to_decide():
    assert decisions_for()[1] == []


def test_closed_place_offers_open_dates_or_dropping_it():
    itinerary = {**copy.deepcopy(VALID_ITINERARY), "date": "2027-02-09"}
    itinerary["stops"] = [s for s in itinerary["stops"] if s.get("place_id") != "residenz"]
    request, ds = decisions_for({"date": "2027-02-09", "must_visit": ["residenz"]}, itinerary)
    d = next(d for d in ds if d["id"] == "closed:residenz")
    dates = [o["set"]["date"] for o in d["options"] if o.get("set")]
    assert dates and all(x > "2027-02-09" for x in dates)
    for day in dates:  # the offered dates really are open
        assert not [c for c in decisions_for({"date": day, "must_visit": ["residenz"]})[1] if c["id"].startswith("closed")]

    out, error = apply_choices(request, [d], {d["id"]: {"option": d["options"][0]["id"]}})
    assert error is None and out["replan"] and out["request"]["date"] == dates[0]
    out, _ = apply_choices(request, [d], {d["id"]: {"option": "drop"}})
    assert not out["replan"] and out["request"]["must_visit"] == []
    assert request["must_visit"] == ["residenz"]  # input untouched


def test_over_budget_option_is_enough():
    request, ds = decisions_for({"budget": 50})
    d = next(d for d in ds if d["id"] == "hard:over_budget")
    out, _ = apply_choices(request, [d], {d["id"]: {"option": "raise"}})
    assert out["replan"]
    assert decisions_for(out["request"])[1] == []


def test_missing_dinner_extends_the_day():
    itinerary = copy.deepcopy(VALID_ITINERARY)
    itinerary["stops"] = [s for s in itinerary["stops"] if s.get("meal") != "dinner"]
    request, ds = decisions_for({"end_time": "17:00"}, itinerary)
    d = next(d for d in ds if d["id"] == "hard:missing_meal")
    assert option(d, "hours")["set"] == {"end_time": "18:30"}


def test_hard_errors_cannot_be_accepted():
    for overrides in ({"budget": 50}, {"start_time": "10:00"}):
        for d in decisions_for(overrides)[1]:
            assert not any(o["accept"] or not o["replan"] for o in d["options"])


def test_interest_picks_must_be_ticked_and_known():
    issue = [{"rule": "interests", "message": "興趣不符合"}]
    request, ds = decisions_for({"interests": ["market"]}, pref_issues=issue)
    choice = {"option": "widen", "picks": []}
    assert apply_choices(request, ds, {"pref:interests": choice})[1]
    items = [i for i, _ in option(ds[0], "widen")["picks"]["items"]]
    assert "market" not in items
    choice["picks"] = [items[0], "hacked"]
    out, _ = apply_choices(request, ds, {"pref:interests": choice})
    assert out["request"]["interests"] == ["market", items[0]]


@pytest.mark.parametrize("choices", [None, [], {}, {"pref:interests": "accept"}, {"pref:interests": {"option": "nope"}}])
def test_bad_choices_are_rejected(choices):
    request, ds = decisions_for(pref_issues=[{"rule": "interests", "message": "x"}])
    assert apply_choices(request, ds, choices)[1]


def test_two_different_dates_conflict():
    def d(i, day):
        return {"id": i, "messages": [], "options": [{"id": "x", "label": day, "replan": True, "accept": False, "set": {"date": day}}]}
    out, error = apply_choices(BASE_REQUEST, [d("a", "2027-02-10"), d("b", "2027-02-11")], {"a": {"option": "x"}, "b": {"option": "x"}})
    assert out is None and "日期" in error


def test_accepting_does_not_call_claude_and_page_remembers(tmp_path):
    saved = {"itinerary": VALID_ITINERARY, "pref_issues": [{"rule": "interests", "message": "興趣不符合"}]}
    href = save_plan(tmp_path, "p1", BASE_REQUEST, saved)
    assert 'id="decideForm"' in (tmp_path / href).read_text(encoding="utf-8")

    def never(*_):
        raise AssertionError("should not replan")

    record, error = decide(tmp_path, "p1", {"pref:interests": {"option": "accept"}}, never)
    assert error is None and record["status"] == "ok" and record["accepted"] == ["pref:interests"]
    page = (tmp_path / href).read_text(encoding="utf-8")
    assert 'id="decideForm"' not in page and "照你的決定排好" in page and "全部檢查通過" not in page


def test_replanning_updates_the_same_plan(tmp_path):
    from planner.agent import plan_trip
    saved = {"itinerary": VALID_ITINERARY, "pref_issues": [{"rule": "pace", "message": "步調不符合"}]}
    save_plan(tmp_path, "p1", BASE_REQUEST, saved, title="我的行程")
    seen = []

    def replan(request, rules):
        seen.append((request["pace"], rules))
        relaxed = {**VALID_ITINERARY, "stops": [s for s in VALID_ITINERARY["stops"] if s.get("place_id") != "englischer_garten"]}
        return plan_trip(request, PLACES, TRANSPORT, llm=FakeLLM([relaxed], [PREF_OK]), accepted_rules=rules)

    record, error = decide(tmp_path, "p1", {"pref:pace": {"option": "pace-relaxed"}}, replan)
    assert error is None and seen == [("relaxed", [])]
    assert record["status"] == "ok" and record["title"] == "我的行程" and record["request"]["pace"] == "relaxed"
    assert len(list((tmp_path / "plans").glob("*.json"))) == 1


def test_plan_id_cannot_leave_the_folder(tmp_path):
    (tmp_path / "secret.json").write_text("{}")
    (tmp_path / "plans").mkdir()
    assert load_plan(tmp_path, "../secret") is None
    assert load_plan(tmp_path, None) is None


def test_date_options_stay_inside_the_data():
    from planner.decisions import _open_dates
    assert _open_dates(PLACES["residenz"], {**BASE_REQUEST, "date": "2027-03-30"}, PLACES) == ["2027-03-31"]
    assert "2026-12-26" not in _open_dates(PLACES["residenz"], {**BASE_REQUEST, "date": "2026-12-25"}, PLACES)
