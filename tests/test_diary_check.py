"""範例日記的程式檢查和重寫迴圈，用假的 LLM，不花訂閱額度"""

import pytest

from planner.data import load_places
from planner.diary_check import check_diary, clock_times, durations
from planner.journal import write_diary
from planner.llm import LLMError
from tests.test_journal import make

PLACES = load_places()
JOURNAL = make()
STOPS = {i["id"]: i for i in JOURNAL["items"] if i["kind"] == "place"}


def diary(**entries):
    return {"title": "冬天的慕尼黑", "intro": "今天好冷", "outro": "晚餐很好吃",
            "entries": {**{pid: "很喜歡這裡" for pid in STOPS}, **entries}}


def fields(d):
    return [i["field"] for i in check_diary(JOURNAL, d, PLACES)]


def test_good_diary_passes():
    assert check_diary(JOURNAL, diary(), PLACES) == []


def test_places_must_match_the_itinerary():
    missing = diary()
    del missing["entries"]["residenz"]
    assert fields(missing) == ["residenz"]
    assert fields(diary(bmw_museum="車子好帥")) == ["bmw_museum"]
    assert "bmw_museum" not in STOPS
    assert fields(diary(residenz="看完再去 BMW 博物館")) == ["residenz"]
    assert fields({**diary(), "outro": "最後去了寧芬堡宮"}) == ["outro"]
    other = next(s["name"] for pid, s in STOPS.items() if pid != "residenz")
    assert fields(diary(residenz=f"比{other}還漂亮")) == []


@pytest.mark.parametrize("text, options", [
    ("八點的廣場", [480, 1200]), ("下午三點半", [930]), ("10:15 進場", [615]), ("十二點", [720]), ("晚上8點", [1200]),
    ("有一點累", None), ("早一點出門", None), ("一點點冷", None),
])
def test_clock_times(text, options):
    assert [o for _, o in clock_times(text)] == ([options] if options else [])


@pytest.mark.parametrize("text, minutes, stay", [
    ("待了兩個半小時", 150, True), ("逛了三個小時", 180, True), ("排隊十分鐘", 10, False), ("半小時就走完", 30, False),
])
def test_durations(text, minutes, stay):
    assert [(m, s) for _, m, s in durations(text)] == [(minutes, stay)]


def test_times_must_match_the_stop():
    from planner.data import to_minutes
    stop = STOPS["residenz"]
    start, length = to_minutes(stop["start"]), to_minutes(stop["end"]) - to_minutes(stop["start"])
    assert fields(diary(residenz=f"{stop['start']} 進去")) == []
    wrong = (start + 600) % 1440
    assert fields(diary(residenz=f"{wrong // 60:02d}:{wrong % 60:02d} 進去")) == ["residenz"]
    assert fields(diary(residenz=f"待了{length}分鐘".replace(str(length), str(min(length, 99))))) == []
    assert fields(diary(residenz="待了九個小時")) == ["residenz"]
    assert fields(diary(residenz="排隊十分鐘")) == []
    assert fields(diary(residenz="晚上的王宮")) == ["residenz"]


def scripted(*outputs):
    """依序回傳 outputs，是例外就丟出來，呼叫紀錄在 .prompts"""
    queue = list(outputs)

    def llm(system, user, schema):
        llm.prompts.append(user)
        out = queue.pop(0)
        if isinstance(out, Exception):
            raise out
        return {**out, "entries": [{"place_id": k, "text": v} for k, v in out["entries"].items()]}, {}
    llm.prompts = []
    return llm


def test_rewrites_until_the_check_passes():
    llm = scripted(diary(residenz="晚上的王宮"), diary(residenz="王宮好華麗"))
    result = write_diary(JOURNAL, llm=llm)
    assert result["entries"]["residenz"] == "王宮好華麗"
    assert (result["rewrites"], result["removed"]) == (1, [])
    assert "晚上的王宮" in llm.prompts[1] and "對不上" in llm.prompts[1]


def test_stops_after_two_rewrites_and_removes_the_wrong_sentence():
    bad = diary(residenz="晚上的王宮")
    worse = {**bad, "outro": "最後去了寧芬堡宮"}
    llm = scripted(worse, bad, worse)
    result = write_diary(JOURNAL, llm=llm)
    assert len(llm.prompts) == 3 and result["rewrites"] == 2
    assert "residenz" not in result["entries"] and result["outro"] == "晚餐很好吃"   # the best version, minus the bad line
    assert len(result["removed"]) == 1


def test_claude_failing_during_a_rewrite_keeps_the_draft():
    result = write_diary(JOURNAL, llm=scripted(diary(residenz="晚上的王宮"), LLMError("x")))
    assert result["rewrites"] == 0 and "residenz" not in result["entries"] and result["intro"] == "今天好冷"
    with pytest.raises(LLMError):
        write_diary(JOURNAL, llm=scripted(LLMError("x")))
