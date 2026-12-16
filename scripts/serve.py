"""在自己的電腦上開啟整個網站，規劃行程頁可以真的請 Claude 排行程

執行方式（在專案根目錄）：
    python3 scripts/serve.py              # 打開 http://127.0.0.1:8765/
    python3 scripts/serve.py --port 9000

排好的行程存到 journals/plans/，通過檢查的會順便做成一本手帳（沒有日記），出現在地球上
完整紀錄存到 runs/<時間>-web.json
只聽 127.0.0.1，不對外開放
"""

import argparse
import json
import sys
import threading
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from make_journal import JOURNAL_DIR, rebuild_atlas, save_journal  # noqa: E402
from planner.agent import plan_trip  # noqa: E402
from planner.data import load_places, load_transport  # noqa: E402
from planner.journal import build_journal  # noqa: E402
from planner.llm import LLMError  # noqa: E402
from planner.plan_page import default_title, parse_request, save_plan, write_plan_page  # noqa: E402

MAX_BODY = 16 * 1024
PLAN_LOCK = threading.Lock()  # one claude -p run at a time


def run_plan(request, places, transport):
    """排一次行程並存檔，回傳排好的行程頁連結"""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    result = plan_trip(request, places, transport)

    runs = ROOT / "runs"
    runs.mkdir(exist_ok=True)
    record = {"request": request, "max_revisions": 3, **result}
    (runs / f"{stamp}-web.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

    plan_id = f"{request['date']}-web-{stamp}"
    href = save_plan(JOURNAL_DIR, plan_id, request, result, places, transport)
    if result["status"] == "ok":
        journal = build_journal(request, result["itinerary"], places, plan_id, title=default_title(request))
        save_journal(journal)
        rebuild_atlas()
    write_plan_page(JOURNAL_DIR, places)
    return href


class Handler(SimpleHTTPRequestHandler):
    places = None
    transport = None

    def do_POST(self):
        if self.path != "/api/plan":
            return self.reply(404, {"error": "找不到這個網址"})
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            return self.reply(400, {"error": "需求太大或是空的"})
        try:
            form = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return self.reply(400, {"error": "需求不是 JSON"})
        request, error = parse_request(form, self.places)
        if error:
            return self.reply(400, {"error": error})
        if not PLAN_LOCK.acquire(blocking=False):
            return self.reply(429, {"error": "上一個行程還在排，請稍等"})
        try:
            href = run_plan(request, self.places, self.transport)
        except LLMError as e:
            return self.reply(502, {"error": f"Claude 沒有回應：{e}"})
        finally:
            PLAN_LOCK.release()
        self.reply(200, {"href": href})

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

    Handler.places, Handler.transport = load_places(), load_transport()
    write_plan_page(JOURNAL_DIR, Handler.places)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(Handler, directory=str(JOURNAL_DIR)))
    print(f"旅行地圖：http://127.0.0.1:{args.port}/   （Ctrl+C 結束）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
