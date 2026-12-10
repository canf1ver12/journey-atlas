import copy

import pytest

from planner.data import load_places, load_transport, ticket_price
from planner.travel import estimate_leg, transport_cost
from planner.validator import required_meals, validate

PLACES = load_places()
TRANSPORT = load_transport()

# 2027-01-12 是星期二
BASE_REQUEST = {
    "date": "2027-01-12",
    "start_time": "08:00",
    "end_time": "21:00",
    "budget_eur": 180,
    "breakfast_budget_eur": 10,
    "lunch_budget_eur": 15,
    "dinner_budget_eur": 25,
    "accommodation_eur": 90,
    "interests": ["museum", "architecture"],
    "pace": "normal",
    "must_visit": [],
    "avoid": [],
    "start_location": "marienplatz",
}

VALID_ITINERARY = {
    "date": "2027-01-12",
    "stops": [
        {"type": "meal", "meal": "breakfast", "start": "08:00", "end": "08:30"},
        {"type": "place", "place_id": "frauenkirche", "start": "08:40", "end": "09:10"},
        {"type": "place", "place_id": "residenz", "start": "10:00", "end": "12:00"},
        {"type": "meal", "meal": "lunch", "start": "12:15", "end": "13:00"},
        {"type": "place", "place_id": "alte_pinakothek", "start": "13:30", "end": "15:15"},
        {"type": "place", "place_id": "englischer_garten", "start": "15:35", "end": "16:30"},
        {"type": "meal", "meal": "dinner", "start": "18:00", "end": "19:00"},
    ],
}


def run(itinerary=None, **request_changes):
    request = {**BASE_REQUEST, **request_changes}
    itinerary = itinerary or VALID_ITINERARY
    return validate(itinerary, request, PLACES, TRANSPORT)


def codes(result):
    return [e["code"] for e in result["errors"]]


def with_stop(index, **changes):
    """複製合法行程，只改其中一站"""
    it = copy.deepcopy(VALID_ITINERARY)
    it["stops"][index].update(changes)
    return it


# ---------- 合法行程 ----------

def test_valid_itinerary_passes():
    result = run()
    assert result["ok"], result["errors"]
    assert result["cost"]["tickets"] == 19       # 聖母教堂 0 + 王宮 10 + 老繪畫 9 + 英國花園 0
    assert result["cost"]["meals"] == 50
    assert result["cost"]["total"] <= 180


# ---------- 1. 預算 ----------

def test_over_budget():
    result = run(budget_eur=150)
    assert "over_budget" in codes(result)


def test_accommodation_counts_toward_budget():
    result = run(accommodation_eur=200)
    assert "over_budget" in codes(result)


# ---------- 2. 開放時間 ----------

def test_before_open():
    # 王宮博物館冬天 10:00 才開
    result = run(with_stop(2, start="09:30", end="11:30"))
    assert "before_open" in codes(result)


def test_after_last_entry():
    # 王宮博物館最後入場 16:00
    it = copy.deepcopy(VALID_ITINERARY)
    it["stops"] = [
        {"type": "meal", "meal": "breakfast", "start": "08:00", "end": "08:30"},
        {"type": "meal", "meal": "lunch", "start": "12:00", "end": "13:00"},
        {"type": "place", "place_id": "residenz", "start": "16:15", "end": "16:55"},
        {"type": "meal", "meal": "dinner", "start": "18:00", "end": "19:00"},
    ]
    assert "after_last_entry" in codes(run(it))


def test_after_close():
    result = run(with_stop(2, start="15:30", end="17:30"))
    assert "after_close" in codes(result)


# ---------- 3. 公休日 ----------

def test_monday_closed_museum():
    # 2027-01-11 是星期一，老繪畫陳列館休館
    it = copy.deepcopy(VALID_ITINERARY)
    it["date"] = "2027-01-11"
    result = run(it, date="2027-01-11")
    assert "closed_day" in codes(result)


def test_fasching_tuesday_closed():
    # 2027-02-09 狂歡節星期二，王宮博物館休館
    it = copy.deepcopy(VALID_ITINERARY)
    it["date"] = "2027-02-09"
    result = run(it, date="2027-02-09")
    assert "closed_day" in codes(result)


# ---------- 4. 移動時間造成的衝突 ----------

def test_travel_time_conflict():
    # 老繪畫陳列館到英國花園要搭車 17 分鐘，15:15 結束後不可能 15:20 到
    result = run(with_stop(5, start="15:20", end="16:20"))
    assert "time_conflict" in codes(result)


def test_overlapping_stops():
    result = run(with_stop(3, start="11:30", end="12:30"))
    assert "time_conflict" in codes(result)


# ---------- 5. 活動時間範圍 ----------

def test_outside_day():
    result = run(end_time="18:30")
    assert "outside_day" in codes(result)


# ---------- 6. 三餐 ----------

def test_missing_dinner():
    it = copy.deepcopy(VALID_ITINERARY)
    it["stops"] = it["stops"][:-1]
    assert "missing_meal" in codes(run(it))


def test_meal_outside_window():
    result = run(with_stop(3, start="11:00", end="11:45"))
    assert "meal_window" in codes(result)


def test_meal_too_short():
    result = run(with_stop(6, start="18:00", end="18:30"))
    assert "meal_too_short" in codes(result)


def test_required_meals():
    # 早餐可以不吃，午餐和晚餐一定要吃
    assert required_meals("08:00", "21:00") == ["lunch", "dinner"]
    assert required_meals("15:00", "21:00") == ["lunch", "dinner"]


def test_lunch_required_even_if_starting_late():
    it = {"date": "2027-01-12", "stops": [
        {"type": "place", "place_id": "frauenkirche", "start": "15:10", "end": "15:40"},
        {"type": "meal", "meal": "dinner", "start": "18:00", "end": "19:00"},
    ]}
    result = run(it, start_time="15:00")
    errors = [e for e in result["errors"] if e["code"] == "missing_meal"]
    assert len(errors) == 1 and "午餐" in errors[0]["message"]
    assert "排不下" in errors[0]["message"]


def test_skipping_breakfast_is_allowed():
    it = copy.deepcopy(VALID_ITINERARY)
    it["stops"] = [s for s in it["stops"] if s.get("meal") != "breakfast"]
    result = run(it)
    assert result["ok"], result["errors"]
    assert result["cost"]["meals"] == 40  # 沒吃早餐就不算早餐費


def test_breakfast_still_checked_when_scheduled():
    result = run(with_stop(0, start="10:30", end="11:00"))
    assert "meal_window" in codes(result)


def test_dinner_required_even_if_day_ends_early():
    it = copy.deepcopy(VALID_ITINERARY)
    it["stops"] = it["stops"][:-2]
    result = run(it, end_time="16:00")
    assert "missing_meal" in codes(result)
    assert "排不下晚餐" in [e for e in result["errors"] if e["code"] == "missing_meal"][0]["message"]


# ---------- 7. 不重複 ----------

def test_duplicate_place():
    result = run(with_stop(5, place_id="residenz", start="16:00", end="16:50"))
    assert "duplicate_place" in codes(result)


# ---------- 8. 只能用資料裡的景點 ----------

def test_unknown_place():
    result = run(with_stop(5, place_id="hofbraeuhaus"))
    assert "unknown_place" in codes(result)


# ---------- 其他 ----------

def test_bad_time_format():
    result = run(with_stop(1, start="8:40pm"))
    assert "bad_format" in codes(result)


def test_short_stay_is_warning_not_error():
    result = run(with_stop(2, start="10:00", end="10:20"))
    assert result["ok"]
    assert "short_stay" in [w["code"] for w in result["warnings"]]


def test_stops_out_of_order_are_sorted():
    it = copy.deepcopy(VALID_ITINERARY)
    it["stops"].reverse()
    assert run(it)["ok"]


# ---------- 交通和票價 ----------

def test_transport_cost_capped_by_day_ticket():
    assert transport_cost(0, TRANSPORT) == 0
    assert transport_cost(2, TRANSPORT) == 8.4
    assert transport_cost(3, TRANSPORT) == 10.8  # 3 × 4.20 = 12.60，改買一日票


def test_walk_vs_transit():
    near = estimate_leg(PLACES["marienplatz"], PLACES["frauenkirche"], TRANSPORT)
    far = estimate_leg(PLACES["marienplatz"], PLACES["nymphenburg"], TRANSPORT)
    assert near["mode"] == "walk"
    assert far["mode"] == "transit"
    assert far["minutes"] > near["minutes"]


@pytest.mark.parametrize("date_str, expected", [("2027-01-10", 1), ("2027-01-12", 9)])
def test_sunday_price_rule(date_str, expected):
    # 老繪畫陳列館週日 1 歐元
    assert ticket_price(PLACES["alte_pinakothek"], date_str) == expected


def test_long_gap_is_warning():
    # 英國花園 16:30 結束，晚餐延到 19:00，中間空 150 分鐘
    result = run(with_stop(6, start="19:00", end="20:00"))
    assert result["ok"]
    assert "long_gap" in [w["code"] for w in result["warnings"]]


def test_valid_itinerary_has_no_warnings():
    assert run()["warnings"] == []
