"""確認 Python 能透過 claude -p 呼叫 Claude 並拿到結構化 JSON

執行方式（在專案根目錄）：
    python3 scripts/check_claude_cli.py
"""

import json
import shutil
import subprocess
import tempfile
import time

SYSTEM_PROMPT = "你是旅遊行程規劃助手，只能用指定的 JSON 格式回答"

USER_PROMPT = (
    "2027-01-11 是星期幾？請另外推薦一個慕尼黑市中心的景點，"
    "並用一句繁體中文說明理由"
)

SCHEMA = {
    "type": "object",
    "properties": {
        "weekday": {"type": "string"},
        "place": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["weekday", "place", "reason"],
}


def main():
    if shutil.which("claude") is None:
        print("找不到 claude 指令，請先確認 Claude Code 有安裝並且在 PATH 裡")
        return

    cmd = [
        "claude", "-p", USER_PROMPT,
        "--system-prompt", SYSTEM_PROMPT,
        "--tools", "",
        "--json-schema", json.dumps(SCHEMA),
        "--output-format", "json",
        "--no-session-persistence",
        "--model", "haiku",
    ]

    # 在乾淨的暫存資料夾執行，避免讀到專案的 CLAUDE.md
    with tempfile.TemporaryDirectory() as workdir:
        start = time.time()
        proc = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, timeout=180)
        elapsed = time.time() - start

    print(f"耗時：{elapsed:.1f} 秒")
    print(f"結束代碼：{proc.returncode}")

    if proc.returncode != 0:
        print("stderr：", proc.stderr.strip())
        print("stdout：", proc.stdout.strip())
        return

    data = json.loads(proc.stdout)
    print("是否出錯：", data.get("is_error"))
    print("使用模型：", list(data.get("modelUsage", {}).keys()))
    print("結構化輸出：")
    print(json.dumps(data.get("structured_output"), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
