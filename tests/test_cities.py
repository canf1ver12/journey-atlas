"""多城市：每個城市的資料格式、幣別和城市名稱有沒有跟著需求的 city 走"""

import copy
import re

import pytest

from planner.data import (city_data, city_info, list_cities, load_places, money, normalize_request, start_location,
                          to_minutes)
from planner.decisions import CATEGORY_ZH
from planner.journal import build_journal
from planner.plan_page import parse_request, render_plan_page, save_plan
from planner.prompts import planner_prompt
from planner.render import render_html
from planner.travel import distance_km
from planner.validator import validate
from tests.test_plan_page import form

CITY_IDS = [c["id"] for c in list_cities()]

LONDON_REQUEST = {
    "city": "london", "date": "2027-01-12", "start_time": "08:00", "end_time": "21:00",
    "budget": 200, "breakfast_budget": 12, "lunch_budget": 18, "dinner_budget": 30, "accommodation": 110,
    "interests": ["museum"], "pace": "normal", "must_visit": [], "avoid": [],
}
LONDON_ITINERARY = {"date": "2027-01-12", "stops": [
    {"type": "place", "place_id": "national_gallery", "start": "10:00", "end": "11:30"},
    {"type": "meal", "meal": "lunch", "start": "12:00", "end": "13:00"},
    {"type": "place", "place_id": "st_pauls", "start": "13:30", "end": "15:00"},
    {"type": "meal", "meal": "dinner", "start": "18:00", "end": "19:00"},
]}


def test_every_city_has_the_three_cities():
    assert {"munich", "london", "barcelona"} <= set(CITY_IDS)


@pytest.mark.parametrize("city", CITY_IDS)
def test_city_data_is_well_formed(city):
    info = city_info(city)
    places, transport = city_data({"city": city})
    assert info["default_start"] in places
    assert set(info["default_request"]) == {"budget", "breakfast_budget", "lunch_budget", "dinner_budget", "accommodation"}
    assert "{}" in info["currency"]["format"]
    assert {"single_ride", "day_ticket"} <= set(transport["fares"])
    center = places[info["default_start"]]
    for p in places.values():
        assert set(p["hours"]) == {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}, p["id"]
        for hours in p["hours"].values():
            if hours is not None:
                assert to_minutes(hours[0]) < to_minutes(hours[1]), p["id"]
        assert set(p["categories"]) <= set(CATEGORY_ZH), p["id"]
        assert p["price"] >= 0 and p["name_local"] and p["name_en"]
        assert distance_km(center, p) < 15, f"{p['id']} is far from {city}"
        assert isinstance(p["verified"], bool) and p["source"]


def test_place_ids_do_not_clash_between_cities():
    seen = {}
    for city in CITY_IDS:
        for pid in load_places(city):
            assert pid not in seen, f"{pid} is in {seen.get(pid)} and {city}"
            seen[pid] = city


def test_unknown_city_is_an_error():
    with pytest.raises(KeyError):
        city_info("atlantis")
    req, err = parse_request(form(city="atlantis"))
    assert req is None and err == "沒有這個城市的資料"


def test_money_follows_the_city_currency():
    assert money(12, {"city": "london"}) == "£12"
    assert money(12.5, {"city": "barcelona"}) == "12.5 €"
    assert money(12, {}) == "12 €"  # no city means the default city


def test_start_location_defaults_per_city():
    assert start_location({"city": "london"}) == "trafalgar_square"
    assert start_location({"city": "barcelona"}) == "placa_catalunya"
    assert start_location({"city": "london", "start_location": "hyde_park"}) == "hyde_park"


def test_old_summary_drops_cost_sentences_in_any_currency():
    from planner.render import highlights_of
    assert highlights_of({"summary": "先看畫；門票 £27；總共 191 英鎊；再去散步"}) == ["先看畫", "再去散步"]
    assert highlights_of({"summary": "先泡溫泉；門票 13200 Ft；票價 59 PLN；約 3000 福林；再去散步"}) == ["先泡溫泉", "再去散步"]


def test_decision_text_shows_names_instead_of_ids():
    from planner.render import readable
    places = city_data({"city": "barcelona"})[0]
    text = "只有 sagrada_familia（architecture, art）符合，建議把 parc_ciutadella 換成 museu_picasso"
    assert readable(text, places) == "只有 聖家堂（建築, 藝術）符合，建議把 城堡公園 換成 畢卡索美術館"
    assert readable("participate in the market_hall", places) == "participate in the market_hall"


def test_legacy_euro_fields_are_renamed():
    assert normalize_request({"budget_eur": 100, "accommodation_eur": 50, "pace": "normal"}) == {
        "budget": 100, "accommodation": 50, "pace": "normal"}


def test_validator_uses_the_city_places_and_currency():
    places, transport = city_data(LONDON_REQUEST)
    result = validate(LONDON_ITINERARY, LONDON_REQUEST, places, transport)
    assert result["ok"], result["errors"]
    poor = validate(LONDON_ITINERARY, {**LONDON_REQUEST, "budget": 100}, places, transport)
    assert any("英鎊" in e["message"] for e in poor["errors"] if e["code"] == "over_budget")
    assert not any("歐元" in e["message"] for e in poor["errors"])


def test_sunday_closures_in_london():
    places, transport = city_data(LONDON_REQUEST)
    sunday = {**LONDON_REQUEST, "date": "2027-01-17"}
    result = validate({**LONDON_ITINERARY, "date": "2027-01-17"}, sunday, places, transport)
    assert any(e["code"] == "closed_day" and "聖保羅" in e["message"] for e in result["errors"])


def test_prompt_names_the_city_and_currency():
    places, transport = city_data(LONDON_REQUEST)
    prompt = planner_prompt(LONDON_REQUEST, places, transport)
    assert "倫敦" in prompt and "英鎊" in prompt and "歐元" not in prompt and "慕尼黑" not in prompt
    assert "trafalgar_square" in prompt and "marienplatz" not in prompt


def test_itinerary_page_uses_city_name_currency_and_local_map_search():
    from planner.plan_page import revalidate
    places, transport = city_data(LONDON_REQUEST)
    page = render_html(revalidate(LONDON_REQUEST, {"itinerary": LONDON_ITINERARY}, places, transport), LONDON_REQUEST, places)
    text = re.sub(r"<script>.*?</script>", "", page, flags=re.S)  # the sticker script mentions Munich in a comment
    assert "倫敦一日行程" in text and "慕尼黑" not in text
    assert "£27" in text and "€" not in text
    assert "St%20Paul%27s%20Cathedral%2C%20London" in page


def test_journal_takes_the_city_from_the_request():
    places = city_data(LONDON_REQUEST)[0]
    j = build_journal(LONDON_REQUEST, LONDON_ITINERARY, places, "2027-01-12-london")
    assert (j["city"], j["city_en"], j["title"]) == ("London", "LONDON", "倫敦一日")
    assert j["start"]["name"] == "特拉法加廣場"


def test_parse_request_checks_places_of_the_chosen_city():
    req, err = parse_request(form(city="barcelona", start_location="placa_catalunya", must_visit=["sagrada_familia"]))
    assert err is None and req["city"] == "barcelona" and req["must_visit"] == ["sagrada_familia"]
    req, err = parse_request(form(city="barcelona", start_location="marienplatz"))
    assert req is None and err == "出發地點不在景點資料裡"
    req, err = parse_request(form(city="london", start_location="trafalgar_square", must_visit=["residenz"]))
    assert req is None


def test_plan_page_has_a_city_picker_and_only_the_chosen_city_is_enabled():
    page = render_plan_page([], {"city": "london"})
    assert 'name="city" value="london" checked' in page
    for city in CITY_IDS:
        assert f'data-city="{city}"' in page
    london = re.search(r'<div class="citypart" data-city="london">(.*?)</div>\s*(?=<div class="citypart"|<div class="actions")', page, re.S).group(1)
    munich = re.search(r'<div class="citypart" data-city="munich" hidden>(.*?)</div>\s*(?=<div class="citypart"|<div class="actions")', page, re.S).group(1)
    assert "disabled" not in london and 'value="trafalgar_square" selected' in london
    assert all("disabled" in tag for tag in re.findall(r"<(?:input|select)[^>]*>", munich))


def test_saved_plan_lists_its_city(tmp_path):
    from planner.plan_page import list_plans
    save_plan(tmp_path, "2027-01-12-london", copy.deepcopy(LONDON_REQUEST), {"itinerary": LONDON_ITINERARY})
    (plan,) = list_plans(tmp_path)
    assert plan["city"] == "倫敦" and plan["ok"]
    assert "倫敦一日行程" in (tmp_path / "plans" / "2027-01-12-london.html").read_text(encoding="utf-8")


def test_all_cities_are_listed():
    assert set(CITY_IDS) == {"munich", "london", "barcelona", "reykjavik", "lisbon", "stockholm", "helsinki",
                             "amsterdam", "prague", "zurich", "ljubljana", "vik", "myvatn", "akureyri", "porto",
                             "sintra", "rovaniemi", "lucerne", "bled", "cesky_krumlov", "paris", "rome", "vienna",
                             "budapest", "krakow", "athens", "copenhagen", "oslo", "brussels", "dublin",
                             "dubrovnik", "tallinn", "bergen"}


@pytest.mark.parametrize("city, amount, text", [
    ("reykjavik", 1400, "1400 kr"), ("stockholm", 43, "43 kr"), ("prague", 300, "300 CZK"), ("zurich", 4.6, "CHF 4.6"),
    ("budapest", 72000, "72000 Ft"), ("krakow", 59, "59 PLN"), ("copenhagen", 140, "140 kr"), ("oslo", 46, "46 kr"),
    ("bergen", 145, "145 kr"),
    ("bergen", 145, "145 kr"),
])
def test_money_in_the_new_currencies(city, amount, text):
    assert money(amount, {"city": city}) == text


def test_city_without_day_ticket_pays_every_ride():
    from planner.prompts import fare_rule
    from planner.travel import transport_cost
    transport = city_data({"city": "ljubljana"})[1]
    assert transport["fares"]["day_ticket"] is None
    assert transport_cost(10, transport) == 13.0
    assert "一日票" not in fare_rule(transport["fares"], "歐元")
    assert "一日票 120" in fare_rule(city_data({"city": "prague"})[1]["fares"], "捷克克朗")


def test_drafted_cities_are_marked_unverified():
    for city in set(CITY_IDS) - {"munich", "london", "barcelona"}:
        places, transport = city_data({"city": city})
        assert not any(p["verified"] for p in places.values()) and transport["fares"]["verified"] is False


def test_ring_road_towns_drive_instead_of_transit():
    from planner.prompts import _travel_block, fare_rule
    from planner.travel import transit_label
    request = {"city": "vik", "date": "2027-01-19", "start_time": "09:00", "end_time": "21:00"}
    places, transport = city_data(request)
    assert transit_label(transport) == "開車"
    assert fare_rule(transport["fares"], "冰島克朗", "開車").startswith("每段「開車」算一次油錢和停車 800")
    assert "開車" in _travel_block(request, places, transport) and "大眾運輸" not in _travel_block(request, places, transport)
    assert transit_label(city_data({"city": "london"})[1]) == "大眾運輸"


@pytest.mark.parametrize("city", CITY_IDS)
def test_default_budget_covers_a_day_with_lunch_and_dinner(city):
    info = city_info(city)
    places, transport = city_data({"city": city})
    request = {"city": city, "date": "2027-01-20", "start_time": "08:00", "end_time": "21:00",
               "interests": [], "pace": "normal", "must_visit": [], "avoid": [], **info["default_request"]}
    itinerary = {"date": "2027-01-20", "stops": [
        {"type": "place", "place_id": info["default_start"], "start": "10:00", "end": "10:30"},
        {"type": "meal", "meal": "lunch", "start": "12:00", "end": "13:00"},
        {"type": "meal", "meal": "dinner", "start": "18:00", "end": "19:00"},
    ]}
    result = validate(itinerary, request, places, transport)
    assert result["ok"], result["errors"]


def test_pages_say_which_data_nobody_has_checked():
    from planner.data import all_cities_note, checked_counts, data_note
    assert "還沒人工核對" in data_note("bergen")
    assert "還沒人工核對" not in data_note("barcelona")
    done, total = checked_counts("munich")
    assert f"{total} 個景點裡有 {done} 個" in data_note("munich")
    unchecked = sum(1 for c in CITY_IDS if checked_counts(c)[0] == 0)
    assert f"其他 {unchecked} 個城市" in all_cities_note()
    assert all_cities_note() in render_plan_page([])
