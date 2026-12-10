# journey-atlas：旅遊行程規劃 Agent（期末專案 MVP）

## 專案目的

驗證「LLM 排行程 + 程式檢查 + AI 檢查偏好 + 自動修正」能不能排出不超支、不撞開放時間的一日行程
這是「旅遊地圖、旅行規劃及手帳程式」構想的第一階段，多人投票、多日行程、手帳、知識庫都不在這一版

## 範圍（第一版）

- 城市：慕尼黑（München）
- 行程長度：一天
- 使用者：一個人的偏好
- 景點資料：手動整理的 `data/places.json`，約 10 個景點，不呼叫外部地圖 API
- 三餐和住宿：第一版只排時段和用預算估花費，不挑具體餐廳和旅館（之後擴充再加餐廳資料）
- 執行環境：使用者自己的 Mac，執行時的 LLM 透過 `claude -p` 呼叫（走 Claude Pro 訂閱，不使用付費 API key）

## 使用者輸入

| 欄位 | 說明 | 範例 |
|---|---|---|
| `date` | 旅行日期，用來算星期幾和公休日 | `2027-01-11` |
| `start_time` / `end_time` | 一天的活動時間範圍（含三餐） | `08:00` / `21:00` |
| `budget_eur` | 當天總預算（門票 + 交通 + 三餐 + 住宿） | `180` |
| `breakfast_budget_eur` | 早餐預算（早餐可以不吃），住宿有含早餐就填 0 | `10` |
| `lunch_budget_eur` | 午餐預算 | `15` |
| `dinner_budget_eur` | 晚餐預算 | `25` |
| `accommodation_eur` | 當晚住宿費，不過夜就填 0 | `90` |
| `interests` | 興趣類別，可多選 | `["museum", "architecture"]` |
| `pace` | 步調：`relaxed` / `normal` / `packed` | `normal` |
| `must_visit` | 一定要去的景點 id | `["marienplatz"]` |
| `avoid` | 不想去的景點 id 或類別 | `["shopping"]` |
| `start_location` | 出發地點 | 預設 Marienplatz |

## 成功標準

### 硬性限制（由 `planner/validator.py` 用純程式檢查，不准用 LLM）

1. 總花費（門票 + 交通 + 早餐 + 午餐 + 晚餐 + 住宿）不超過 `budget_eur`
2. 每個景點的抵達和離開時間都在當天開放時間內
3. 景點公休日不排
4. 前一站離開時間 + 移動時間 ≤ 下一站抵達時間（不重疊）
5. 整天行程在 `start_time` 到 `end_time` 之間
6. 三餐都要排進行程，而且在合理的時段內：
   - 早餐：07:00 到 10:00 之間，至少 30 分鐘
   - 午餐：11:30 到 14:30 之間，至少 45 分鐘
   - 晚餐：17:30 到 21:00 之間，至少 60 分鐘
   - 早餐可以不吃，不強制，有排才檢查時段和算早餐費
   - 午餐和晚餐一定要吃，活動時間排不下時會被判定缺少該餐，並提示要調整出發或結束時間
   - 沒排的餐不算餐費
   - 用餐地點視為在前一個景點附近，用餐前後不另外算移動時間
7. 同一個景點不重複
8. 只能使用 `data/places.json` 裡的景點，不能出現資料裡沒有的地方

另外有兩種只給警告（warning）、不算錯誤的情況：景點停留時間少於建議時間的一半，以及兩站之間空檔超過 90 分鐘

### 行程格式（LLM 輸出、validator 輸入）

```json
{
  "date": "2027-01-12",
  "stops": [
    {"type": "meal", "meal": "breakfast", "start": "08:00", "end": "08:30"},
    {"type": "place", "place_id": "frauenkirche", "start": "08:40", "end": "09:10"}
  ],
  "highlights": ["先逛舊城區的教堂，走路就到", "王宮排在開館後，避開人潮"]
}
```

`highlights` 是 2 到 4 點條列的安排理由，每點 25 字以內，不重複時間和花費數字（畫面上已經有）

### 輸出頁面（`planner/render.py`）

- 每個景點都要有 Google 地圖連結（用德文名稱加 München 搜尋）
- 要買票的景點先寫出門票價格，有官方購票網站就附連結，沒有就寫 `ticket_note` 或「現場購票」，免費的寫「免費」
- 花費明細下面的行程重點用條列，不用整段文字

## 未來擴充（這一版不做）

- 不同身分的門票價格：學生、65 歲以上、兒童等。目前 `price_eur` 只有成人全票，之後改成 `prices: {"adult": 10, "student": 9, ...}`，使用者輸入加上身分
- 具體的餐廳和旅館
- 多日行程、多人投票、旅行手帳、旅行知識庫

### 軟性偏好（由另一個 LLM 呼叫檢查）

1. 景點類別符合 `interests`
2. 景點數量符合 `pace`（relaxed 2 到 3 個、normal 3 到 4 個、packed 5 個以上）
3. `must_visit` 全部都有排
4. `avoid` 都沒有出現

## 流程

```
需求矛盾 = 程式檢查(使用者輸入)        # 例如一定要去的景點當天休館
草稿 = LLM 排程(使用者輸入, 景點資料)
重複最多 3 輪:
    硬性錯誤 = validator 檢查(草稿)
    偏好問題 = LLM 偏好檢查(草稿, 使用者輸入)
    都沒有問題 → 結束
    草稿 = LLM 修正(草稿, 硬性錯誤, 偏好問題)
    修正前後一模一樣 → 沒有進展，提早停止
還有問題 → 列出無法解決的衝突，交給使用者決定，不假裝完美
```

實作上的取捨（`planner/agent.py`）：
- 有硬性錯誤的那一輪先不做偏好檢查，直接修正，省一次 Claude 呼叫
- 一定要去的景點當天休館這種客觀的矛盾，在呼叫 Claude 之前就由程式找出來，不交給 Claude 判斷
- 偏好檢查員要對 4 條偏好各回報 pass，是否全部通過由程式判斷，不看 Claude 自己的總結
- 偏好檢查員會拿到「當天有開的景點」清單，建議替換的景點只能從裡面選
- 移動時間表由程式事先算好放進 Prompt，扮演「查距離的工具」，因為 `claude -p` 關掉了工具
- `max_revisions=0` 代表只生成一次不修正
- 實驗（`scripts/run_experiment.py`）每個情境只跑一次迴圈，第一份草稿就是「只生成一次」的對照組，不用另外呼叫，省一半額度
- 測試用假的 LLM（`tests/test_agent.py`），不會用到訂閱額度

## 專案結構

```
.
├── CLAUDE.md
├── data/places.json         # 手動整理的景點資料
├── planner/
│   ├── data.py              # 讀取資料、時間換算
│   ├── llm.py               # 唯一呼叫 claude -p 的地方
│   ├── prompts.py           # 排程、偏好檢查、修正的 Prompt 和 JSON Schema
│   ├── validator.py         # 硬性限制檢查（純程式）
│   ├── agent.py             # 排程、偏好檢查、修正的迴圈
│   ├── render.py            # 輸出地圖加時間軸的 HTML（Leaflet + OpenStreetMap）
│   └── travel.py            # 移動時間估算
├── examples/                # 使用者需求範例
├── runs/                    # 每次執行的完整紀錄（不進 git）
├── experiments/
│   ├── scenarios.json       # 6 個有陷阱的測試情境
│   └── results/             # 每次實驗的 summary.md 和 raw.json
├── tests/                   # pytest
├── scripts/
│   ├── check_claude_cli.py  # 確認 claude -p 能用（手動執行的檢查工具用 check_ 開頭，不要用 test_）
│   ├── run_plan.py          # 排一次行程，輸出紀錄 JSON 和地圖 HTML
│   ├── run_experiment.py    # 跑 6 個情境的實驗
│   └── render_run.py        # 把跑過的結果重新畫成 HTML，不花訂閱額度
└── devlog/                  # 開發日誌和截圖（作業註二用，不進 git）
```

## 開發規則

- `validator.py` 只能用純程式邏輯，不准呼叫 LLM，因為它是整個系統的裁判
- 所有 LLM 呼叫都要透過 `planner/llm.py`，不要在其他檔案直接呼叫 `claude`
- 呼叫 `claude -p` 時：
  - 不要用 `--bare`，因為 bare mode 不會讀取訂閱登入，只能用 API key
  - 在專案以外的乾淨暫存資料夾執行，避免讀到這份 CLAUDE.md
  - 用 `--system-prompt` 取代預設提示，用 `--tools ""` 關掉工具，用 `--json-schema` 要求結構化輸出
  - 用 `--no-session-persistence`，不要留下一堆 session
- LLM 回傳的 JSON 解析失敗時要重試，最多 2 次
- 使用者偏好一律從輸入讀取，不要寫死任何人的偏好
- 時間用 `HH:MM` 字串，金額用歐元
- 改到 validator 或 agent 邏輯時要補 pytest 測試
- 介面和輸出文字用繁體中文、台灣用語
- commit 訊息遵守 Conventional Commits
- 每次 AI 協助產生程式或 Prompt，都要在 `devlog/devlog.md` 留紀錄
