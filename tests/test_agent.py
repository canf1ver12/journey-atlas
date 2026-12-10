"""用假的 LLM 測試排程迴圈，不會真的呼叫 Claude、不會用到訂閱額度"""

import copy

from planner import prompts
from planner.agent import plan_trip
from planner.data import load_places, load_transport
from tests.test_validator import BASE_REQUEST, VALID_ITINERARY

PLACES = load_places()
TRANSPORT = load_transport()

# 王宮博物館排 09:30 開始，早於 10:00 開門
BROKEN_ITINERARY = copy.deepcopy(VALID_ITINERARY)
BROKEN_ITINERARY["stops"][2].update(start="09:30", end="11:30")

PREF_OK = {"ok": True, "issues": []}
PREF_BAD = {"ok": False, "issues": [{"rule": "must_visit", "message": "沒有排德意志博物館"}]}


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
        return copy.deepcopy({**out, "summary": "測試"} if "stops" in out else out), {"seconds": 0}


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
    fake = FakeLLM([VALID_ITINERARY, VALID_ITINERARY], [PREF_BAD, PREF_OK])
    result = run(fake)
    assert result["status"] == "ok"
    assert result["revisions"] == 1
    revise_step = next(s for s in result["steps"] if s["step"] == "revise_1")
    assert "德意志博物館" in revise_step["user"]


def test_gives_up_after_max_revisions_and_lists_conflicts():
    fake = FakeLLM([BROKEN_ITINERARY] * 4, [])
    result = run(fake)
    assert result["status"] == "unresolved"
    assert result["revisions"] == 3
    assert any("10:00 才開門" in m for m in result["unresolved"])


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
