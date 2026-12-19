# journey-atlas：旅遊行程規劃 Agent（期末專案 MVP）

## 專案目的

驗證「LLM 排行程 + 程式檢查 + AI 檢查偏好 + 自動修正」能不能排出不超支、不撞開放時間的一日行程
這是「旅遊地圖、旅行規劃及手帳程式」構想的第一階段，多人投票、多日行程、手帳、知識庫都不在這一版

## 範圍（第一版）

- 城市：慕尼黑（München）、倫敦（London）、巴塞隆納（Barcelona）、雷克雅維克（Reykjavík）、里斯本（Lisboa）、斯德哥爾摩（Stockholm）、赫爾辛基（Helsinki）、阿姆斯特丹（Amsterdam）、布拉格（Praha）、蘇黎世（Zürich）、盧比安納（Ljubljana），加上冰島環島的維克（Vík）、米湖（Mývatn）、阿克雷里（Akureyri），還有波多（Porto）、辛特拉（Sintra）、羅瓦涅米（Rovaniemi）、琉森（Luzern）、布萊德（Bled）、庫倫洛夫（Český Krumlov），以及巴黎（Paris）、羅馬（Roma）、維也納（Wien）、布達佩斯（Budapest）、克拉科夫（Kraków）、雅典（Αθήνα）、哥本哈根（København）、奧斯陸（Oslo）、布魯塞爾（Bruxelles）、都柏林（Dublin）、杜布羅夫尼克（Dubrovnik）、塔林（Tallinn）、卑爾根（Bergen），共 33 個，清單在 `data/cities.json`
- 慕尼黑、倫敦、巴塞隆納以外的城市資料是 Claude 草擬（前 17 個依 2025 年以前的資料，再來 12 個依 2026 年上半年以前的資料，卑爾根是 2026-12-19 查官網和遊客中心的開放時間表），全部標 `verified: false`，要由使用者對照官網確認後才改成 true
- 行程長度：一天
- 使用者：一個人的偏好
- 景點資料：每個城市手動整理的 `data/<city>/places.json`，約 10 個景點，不呼叫外部地圖 API
- 交通資料：每個城市的 `data/<city>/transport.json`，單程票價和一日票價，沒有一日票的城市（盧比安納）`day_ticket` 是 null，每段都算單程票；冰島環島的維克和米湖沒有大眾運輸，`transit.label` 是「開車」，`fares.ride_name` 是「油錢和停車」，租車費不算在當天花費
- 金額：每個城市用當地幣別（歐元、英鎊、冰島克朗、瑞典克朗、捷克克朗、瑞士法郎、匈牙利福林、波蘭茲羅提、丹麥克朗、挪威克朗），欄位名稱不帶幣別，顯示格式在 `cities.json` 的 `currency`
- 可以排的日期範圍寫在 `cities.json` 的 `dates`（2026-12-01 到 2027-03-31），城市還沒整理休館資料的節日（12/24 到 12/26、1/1）不能排，由 `date_problem` 統一判斷。補了那天的 `closed_dates` 就會自動開放
- 開放時間以冬季（11 月到 3 月）為準；官網沒確認到的資料標 `verified: false`，`note` 寫清楚哪裡不確定
- 三餐和住宿：第一版只排時段和用預算估花費，不挑具體餐廳和旅館（之後擴充再加餐廳資料）
- 執行環境：使用者自己的 Mac，執行時的 LLM 透過 `claude -p` 呼叫（走 Claude Pro 訂閱，不使用付費 API key）

## 使用者輸入

| 欄位 | 說明 | 範例 |
|---|---|---|
| `city` | 城市 id，沒寫就是 `cities.json` 的預設城市（慕尼黑） | `london` |
| `date` | 旅行日期，用來算星期幾和公休日 | `2027-01-11` |
| `start_time` / `end_time` | 一天的活動時間範圍（含三餐） | `08:00` / `21:00` |
| `budget` | 當天總預算（門票 + 交通 + 三餐 + 住宿），當地幣別 | `180` |
| `breakfast_budget` | 早餐預算（早餐可以不吃），住宿有含早餐就填 0 | `10` |
| `lunch_budget` | 午餐預算 | `15` |
| `dinner_budget` | 晚餐預算 | `25` |
| `accommodation` | 當晚住宿費，不過夜就填 0 | `90` |
| `interests` | 興趣類別，可多選 | `["museum", "architecture"]` |
| `pace` | 步調：`relaxed` / `normal` / `packed` | `normal` |
| `must_visit` | 一定要去的景點 id | `["marienplatz"]` |
| `avoid` | 不想去的景點 id 或類別 | `["shopping"]` |
| `start_location` | 出發地點 | 預設是城市的 `default_start`，例如 Marienplatz |

## 成功標準

### 硬性限制（由 `planner/validator.py` 用純程式檢查，不准用 LLM）

1. 總花費（門票 + 交通 + 早餐 + 午餐 + 晚餐 + 住宿）不超過 `budget`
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
8. 只能使用該城市 `data/<city>/places.json` 裡的景點，不能出現資料裡沒有的地方

另外有兩種只給警告（warning）、不算錯誤的情況：景點停留時間少於建議時間的一半，以及兩站之間空檔超過 90 分鐘。空檔的規則也寫在排程和修正的 Prompt 裡，請 Claude 盡量做到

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

### 畫面規格

畫面的細節拆到 skill，改到相關檔案之前先讀：

| 要改的地方 | 先讀 |
|---|---|
| 一日行程頁、規劃行程頁、`scripts/serve.py` 的 API | `.claude/skills/plan-page-ui/SKILL.md` |
| 旅行手帳、地圖首頁、蠟筆貼紙 | `.claude/skills/journal-atlas-ui/SKILL.md` |

整個網站共用的原則：
- 統一用 crayon-pantry 蠟筆風格，每本手帳只靠主題色展現個性，不要把任何一趟旅行的風格當成整個網站的主軸
- 頁面上不放操作說明文字，也不放 emoji
- 網頁只送回選項的 id，要改什麼由伺服器重新計算；改過的行程一律由 validator 重新檢查
- 編輯和照片只存在使用者自己的瀏覽器，示範內容不放任何個人照片

### 範例日記的檢查（`planner/diary_check.py`，純程式）

跟排程一樣是「生成 → 檢查 → 修正」：`write_diary` 寫完先檢查，沒過就附上問題請 Claude 重寫，最多 2 次，交出問題最少的一版
- 每個景點都要寫到，不能有行程以外的景點，也不能提到同一座城市裡這天沒排的景點
- 提到幾點（誤差 15 分鐘）、待多久（誤差 30 分鐘）、早上或下午，要和那一站的時間對得上
- 重寫之後還是不對的句子拿掉，留給使用者自己寫，原因記在 `diary.removed`，重寫次數記在 `diary.rewrites`
- 資料裡沒有的地名、感受寫得像不像，程式看不出來

## 未來擴充（這一版不做）

- 不同身分的門票價格：學生、65 歲以上、兒童等。目前 `price` 只有成人全票，之後改成 `prices: {"adult": 10, "student": 9, ...}`，使用者輸入加上身分
- 具體的餐廳和旅館
- 多日行程、多人投票、多人共同編輯手帳、旅行知識庫
- 上傳票根或手帳照片，由 AI 辨識日期、地點、票價

### 軟性偏好（第 1 條由另一個 LLM 呼叫檢查，其他由程式檢查）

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
    偏好問題 = 程式檢查(步調、一定要去、不想去) + LLM 檢查(興趣)
    都沒有問題 → 結束
    草稿 = LLM 修正(草稿, 硬性錯誤, 偏好問題)
    修正前後一模一樣 → 沒有進展，提早停止
    （草稿和每次修正之後，都先做程式微調再檢查）
    Claude 中途失敗 → 停在這裡
交出歷次最好的一版（先比硬性錯誤數，再比偏好問題數）
還有問題 → 列出無法解決的衝突，交給使用者決定，不假裝完美
```

實作上的取捨（`planner/agent.py`）：
- 有硬性錯誤的那一輪先不做偏好檢查，直接修正，省一次 Claude 呼叫
- 一定要去的景點當天休館這種客觀的矛盾，在呼叫 Claude 之前就由程式找出來，不交給 Claude 判斷
- 步調、一定要去、不想去數得出來，由 `check_countable_preferences` 用程式檢查，只有興趣問 Claude。Claude 沒給結果時重問一次，還是沒有就列給使用者，不當作通過。沒選興趣或已經接受就不問
- 修正有可能越改越糟，所以交出歷次最好的一版，`best_revision` 記下是第幾次修正
- 草稿排好之後 Claude 才失敗，保留目前最好的一版（`stop_reason` 是 `llm_error`）；重排存好的行程時失敗，原本的行程不變
- 偏好檢查員會拿到「當天有開的景點」清單，建議替換的景點只能從裡面選
- 移動時間表由程式事先算好放進 Prompt，扮演「查距離的工具」，因為 `claude -p` 關掉了工具
- `max_revisions=0` 代表只生成一次不修正
- 程式微調（`planner/tune.py`，純程式）：解決差幾分鐘的時間衝突、超過 90 分鐘的空檔、停留不到建議一半的景點。依序試只改時間、把一個景點移到空檔、在步調上限內加排一個符合興趣的景點，每種改法都交給 validator 檢查，比原本好才採用。室外景點不移到日落後（`daylight` 依經緯度計算）。動過的行程重點會拿掉說錯的，補上程式的說明，做了什麼記在 `tuned`
- 微調之後還有景點停留太短，就請 Claude 修正一次，改不了只留下提醒，不算沒通過
- `max_revisions=0` 和 `with_tools=False` 的對照組不做微調；實驗的草稿錯誤是微調之前檢查的
- 存好的行程用 `scripts/tune_plans.py` 微調，使用者決定過或手動改過的不動，微調過的 `build_site.py` 不會蓋掉
- 實驗（`scripts/run_experiment.py`）每個情境只跑一次迴圈，第一份草稿就是「只生成一次」的對照組，不用另外呼叫，省一半額度
- 測試用假的 LLM（`tests/test_agent.py`），不會用到訂閱額度

## 專案結構

```
.
├── AGENTS.md               # 專案規格和開發規則（主手冊）
├── CLAUDE.md               # 只有一行 @AGENTS.md
├── .claude/skills/         # 畫面規格：plan-page-ui、journal-atlas-ui
├── data/
│   ├── cities.json          # 城市清單、幣別、預設出發地點和預算
│   └── <city>/              # 每個城市的 places.json（景點）和 transport.json（交通票價）
├── planner/
│   ├── data.py              # 讀取城市和景點資料、時間換算、金額格式
│   ├── llm.py               # 唯一呼叫 claude -p 的地方
│   ├── prompts.py           # 排程、偏好檢查、修正的 Prompt 和 JSON Schema
│   ├── validator.py         # 硬性限制檢查（純程式）
│   ├── agent.py             # 排程、偏好檢查、修正的迴圈
│   ├── decisions.py         # 把「需要你決定」的問題變成可以選的選項（純程式）
│   ├── swaps.py             # 換景點和雨天備案（純程式，換完交給 validator 檢查）
│   ├── tune.py              # 程式微調：時間衝突、太長的空檔、太短的停留（純程式）
│   ├── ics.py               # 匯出行事曆檔
│   ├── style.py             # 共用的蠟筆紙底紋和選項按鈕樣式
│   ├── render.py            # 輸出地圖加時間軸的 HTML（Leaflet + OpenStreetMap）
│   ├── journal.py           # 行程變手帳頁、請 Claude 寫範例日記
│   ├── diary_check.py       # 範例日記的程式檢查：景點和時間要和行程對得上（純程式）
│   ├── atlas.py             # 旅行地圖首頁（所有手帳的足跡）
│   ├── plan_page.py         # 規劃行程頁（表單、排過的行程清單）和行程存檔
│   ├── templates/           # journal.html、atlas.html 的版型
│   └── travel.py            # 移動時間估算
├── examples/                # 使用者需求範例
├── runs/                    # 每次執行的完整紀錄（不進 git）
├── experiments/
│   ├── scenarios.json       # 6 個有陷阱的測試情境（慕尼黑）
│   ├── scenarios_cities.json # 倫敦和巴塞隆納的驗證情境，不要看著結果調 Prompt
│   └── results/             # 每次實驗的 summary.md 和 raw.json
├── tests/                   # pytest
├── scripts/
│   ├── check_claude_cli.py  # 確認 claude -p 能用（手動執行的檢查工具用 check_ 開頭，不要用 test_）
│   ├── run_plan.py          # 排一次行程，輸出紀錄 JSON 和地圖 HTML
│   ├── run_experiment.py    # 跑 6 個情境的實驗
│   ├── render_run.py        # 把跑過的結果重新畫成 HTML，不花訂閱額度
│   ├── make_journal.py      # 把行程做成手帳頁，並更新 journals/index.html
│   ├── build_site.py        # 重新產生整個網站（行程頁、手帳、規劃頁、首頁），不花訂閱額度
│   ├── tune_plans.py        # 對已經排好的行程做程式微調，並更新手帳，不花訂閱額度
│   └── serve.py             # 本機伺服器，網頁上的規劃行程表單會呼叫 claude -p
├── journals/                # 整個網站：index.html 地圖首頁、plan.html 規劃行程、plans/ 一日行程頁、其他是手帳
└── devlog/                  # 開發日誌和截圖（作業註二用，不進 git）
```

## 開發規則

- `validator.py` 只能用純程式邏輯，不准呼叫 LLM，因為它是整個系統的裁判
- 所有 LLM 呼叫都要透過 `planner/llm.py`，不要在其他檔案直接呼叫 `claude`
- 呼叫 `claude -p` 時：
  - 不要用 `--bare`，因為 bare mode 不會讀取訂閱登入，只能用 API key
  - 在專案以外的乾淨暫存資料夾執行，避免讀到這份規則
  - 用 `--system-prompt` 取代預設提示，用 `--tools ""` 關掉工具，用 `--json-schema` 要求結構化輸出
  - 用 `--no-session-persistence`，不要留下一堆 session
- LLM 回傳的 JSON 解析失敗時要重試，最多 2 次
- 使用者偏好一律從輸入讀取，不要寫死任何人的偏好
- 時間用 `HH:MM` 字串，金額用該城市的當地幣別，畫面上的金額一律用 `money()` 格式化
- 純邏輯（validator、Prompt、agent、render）由呼叫的地方傳入 `places, transport`；存檔和網站這層（plan_page、serve、build_site）用 `city_data(request)` 依行程的城市讀資料
- 舊紀錄的 `budget_eur` 等欄位由 `normalize_request` 轉成現在的名稱
- 改到 validator、agent 或 diary_check 邏輯時要補 pytest 測試
- 介面和輸出文字用繁體中文、台灣用語
- commit 訊息遵守 Conventional Commits
- 每次 AI 協助產生程式或 Prompt，都要在 `devlog/devlog.md` 留紀錄
