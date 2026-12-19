"""實驗情境本身要正確：標有解的真的排得出來、標無解的真的有矛盾，不會呼叫 Claude"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import run_experiment  # noqa: E402
from make_journal import sources  # noqa: E402
from planner.agent import check_countable_preferences, find_conflicts, plan_trip  # noqa: E402
from planner.data import city_data, date_problem, weekday_of  # noqa: E402
from planner.validator import validate  # noqa: E402
from tests.test_agent import PREF_OK, FakeLLM  # noqa: E402

CONFIG = json.loads((ROOT / "experiments" / "scenarios_cities.json").read_text(encoding="utf-8"))
SCENARIOS = {s["id"]: s for s in CONFIG["scenarios"]}

# Hand-made plans proving the feasible scenarios have a solution: (place or meal, start, end)
SOLUTIONS = {
    "l1_tower_low_budget": [
        ("trafalgar_square", "08:00", "08:20"), ("tower_of_london", "09:15", "11:45"), ("lunch", "11:45", "12:45"),
        ("british_museum", "13:30", "16:00"), ("dinner", "17:30", "18:30")],
    "l3_saturday_two_churches": [
        ("westminster_abbey", "11:00", "12:30"), ("lunch", "12:30", "13:30"), ("st_pauls", "14:15", "15:45"),
        ("trafalgar_square", "16:30", "16:50"), ("dinner", "17:30", "18:30")],
    "b1_monday_art": [
        ("sagrada_familia", "09:30", "11:00"), ("park_guell", "11:45", "13:15"), ("lunch", "13:15", "14:15"),
        ("placa_catalunya", "15:15", "15:45"), ("dinner", "17:30", "18:30")],
    "b3_sunday_order": [
        ("mnac", "10:00", "12:00"), ("lunch", "12:00", "13:00"), ("barcelona_cathedral", "14:30", "15:30"),
        ("santa_maria_del_mar", "16:00", "16:45"), ("dinner", "17:30", "18:30")],
}


def request_of(scenario):
    return {**CONFIG["base"], **scenario["request"]}


def itinerary(request, stops):
    return {"date": request["date"], "highlights": ["一", "二"], "stops": [
        {"type": "meal", "meal": s, "start": a, "end": b} if s in ("lunch", "dinner")
        else {"type": "place", "place_id": s, "start": a, "end": b} for s, a, b in stops]}


def test_every_feasible_scenario_has_a_solution_here():
    assert set(SOLUTIONS) == {k for k, s in SCENARIOS.items() if s["expect"] == "feasible"}


@pytest.mark.parametrize("sid", SOLUTIONS)
def test_feasible_scenarios_can_be_solved(sid):
    request = request_of(SCENARIOS[sid])
    places, transport = city_data(request)
    plan = itinerary(request, SOLUTIONS[sid])
    result = validate(plan, request, places, transport)
    assert result["ok"], result["errors"]
    assert find_conflicts(request, places) == []
    assert all(r["pass"] for r in check_countable_preferences(request, plan, places))
    planned = [places[s["place_id"]] for s in plan["stops"] if s["type"] == "place"]
    matching = [p for p in planned if set(p["categories"]) & set(request["interests"])]
    assert len(matching) * 2 > len(planned)  # same standard as the interest checker


@pytest.mark.parametrize("sid", SCENARIOS)
def test_scenarios_are_valid_and_impossible_ones_conflict(sid):
    request = request_of(SCENARIOS[sid])
    places = city_data(request)[0]
    assert date_problem(request, request["date"]) is None
    assert bool(find_conflicts(request, places)) == (SCENARIOS[sid]["expect"] == "impossible")


def test_traps_are_really_in_the_data():
    london, barcelona = city_data({"city": "london"})[0], city_data({"city": "barcelona"})[0]
    assert london["westminster_abbey"]["hours"][weekday_of("2027-01-23")][1] == "13:30"
    assert barcelona["museu_picasso"]["hours"]["mon"] is None and barcelona["mnac"]["hours"]["mon"] is None
    request = request_of(SCENARIOS["b3_sunday_order"])  # cathedral first, museum second does not work
    wrong = itinerary(request, [("barcelona_cathedral", "14:00", "14:30"), ("lunch", "13:00", "14:00"),
                                ("mnac", "14:30", "15:00"), ("dinner", "17:30", "18:30")])
    assert not validate(wrong, request, *city_data(request))["ok"]


def test_rows_carry_their_own_request_and_city(monkeypatch, tmp_path):
    scenario = SCENARIOS["b3_sunday_order"]
    fake = FakeLLM([itinerary(request_of(scenario), SOLUTIONS["b3_sunday_order"])], [PREF_OK])
    monkeypatch.setattr(run_experiment, "plan_trip", lambda *a, **k: plan_trip(*a, llm=fake, **k))
    row = run_experiment.run_one(scenario, CONFIG["base"], 3)
    assert row["final_status"] == "ok" and row["request"]["city"] == "barcelona"
    raw = tmp_path / "raw.json"
    raw.write_text(json.dumps([row], ensure_ascii=False), encoding="utf-8")
    (_, request, _, title), = sources(raw)  # readers do not need to know which scenario file it came from
    assert request["city"] == "barcelona" and title == scenario["title"]
