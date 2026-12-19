"""在自己的電腦上開啟整個網站，規劃行程頁可以真的請 Claude 排行程

執行方式（在專案根目錄）：
    python3 scripts/serve.py              # 打開 http://127.0.0.1:8765/
    python3 scripts/serve.py --port 9000

排好的行程存到 journals/plans/，並且開一本手帳（沒有日記），出現在地球上
行程頁上「需要你決定」的選擇、「修改行程」「重新排」「改用雨天行程」和「改回沒下雨的行程」也由這裡處理，只有重排才會呼叫 Claude
排程中可以用 GET /api/progress 看進行到哪一步
改過的行程會一起更新同一本手帳、地圖首頁和規劃行程頁的清單
完整紀錄存到 runs/<時間>-web.json
只聽 127.0.0.1，不對外開放
"""

import argparse
import json
import sys
import threading
import traceback
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from make_journal import JOURNAL_DIR, journal_of, rebuild_atlas, sync_journal  # noqa: E402
from planner.agent import plan_trip, step_progress  # noqa: E402
from planner.data import city_data  # noqa: E402
from planner.llm import LLMError  # noqa: E402
from planner.plan_page import (  # noqa: E402
    decide, edit_plan, load_plan, parse_request, plan_result, rain_swap, rain_undo, replan_plan, save_plan,
    write_plan_page)

MAX_BODY = 16 * 1024
PLAN_LOCK = threading.Lock()  # one claude -p run at a time
PROGRESS = {"busy": False, "text": ""}  # what the running plan is doing, read by GET /api/progress


def ask_claude(request, accepted_rules=()):
    """請 Claude 排一次行程，景點和交通資料看需求的城市，完整紀錄存到 runs/"""
    places, transport = city_data(request)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    PROGRESS.update(busy=True, text="Claude 排草稿中")
    try:
        result = plan_trip(request, places, transport, accepted_rules=accepted_rules,
                           on_step=lambda entry: PROGRESS.update(text=step_progress(entry)))
    finally:
        PROGRESS.update(busy=False, text="")
    runs = ROOT / "runs"
    runs.mkdir(exist_ok=True)
    record = {"request": request, "max_revisions": 3, **result}
    (runs / f"{stamp}-web.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return stamp, result


def run_plan(request):
    """排一次行程、開一本手帳，回傳排好的行程頁連結"""
    stamp, result = ask_claude(request)
    plan_id = f"{request['date']}-web-{stamp}"
    href = save_plan(JOURNAL_DIR, plan_id, request, plan_result(result))
    sync_journal(plan_id)
    rebuild_atlas()
    write_plan_page(JOURNAL_DIR)
    return href


def update_plan(body, change):
    """改同一份行程，再一起更新手帳、地圖首頁和規劃行程頁，回傳 (連結, None) 或 (None, 錯誤訊息)

    change(plan_id) 回傳 (紀錄, 錯誤訊息)
    """
    plan_id = body.get("plan_id") if isinstance(body, dict) else None
    if load_plan(JOURNAL_DIR, plan_id) is None:
        return None, "找不到這份行程"
    journal = journal_of(plan_id)  # look it up before the stops change
    _, error = change(plan_id)
    if error:
        return None, error
    sync_journal(plan_id, journal)
    rebuild_atlas()
    write_plan_page(JOURNAL_DIR)
    return f"plans/{plan_id}.html", None


def replan_claude(request, accepted_rules):
    """重排已經存好的行程：Claude 中途失敗就不換掉原本的行程，沒排完的草稿留在 runs/"""
    _, result = ask_claude(request, accepted_rules)
    if result["stop_reason"] == "llm_error":
        raise LLMError(f"原本的行程沒有改變。{result['llm_error']}")
    return result


def run_update(path, body):
    """/api/decide、/api/edit、/api/replan、/api/rain、/api/rain-undo"""
    claude = replan_claude
    if path == "/api/decide":
        return update_plan(body, lambda pid: decide(JOURNAL_DIR, pid, body.get("choices"), claude))
    if path == "/api/edit":
        return update_plan(body, lambda pid: edit_plan(JOURNAL_DIR, pid, body.get("stops")))
    if path == "/api/rain":
        return update_plan(body, lambda pid: rain_swap(JOURNAL_DIR, pid))
    if path == "/api/rain-undo":
        return update_plan(body, lambda pid: rain_undo(JOURNAL_DIR, pid))
    return update_plan(body, lambda pid: replan_plan(JOURNAL_DIR, pid, claude))


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/progress":
            return self.reply(200, dict(PROGRESS))
        super().do_GET()

    def do_POST(self):
        if self.path not in ("/api/plan", "/api/decide", "/api/edit", "/api/replan", "/api/rain", "/api/rain-undo"):
            return self.reply(404, {"error": "找不到這個網址"})
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{self.headers.get('Host')}":
            return self.reply(403, {"error": "只接受從這個網站送出的需求"})
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            return self.reply(400, {"error": "需求太大或是空的"})
        try:
            body = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return self.reply(400, {"error": "需求不是 JSON"})
        request = error = None
        if self.path == "/api/plan":
            request, error = parse_request(body)
            if error:
                return self.reply(400, {"error": error})
        if not PLAN_LOCK.acquire(blocking=False):
            return self.reply(429, {"error": "上一個行程還在排，請稍等"})
        try:
            if request:
                href = run_plan(request)
            else:
                href, error = run_update(self.path, body)
        except LLMError as e:
            return self.reply(502, {"error": f"Claude 沒有回應：{e}"})
        except Exception:  # without a reply the page would say the server is not running
            traceback.print_exc()
            return self.reply(500, {"error": "本機伺服器出錯了，詳細原因在執行 serve.py 的終端機"})
        finally:
            PLAN_LOCK.release()
        if error:
            return self.reply(400, {"error": error})
        self.reply(200, {"href": href})

    def log_message(self, format, *args):
        if not self.path.startswith("/api/progress"):  # polled every second while planning
            super().log_message(format, *args)

    def reply(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    write_plan_page(JOURNAL_DIR)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(Handler, directory=str(JOURNAL_DIR)))
    print(f"旅行地圖：http://127.0.0.1:{args.port}/   （Ctrl+C 結束）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
