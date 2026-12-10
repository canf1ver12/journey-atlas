"""唯一呼叫 claude -p 的地方

走使用者的 Claude 訂閱登入，所以：
- 不能用 --bare（bare mode 只認 API key）
- 在暫存資料夾執行，避免讀到專案的 CLAUDE.md
- 用 --system-prompt 換掉 Claude Code 預設的寫程式提示
- 用 --tools "" 關掉所有工具，只讓它回答
- 用 --json-schema 拿到驗證過的結構化輸出
"""

import json
import os
import shutil
import subprocess
import tempfile
import time

DEFAULT_MODEL = os.environ.get("JOURNEY_MODEL", "haiku")
DEFAULT_TIMEOUT_SEC = 240


class LLMError(Exception):
    pass


def call_claude(system_prompt, user_prompt, schema, model=None, retries=2, timeout=DEFAULT_TIMEOUT_SEC):
    """呼叫 claude -p，回傳 (structured_output, meta)

    結構化輸出缺少或解析失敗時會重試，最多 retries 次，還是失敗就丟出 LLMError
    meta 包含耗時、模型、嘗試次數，方便記錄到開發日誌和實驗結果
    """
    if shutil.which("claude") is None:
        raise LLMError("找不到 claude 指令，請確認 Claude Code 有安裝並且在 PATH 裡")

    model = model or DEFAULT_MODEL
    cmd = [
        "claude", "-p", user_prompt,
        "--system-prompt", system_prompt,
        "--tools", "",
        "--json-schema", json.dumps(schema, ensure_ascii=False),
        "--output-format", "json",
        "--no-session-persistence",
        "--model", model,
    ]

    last_problem = ""
    for attempt in range(1, retries + 2):
        start = time.time()
        try:
            with tempfile.TemporaryDirectory() as workdir:
                proc = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            last_problem = f"超過 {timeout} 秒沒有回應"
            continue
        seconds = round(time.time() - start, 1)

        if proc.returncode != 0:
            last_problem = f"結束代碼 {proc.returncode}：{(proc.stderr or proc.stdout).strip()[:300]}"
            continue

        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError:
            last_problem = "claude 的輸出不是 JSON"
            continue

        if data.get("is_error"):
            last_problem = f"claude 回報錯誤：{str(data.get('result'))[:300]}"
            continue

        structured = data.get("structured_output")
        if structured is None:
            last_problem = "回應裡沒有 structured_output"
            continue

        meta = {
            "seconds": seconds,
            "attempts": attempt,
            "model": list(data.get("modelUsage", {}).keys()) or [model],
        }
        return structured, meta

    raise LLMError(f"呼叫 Claude 失敗（試了 {retries + 1} 次）：{last_problem}")
