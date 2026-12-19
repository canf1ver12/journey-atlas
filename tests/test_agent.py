"""用假的 LLM 測試排程迴圈，不會真的呼叫 Claude、不會用到訂閱額度"""

import copy

import pytest

from planner import prompts
from planner.agent import check_countable_preferences, plan_trip
from planner.data import load_places, load_transport
from planner.llm import LLMError
from planner.validator import LONG_GAP_MIN
from tests.test_validator import BASE_REQUEST, VALID_ITINERARY

PLACES = load_places()
TRANSPORT = load_transport()

# 王宮博物館排 09:30 開始，早於 10:00 開門
BROKEN_ITINERARY = copy.deepcopy(VALID_ITINERARY)
BROKEN_ITINERARY["stops"][2].update(start="09:30", end="11:30")

PREF_OK = {"pass": True, "message": "符合"}
PREF_BAD = {"pass": False, "message": "英國花園不符合興趣，可以換成德意志博物館"}


@pytest.fixture(autouse=True)
def no_tuning(monkeypatch):
    """These tests are about Claude's revision loop; the tuning that would fix the drafts first is in test_tune.py"""
    monkeypatch.setattr("planner.agent.tune_itinerary", lambda itinerary, *args: (itinerary, []))


class FakeLLM:
    """依照收到的 schema 依序回傳預先準備好的答案"""

    def __init__(self, itineraries, preferences):
        self.itineraries = list(itineraries)
        self.preferences = list(preferences)
        self.calls = []

    def __call__(self, system, user, schema):
        self.calls.append(system)
        if schema is prompts.ITINERARY_SCHEMA:
            out = self.itineraries.pop(0)
        else:
            out = self.preferences.pop(0)
        if isinstance(out, Exception):
            raise out
        return copy.deepcopy({**out, "highlights": ["測試重點一", "測試重點二"]} if "stops" in out else out), {"seconds": 0}


def run(fake, **kwargs):
    return plan_trip(BASE_REQUEST, PLACES, TRANSPORT, llm=fake, **kwargs)


def test_first_draft_already_good():
    fake = FakeLLM([VALID_ITINERARY], [PREF_OK])
    result = run(fake)
    assert result["status"] == "ok"
    assert result["revisions"] == 0
    assert result["llm_calls"] == 2  # 排程 + 偏好檢查


def test_hard_error_gets_revised():
    fake = FakeLLM([BROKEN_ITINERARY, VALID_ITINERARY], [PREF_OK])
    result = run(fake)
    assert result["status"] == "ok"
    assert result["revisions"] == 1
    # 有硬性錯誤的那一輪不做偏好檢查：排程、修正、偏好檢查
    assert result["llm_calls"] == 3


def test_revision_prompt_contains_validator_message():
    fake = FakeLLM([BROKEN_ITINERARY, VALID_ITINERARY], [PREF_OK])
    result = run(fake)
    revise_step = next(s for s in result["steps"] if s["step"] == "revise_1")
    assert "10:00 才開門" in revise_step["user"]


def test_preference_issue_gets_revised():
    revised = copy.deepcopy(VALID_ITINERARY)
    revised["stops"][6].update(start="18:15", end="19:15")
    fake = FakeLLM([VALID_ITINERARY, revised], [PREF_BAD, PREF_OK])
    result = run(fake)
    assert result["status"] == "ok"
    assert result["revisions"] == 1
    revise_step = next(s for s in result["steps"] if s["step"] == "revise_1")
    assert "德意志博物館" in revise_step["user"]


def test_gives_up_after_max_revisions_and_lists_conflicts():
    # 每次修正都換一個錯法，才不會被「沒有進展」提早停止
    broken = []
    for start in ["09:30", "09:35", "09:40", "09:45"]:
        it = copy.deepcopy(VALID_ITINERARY)
        it["stops"][2].update(start=start, end="11:30")
        broken.append(it)
    fake = FakeLLM(broken, [])
    result = run(fake)
    assert result["status"] == "unresolved"
    assert result["revisions"] == 3
    assert result["stop_reason"] == "max_revisions"
    assert any("10:00 才開門" in m for m in result["unresolved"])


def test_stops_early_when_revision_makes_no_progress():
    fake = FakeLLM([BROKEN_ITINERARY, BROKEN_ITINERARY], [])
    result = run(fake)
    assert result["stop_reason"] == "no_progress"
    assert result["revisions"] == 1
    assert result["llm_calls"] == 2


def test_program_catches_missing_must_visit_even_if_claude_passes():
    request = {**BASE_REQUEST, "must_visit": ["deutsches_museum"]}
    result = plan_trip(request, PLACES, TRANSPORT, max_revisions=0, llm=FakeLLM([VALID_ITINERARY], [PREF_OK]))
    assert result["status"] == "unresolved"
    assert [i["rule"] for i in result["preference"]["issues"]] == ["must_visit"]
    assert "德意志博物館" in result["unresolved"][0]


def test_program_counts_pace_and_avoid():
    def failed(**changes):
        results = check_countable_preferences({**BASE_REQUEST, **changes}, VALID_ITINERARY, PLACES)
        return [r["rule"] for r in results if not r["pass"]]

    assert failed() == []  # 4 places
    assert failed(pace="relaxed") == ["pace"]
    assert failed(pace="packed") == ["pace"]
    assert failed(avoid=["residenz"]) == ["avoid"]
    assert failed(avoid=["church"]) == ["avoid"]
    assert failed(avoid=["church"], must_visit=["frauenkirche"]) == []  # must-visit wins


def test_missing_verdict_is_asked_again():
    result = run(FakeLLM([VALID_ITINERARY], [{}, PREF_OK]))
    assert result["status"] == "ok" and result["llm_calls"] == 3


def test_missing_verdict_is_never_a_pass():
    from planner.plan_page import plan_result
    result = run(FakeLLM([VALID_ITINERARY], [{}, {}]))
    assert result["status"] == "unresolved" and result["revisions"] == 0
    assert [i["rule"] for i in plan_result(result)["pref_issues"]] == ["interests"]


def test_claude_is_not_asked_without_interests_or_when_accepted():
    request = {**BASE_REQUEST, "interests": []}
    assert plan_trip(request, PLACES, TRANSPORT, llm=FakeLLM([VALID_ITINERARY], []))["llm_calls"] == 1
    assert run(FakeLLM([VALID_ITINERARY], []), accepted_rules=["interests"])["status"] == "ok"


def without(meal):
    return {**VALID_ITINERARY, "stops": [s for s in VALID_ITINERARY["stops"] if s.get("meal") != meal]}


def test_keeps_the_best_version_when_a_revision_makes_it_worse():
    # the draft only has a preference issue, the revision loses dinner
    result = run(FakeLLM([VALID_ITINERARY, without("dinner")], [PREF_BAD]), max_revisions=1)
    assert result["validation"]["ok"] and result["best_revision"] == 0 and result["revisions"] == 1
    assert any(s.get("meal") == "dinner" for s in result["itinerary"]["stops"])
    assert result["unresolved"] == [PREF_BAD["message"]]


def test_keeps_the_best_version_when_it_stops_making_progress():
    worse = {**without("dinner"), "stops": [s for s in without("dinner")["stops"] if s.get("meal") != "lunch"]}
    result = run(FakeLLM([without("dinner"), worse, worse], []))
    assert result["stop_reason"] == "no_progress" and result["best_revision"] == 0
    assert len(result["validation"]["errors"]) == 1


def test_draft_survives_when_claude_fails_later():
    result = run(FakeLLM([BROKEN_ITINERARY, LLMError("逾時")], []))
    assert result["stop_reason"] == "llm_error" and result["llm_error"] == "逾時" and result["revisions"] == 0
    assert result["itinerary"]["stops"] == BROKEN_ITINERARY["stops"]
    assert any("10:00 才開門" in m for m in result["unresolved"])

    result = run(FakeLLM([VALID_ITINERARY], [LLMError("逾時")]))
    assert result["stop_reason"] == "llm_error" and result["status"] == "unresolved"
    assert "還沒檢查" in result["unresolved"][0]


def test_no_draft_at_all_still_raises():
    with pytest.raises(LLMError):
        run(FakeLLM([LLMError("逾時")], []))


def test_precheck_finds_closed_must_visit():
    # 2027-02-09 狂歡節星期二王宮休館
    from planner.agent import precheck
    request = {**BASE_REQUEST, "date": "2027-02-09", "must_visit": ["residenz", "frauenkirche"]}
    conflicts, plan_request = precheck(request, PLACES)
    assert len(conflicts) == 1 and "休館" in conflicts[0]
    assert plan_request["must_visit"] == ["frauenkirche"]


def test_closed_must_visit_is_reported_and_not_requested_from_claude():
    request = {**BASE_REQUEST, "must_visit": ["residenz"], "date": "2027-02-09"}
    it = copy.deepcopy(VALID_ITINERARY)
    it["date"] = "2027-02-09"
    it["stops"] = [s for s in it["stops"] if s.get("place_id") != "residenz"]
    fake = FakeLLM([it], [PREF_OK])
    result = plan_trip(request, PLACES, TRANSPORT, llm=fake)
    assert result["status"] == "unresolved"
    assert "休館" in result["unresolved"][0]
    plan_step = next(s for s in result["steps"] if s["step"] == "plan")
    assert "一定要去：無" in plan_step["user"]


def test_draft_only_without_preference_check():
    fake = FakeLLM([VALID_ITINERARY], [])
    result = run(fake, max_revisions=0, check_preferences=False)
    assert result["llm_calls"] == 1
    assert result["status"] == "ok"


def test_one_shot_mode_never_revises():
    fake = FakeLLM([BROKEN_ITINERARY], [])
    result = run(fake, max_revisions=0)
    assert result["revisions"] == 0
    assert result["llm_calls"] == 1
    assert result["status"] == "unresolved"


def test_planner_prompt_has_key_context():
    text = prompts.planner_prompt({**BASE_REQUEST, "date": "2027-01-11"}, PLACES, TRANSPORT)
    assert "星期一" in text
    assert "alte_pinakothek" in text and "當天休館" in text
    assert "最後入場 16:00" in text         # 王宮博物館
    assert "marienplatz ↔ nymphenburg" in text


def test_prompts_ask_to_avoid_long_gaps():
    rule = f"空檔不要超過 {LONG_GAP_MIN} 分鐘"
    assert rule in prompts.planner_prompt(BASE_REQUEST, PLACES, TRANSPORT)
    assert rule in prompts.reviser_prompt(BASE_REQUEST, BROKEN_ITINERARY, [], [], PLACES, TRANSPORT)


def test_no_tools_prompt_hides_hours_and_travel_table():
    text = prompts.planner_prompt({**BASE_REQUEST, "date": "2027-01-11"}, PLACES, TRANSPORT, with_tools=False)
    residenz_line = [l for l in text.splitlines() if l.startswith("- residenz｜")][0]
    assert "10:00" not in residenz_line and "最後入場" not in residenz_line
    assert "↔" not in text
    assert "自行判斷" in text


def test_checker_prompt_lists_open_places():
    text = prompts.checker_prompt({**BASE_REQUEST, "date": "2027-02-09"}, VALID_ITINERARY, PLACES)
    open_line = [l for l in text.splitlines() if l.startswith("當天有開的景點")][0]
    assert "residenz" not in open_line and "frauenkirche" in open_line


def test_planner_knows_the_interest_rule_the_checker_uses():
    for text in (prompts.planner_prompt(BASE_REQUEST, PLACES, TRANSPORT),
                 prompts.reviser_prompt(BASE_REQUEST, VALID_ITINERARY, [], [], PLACES, TRANSPORT)):
        assert "符合興趣的景點要超過一半" in text
    assert "要超過一半" in prompts.checker_prompt(BASE_REQUEST, VALID_ITINERARY, PLACES)
    assert "超過一半" not in prompts.planner_prompt({**BASE_REQUEST, "interests": []}, PLACES, TRANSPORT)


def test_checker_prompt_counts_matching_must_visits():
    text = prompts.checker_prompt({**BASE_REQUEST, "must_visit": ["residenz"]}, VALID_ITINERARY, PLACES)
    assert "一定要去的景點，符合興趣就算符合" in text


def test_itinerary_schema_asks_for_bullet_highlights():
    assert "highlights" in prompts.ITINERARY_SCHEMA["required"]
    assert "不要重複時間、花費" in prompts.PLANNER_SYSTEM


def test_render_has_links_prices_and_bullets():
    from planner.render import highlights_of, render_html
    from planner.validator import validate
    request = {**BASE_REQUEST, "date": "2027-01-10"}  # 星期日，老繪畫陳列館 1 歐元
    it = {**copy.deepcopy(VALID_ITINERARY), "date": "2027-01-10", "highlights": ["先逛舊城區", "下午看畫"]}
    result = {"itinerary": it, "validation": validate(it, request, PLACES, TRANSPORT),
              "unresolved": [], "status": "ok", "revisions": 0, "llm_calls": 2}
    page = render_html(result, request, PLACES)
    assert "google.com/maps/search" in page
    assert "門票 1 €" in page                       # 週日特價
    assert "pinakothek.shop" in page                # 購票連結
    assert "免費" in page                            # 聖母教堂
    assert "<li>先逛舊城區</li>" in page


def test_old_summary_is_split_into_bullets_without_cost():
    from planner.render import highlights_of
    old = {"summary": "先逛教堂，再去王宮；下午看畫。總花費約 164 歐元，低於預算。"}
    assert highlights_of(old) == ["先逛教堂，再去王宮", "下午看畫"]
