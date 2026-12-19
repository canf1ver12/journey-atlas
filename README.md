# journey-atlas

用 LLM 排歐洲 33 個城市和小鎮的一日行程，再由程式檢查預算、開放時間和三餐時段，用 AI 檢查偏好，有問題就自動修正，排好的行程會做成蠟筆風的旅行手帳，放在 3D 地球首頁上

這個專案想驗證「LLM 排行程、程式檢查、AI 檢查偏好、自動修正」能不能排出不超支、不撞開放時間的一日行程

## 功能 (Features)

- 選城市（慕尼黑、倫敦、巴塞隆納、雷克雅維克、里斯本、斯德哥爾摩、赫爾辛基、阿姆斯特丹、布拉格、蘇黎世、盧比安納，冰島環島的維克、米湖、阿克雷里，還有波多、辛特拉、羅瓦涅米、琉森、布萊德、庫倫洛夫，以及巴黎、羅馬、維也納、布達佩斯、克拉科夫、雅典、哥本哈根、奧斯陸、布魯塞爾、都柏林、杜布羅夫尼克、塔林、卑爾根），金額用當地幣別，沒有大眾運輸的冰島小鎮改算開車，輸入日期、活動時間、預算、興趣、步調、一定要去和不想去的景點，請 Claude 排出一日行程
- 硬性限制由 `planner/validator.py` 用純程式檢查：總花費、開放時間、公休日、移動時間、三餐時段、景點不重複、只能用資料裡的景點
- 步調、一定要去、不想去由程式檢查，興趣由另一個 Claude 呼叫檢查，有問題最多自動修正 3 輪，交出其中最好的一版
- 差幾分鐘的時間衝突、超過 90 分鐘的空檔、太短的停留先由程式微調：改時間、移動景點，或在步調上限內加排一個符合興趣的景點，不用再呼叫 Claude
- 可以排 2026-12-01 到 2027-03-31，城市還沒整理休館資料的節日（12/24 到 12/26、1/1）不能選
- 修不好的地方列在「需要你決定」，可以直接選：換日期、加預算、改步調、放棄景點、接受現況
- 景點不符合興趣時，可以一鍵把它換成符合興趣的景點，由程式換進同一個時段並重新檢查，不用再呼叫 Claude；換了會超支的話會寫出預算要加到多少
- 雨天備案：行程有室外景點時，程式算出可以換成哪個室內景點，在本機可以一鍵改用雨天行程，也可以改回沒下雨的行程
- 規劃行程頁選了日期和一定要去的景點，當天休館的景點馬上標出來，不用等 Claude 排完才知道
- 排行程時網頁即時顯示進行到哪一步（排草稿、程式檢查、偏好檢查、修正）和經過幾秒
- 排好的行程可以手動修改（增刪景點和三餐、改時間）或請 Claude 重新排，手帳、地圖首頁會一起更新
- 一日行程頁：Leaflet 地圖、時間軸、門票價格和購票網站、Google 地圖連結、花費明細
- 「加到行事曆」下載 `.ics` 檔，每一站變成一個行程，時間用城市的時區
- 旅行手帳：攤開的書，可以拖曳貼紙、寫日記、放照片、換主題色，編輯只存在自己的瀏覽器；手機上一次顯示一頁
- 範例日記由 Claude 寫，程式檢查提到的景點和時間有沒有和行程對上，沒過就重寫，最多 2 次，還是不對的句子會拿掉
- 地圖首頁：MapLibre GL JS 的 3D 地球，用蠟筆旗子標出去過的城市和景點，下方有時間軸，滑過去會浮出行程標題、城市和日期；可以用關鍵字搜尋手帳，選了會飛過去並打開側邊欄

## 資料來源與限制

- 33 個城市裡，倫敦和巴塞隆納的景點都對照過官網，慕尼黑對照了 10 個裡的 5 個，倫敦的交通票價還沒對照
- 其他 30 個城市的開放時間和票價由 Claude 整理，還沒人工核對，可能有錯，出發前請再看官網。哪一筆還沒核對、資料從哪裡來，寫在 `data/<city>/` 的 `verified`、`note`、`source`
- 規劃行程頁最下面和每一頁行程的頁尾都有寫這件事，數字直接從資料檔算
- 移動時間用直線距離估算，沒有接地圖 API

## 使用技術 (Tech Stack)

- Python 3.12（伺服器和網站產生只用內建套件）
- Claude Code CLI（`claude -p`），走 Claude 訂閱登入，不使用 API key
- 模型：Claude Haiku 5.5（`claude-haiku-5-5`），排程、偏好檢查、修正、寫範例日記預設都用這個模型，可以用 `JOURNEY_MODEL` 換掉。`experiments/results/` 的實驗紀錄都是用這個模型跑的，每次呼叫的模型名稱記在紀錄的 `meta.model`
- pytest（測試）
- Leaflet 1.9.4、MapLibre GL JS 5、OpenStreetMap 圖磚（網頁從 CDN 載入）

## 安裝與執行 (Getting Started)

### 環境需求

- Python 3.12
- 已經登入的 Claude Code CLI（要請 Claude 排行程時才需要，只看已經排好的行程不需要）

### 安裝步驟

```bash
git clone https://github.com/canf1ver12/journey-atlas.git
cd journey-atlas
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

`requirements.txt` 只有 pytest，執行網站本身不需要安裝任何套件

確認 Python 能透過 `claude -p` 拿到結構化輸出：

```bash
python3 scripts/check_claude_cli.py
```

### 環境變數

| 變數名稱 | 說明 | 範例 |
|---|---|---|
| `JOURNEY_MODEL` | `claude -p` 使用的模型，不設定時是 `haiku` | `sonnet` |

### 啟動

```bash
python3 scripts/serve.py
```

用瀏覽器打開 http://127.0.0.1:8765/ ，按 Ctrl+C 結束，要換連接埠可以加 `--port 9000`

伺服器只聽 `127.0.0.1`，不對外開放

規劃行程、需要你決定、修改行程、重新排都要從這個網址進去才能用；直接打開 HTML 檔案或放在 GitHub Pages 這類靜態網站上，只能看已經排好的行程

更新程式之後要重新啟動 `serve.py`，不然網頁會顯示「本機伺服器是舊版」

### 發布到 GitHub Pages

`.github/workflows/pages.yml` 會在 `main` 的 `journals/` 有變動時，把整個網站發布到 GitHub Pages：

1. 在 GitHub 的 Settings > Pages，把 Source 設成 GitHub Actions（只要設定一次）
2. 在本機用 `python3 scripts/build_site.py` 或 `scripts/serve.py` 更新 `journals/`，commit 之後合併進 `main`
3. 網址是 https://canf1ver12.github.io/journey-atlas/

GitHub Pages 是靜態網站，可以看地圖首頁、一日行程、雨天備案、手帳，也可以下載行事曆檔；規劃行程、需要你決定、修改行程、重新排、改用雨天行程、改回沒下雨的行程要在本機的 `scripts/serve.py` 才能用

手帳的編輯和照片只存在看的人自己的瀏覽器

## 使用方式 (Usage)

### 從網頁排行程

1. 在地圖首頁按「規劃行程」
2. 填好日期、時間、預算、興趣、步調，按「排行程」，等 Claude 排完會跳到一日行程頁
3. 有「需要你決定」的話，選好之後按「就這樣決定」或「重新排行程」
4. 想自己調整就按「修改行程」，改完按「儲存修改」，想讓 Claude 再排一次就按「重新排」
5. 怕下雨的話，看行程頁下方的「下雨的話」，按「改用雨天行程」換成室內景點，想恢復就按「改回沒下雨的行程」
6. 按「加到行事曆」下載 `.ics` 檔，用手機或電腦的行事曆打開
7. 每份行程都會開一本手帳，從行程頁的「回到手帳」或首頁的「進入手帳」打開

### 從命令列

```bash
# 排一次行程，紀錄存到 runs/
python3 scripts/run_plan.py examples/request_basic.json

# 只生成一次，不修正
python3 scripts/run_plan.py examples/request_basic.json --max-revisions 0

# 跑 experiments/scenarios.json 的測試情境
python3 scripts/run_experiment.py
python3 scripts/run_experiment.py --only s1 s3

# 跑倫敦和巴塞隆納的驗證情境，每個跑 3 次
python3 scripts/run_experiment.py --scenarios experiments/scenarios_cities.json --reps 3

# 把跑過的結果重新畫成 HTML，不花訂閱額度
python3 scripts/render_run.py experiments/results/20261210-145815/raw.json

# 把行程做成手帳，加 --diary 會請 Claude 寫範例日記，程式檢查沒過會重寫，每本花 1 到 3 次額度
python3 scripts/make_journal.py experiments/results/20261210-145815/raw.json --diary

# 重新產生整個網站（journals/），不花訂閱額度
python3 scripts/build_site.py

# 對已經排好的行程做程式微調，並更新手帳，不花訂閱額度
python3 scripts/tune_plans.py
```

需求的格式可以參考 `examples/request_basic.json`，`city` 是 `data/cities.json` 裡的城市 id，例如 `munich`、`london`、`paris`，金額用該城市的當地幣別：

```json
{
  "city": "munich",
  "date": "2027-01-12",
  "start_time": "08:00",
  "end_time": "21:00",
  "budget": 180,
  "breakfast_budget": 10,
  "lunch_budget": 15,
  "dinner_budget": 25,
  "accommodation": 90,
  "interests": ["museum", "art", "history"],
  "pace": "normal",
  "must_visit": ["residenz"],
  "avoid": ["technology"],
  "start_location": "marienplatz"
}
```

## 專案結構 (Project Structure)

```
.
├── data/                 # cities.json（城市和幣別），每個城市一個資料夾放景點和交通票價
├── planner/
│   ├── llm.py            # 唯一呼叫 claude -p 的地方
│   ├── prompts.py        # 排程、偏好檢查、修正的 Prompt 和 JSON Schema
│   ├── validator.py      # 硬性限制檢查（純程式，不呼叫 LLM）
│   ├── agent.py          # 排程、偏好檢查、修正的迴圈
│   ├── decisions.py      # 把「需要你決定」的問題變成選項（純程式）
│   ├── swaps.py          # 換景點和雨天備案（純程式，換完交給 validator 檢查）
│   ├── tune.py           # 程式微調：時間衝突、太長的空檔、太短的停留（純程式）
│   ├── ics.py            # 匯出行事曆檔
│   ├── render.py         # 一日行程頁
│   ├── plan_page.py      # 規劃行程頁、行程存檔、手動修改和重排
│   ├── journal.py        # 行程變手帳頁、請 Claude 寫範例日記
│   ├── diary_check.py    # 範例日記的程式檢查（純程式）
│   ├── atlas.py          # 地圖首頁
│   ├── style.py          # 共用的蠟筆紙底紋、紙膠帶、按鈕樣式
│   ├── travel.py         # 移動時間估算
│   └── templates/        # journal.html、atlas.html、crayon-stickers.js
├── scripts/              # 執行、實驗、產生網站、本機伺服器
├── examples/             # 使用者需求範例
├── experiments/          # 測試情境和實驗結果
├── journals/             # 產生出來的整個網站（地圖首頁、規劃行程、一日行程、手帳）
├── design/               # 設計草稿頁面
├── tests/                # pytest
├── .github/workflows/    # 發布 journals/ 到 GitHub Pages
├── .claude/skills/       # 畫面規格，改到相關頁面時才讀
├── AGENTS.md             # 專案規格和開發規則
└── CLAUDE.md             # 只有一行 @AGENTS.md
```

`runs/`（每次執行的完整紀錄）和 `devlog/`（開發日誌）不放進 git

## 測試 (Testing)

```bash
.venv/bin/pytest
```

測試用假的 LLM，不會呼叫 Claude，也不會用到訂閱額度

## 授權 (License)

Copyright (c) 2026 canf1ver12. All rights reserved.

本專案著作權歸作者所有，僅開放個人非商業使用，完整條款見 [LICENSE](LICENSE)

- 允許：個人以非商業目的下載、閱讀、執行、學習，以及在自己的裝置上修改
- 禁止：商業用途、重新散布或公開發布（含修改版本）、作為自己的作業或作品繳交
- 其他用途請先取得作者書面同意

下列第三方資源不包含在 repo 裡，由網頁從網路載入，各自依原授權使用：

- 字型（Google Fonts）
  - SIL Open Font License 1.1：Gochi Hand、Playfair Display
  - Apache License 2.0：Yellowtail、Special Elite、Homemade Apple
- Leaflet：BSD 2-Clause License
- MapLibre GL JS：BSD 3-Clause License
- 地圖資料 © OpenStreetMap contributors：Open Database License（ODbL）
