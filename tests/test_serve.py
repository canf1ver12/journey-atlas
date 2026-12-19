"""本機伺服器的 API，用假的 plan_trip，不會呼叫 Claude；檔案都寫在暫存資料夾"""

import copy
import json
import sys
import threading
from functools import partial
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import make_journal  # noqa: E402
import serve  # noqa: E402
from planner.agent import plan_trip  # noqa: E402
from planner.llm import LLMError  # noqa: E402
from planner.plan_page import default_request, load_plan, save_plan  # noqa: E402
from tests.test_agent import BROKEN_ITINERARY, FakeLLM  # noqa: E402
from tests.test_validator import BASE_REQUEST, VALID_ITINERARY  # noqa: E402


@pytest.fixture(autouse=True)
def no_tuning(monkeypatch):
    """These tests are about Claude's revision loop; the tuning that would fix the drafts first is in test_tune.py"""
    monkeypatch.setattr("planner.agent.tune_itinerary", lambda itinerary, *args: (itinerary, []))


@pytest.fixture
def site(tmp_path, monkeypatch):
    journals = tmp_path / "journals"
    journals.mkdir()
    monkeypatch.setattr(serve, "ROOT", tmp_path)
    monkeypatch.setattr(serve, "JOURNAL_DIR", journals)
    monkeypatch.setattr(make_journal, "JOURNAL_DIR", journals)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(serve.Handler, directory=str(journals)))
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def post(path, body, **headers):
        conn = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        conn.request("POST", path, json.dumps(body), headers)
        res = conn.getresponse()
        out = res.status, json.loads(res.read())
        conn.close()
        return out

    post.journals = journals
    yield post
    server.shutdown()
    server.server_close()


def claude(monkeypatch, itineraries, preferences=()):
    """plan_trip with canned answers instead of claude -p"""
    fake = FakeLLM(itineraries, preferences)
    monkeypatch.setattr(serve, "plan_trip", lambda *a, **k: plan_trip(*a, llm=fake, **k))


def test_draft_is_saved_when_claude_fails_halfway(site, monkeypatch):
    claude(monkeypatch, [BROKEN_ITINERARY, LLMError("逾時")])
    status, body = site("/api/plan", default_request())
    assert status == 200
    record = load_plan(site.journals, Path(body["href"]).stem)
    assert record["status"] == "unresolved" and record["itinerary"]["stops"] == BROKEN_ITINERARY["stops"]


def test_failed_replan_keeps_the_old_plan(site, monkeypatch):
    save_plan(site.journals, "p1", BASE_REQUEST, {"itinerary": copy.deepcopy(VALID_ITINERARY)})
    before = load_plan(site.journals, "p1")
    claude(monkeypatch, [BROKEN_ITINERARY, LLMError("逾時")])
    status, body = site("/api/replan", {"plan_id": "p1"})
    assert status == 502 and "沒有改變" in body["error"]
    assert load_plan(site.journals, "p1") == before


def test_unexpected_error_gets_a_reply_and_frees_the_lock(site, monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("boom")

    monkeypatch.setattr(serve, "plan_trip", broken)
    for _ in range(2):  # the second one would be 429 if the lock was still held
        status, body = site("/api/plan", default_request())
        assert status == 500 and "終端機" in body["error"]


def test_rejects_other_sites_and_a_second_plan(site):
    assert site("/api/plan", default_request(), Origin="http://example.com")[0] == 403
    with serve.PLAN_LOCK:
        assert site("/api/plan", default_request())[0] == 429
