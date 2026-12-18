"""Shared crayon look for every page of the site."""

# Warm drawing paper: fine grain plus soft butter crayon strokes.
# Both textures are SVG noise inside data URIs, so no image files are needed.
_GRAIN = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='300' height='300'%3E"
    "%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='3' seed='11' "
    "stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 .40 0 0 0 0 .34 0 0 0 0 .26 0 0 0 .9 -.38'/%3E"
    "%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E"
)
_STROKES = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='600' height='600'%3E"
    "%3Cfilter id='s'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.006 .22' numOctaves='2' seed='4' "
    "stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 .89 0 0 0 0 .77 0 0 0 0 .43 0 0 0 1.6 -.72'/%3E"
    "%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23s)'/%3E%3C/svg%3E"
)

# CSS declarations, ready to drop inside a rule.
PAPER_BG = f"background-color: #F6F2E9; background-image: url(\"{_GRAIN}\"), url(\"{_STROKES}\");"

# Journal pages are toothier and warmer than the site background, like old sketchbook paper.
_PAGE_GRAIN = _GRAIN.replace("0 0 0 .9 -.38", "0 0 0 1.2 -.5")
_PAGE_STROKES = _STROKES.replace("0 0 0 1.6 -.72", "0 0 0 1.5 -.6")
PAGE_BG = f"background-color: #F5EBD4; background-image: url(\"{_PAGE_GRAIN}\"), url(\"{_PAGE_STROKES}\");"

# 蠟筆塗色的單選和多選按鈕，規劃行程表單和行程頁的決定都用這個
PICK_CSS = """  .picks { display: flex; flex-wrap: wrap; gap: 8px; }
  .pick input { position: absolute; opacity: 0; pointer-events: none; }
  .pick span { position: relative; isolation: isolate; display: inline-block; padding: 5px 14px 6px; cursor: pointer;
               font-size: 14px; border-radius: 10px 6px 11px 7px; transition: transform .12s; }
  .pick span::before { content: ""; position: absolute; inset: 0; z-index: -1; border-radius: inherit; opacity: 0;
                       background: var(--c, var(--cobalt)); filter: url(#cp-crayon); transition: opacity .12s; }
  .pick span::after { content: ""; position: absolute; inset: 0; z-index: -2; border-radius: inherit;
                      border: 2.5px solid #c9bb9f; filter: url(#cp-grainText); }
  .pick input:checked + span { color: #fff; }
  .pick input:checked + span::before { opacity: 1; }
  .pick input:checked + span::after { opacity: 0; }
  .pick input:focus-visible + span { outline: 2px solid var(--cobaltD); outline-offset: 2px; }
  .pick span:hover { transform: rotate(-1.5deg); }
"""

# 區塊標題的紙膠帶，跟手帳的紙膠帶一樣：淡色加白色斜條紋，用蠟筆濾鏡畫出毛邊
# 字寫在膠帶上，膠帶顏色調淡，再加一圈淡淡的底色，讓字看得清楚
TAPE_CSS = """  .tape { position: absolute; top: -14px; left: 12px; isolation: isolate; padding: 5px 24px 6px; color: var(--ink);
          font: 17px/1.1 "Gochi Hand", cursive; letter-spacing: .04em; transform: rotate(-2.5deg);
          text-shadow: 0 0 3px #fffdf6, 0 0 6px #fffdf6; }
  .tape::before { content: ""; position: absolute; inset: 0 -4px; z-index: -1; opacity: .92; filter: url(#cp-crayon);
                  background: repeating-linear-gradient(115deg, rgba(255,255,255,.45) 0 5px, transparent 5px 12px),
                              color-mix(in srgb, var(--tc, var(--olive)) 55%, #fff); }
"""

# 網頁呼叫本機 scripts/serve.py 的共用函式，失敗時說清楚是哪一種情況
API_JS = """async function apiPost(url, body) {
  if (location.protocol === "file:") throw new Error("直接打開檔案無法修改，請從本機伺服器 http://127.0.0.1:8765/ 開啟");
  let res;
  try {
    res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch (_) {
    throw new Error("連不上本機伺服器，請先執行 python3 scripts/serve.py");
  }
  const data = await res.json().catch(() => null);
  if (!data) throw new Error("目前是靜態網頁，只能看排好的行程");
  if (res.status === 404 && data.error === "找不到這個網址") throw new Error("本機伺服器是舊版，請重新啟動 scripts/serve.py");
  if (!res.ok) throw new Error(data.error || "沒有存成功");
  return data;
}
// same as apiPost, and while waiting shows what the local server is doing (GET api/progress) and the seconds so far
async function apiPostWatched(url, body, msg) {
  const started = Date.now(), progressUrl = url.replace(/api\\/[a-z]+$/, "api/progress");
  let text = msg.textContent, alive = true;
  const tick = async () => {
    try {
      const d = await (await fetch(progressUrl)).json();
      if (d.busy && d.text) text = d.text;
    } catch (_) {}
    if (!alive) return;
    msg.textContent = `${text}（${Math.round((Date.now() - started) / 1000)} 秒）`;
    setTimeout(tick, 1000);
  };
  if (location.protocol !== "file:") setTimeout(tick, 600);
  try {
    return await apiPost(url, body);
  } finally {
    alive = false;
  }
}
"""
