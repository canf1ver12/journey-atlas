---
name: plan-page-ui
description: 一日行程頁和規劃行程頁的畫面與互動規格。改 planner/render.py、planner/plan_page.py、planner/decisions.py、planner/swaps.py、planner/ics.py、planner/style.py 或 scripts/serve.py 的 API 之前先讀
---

# 一日行程頁和規劃行程頁的規格

- 每個景點都要有 Google 地圖連結（用德文名稱加 München 搜尋）
- 要買票的景點先寫出門票價格，有官方購票網站就附連結，沒有就寫 `ticket_note` 或「現場購票」，免費的寫「免費」
- 花費明細下面的行程重點用條列，不用整段文字
- 時間軸每一站、花費明細、行程重點、需要你決定、小提醒、選項按鈕都用蠟筆邊和蠟筆底色（`::after` 加 `cp-grainText` 濾鏡），不用平滑的虛線框
- 區塊標題的紙膠帶（行程重點、需要你決定、小提醒，還有規劃行程頁的膠帶）跟手帳的紙膠帶一樣：淡色加白色斜條紋、`cp-crayon` 濾鏡的毛邊，字要看得清楚，樣式在 `planner/style.py` 的 `TAPE_CSS`
- 網頁呼叫本機伺服器一律用 `API_JS` 的 `apiPost`，失敗時分清楚是直接開檔案、伺服器沒開、伺服器是舊版還是靜態網頁
- 頁首只寫日期、星期和活動時間，不顯示修正次數和呼叫 Claude 次數；頁尾放這個城市的資料有沒有人工核對過（`data_note`）和 OpenStreetMap 的資料來源
- 從網站產生的行程頁（`journals/plans/`）上方有「回到地球」和「規劃行程」連結，有對應手帳的行程多一個「回到手帳」（`find_journal`）
- 從網頁排的行程一定會開一本手帳，不管有沒有通過檢查；`build_site.py` 也會幫還沒有手帳的行程補一本
- 「需要你決定」是可以選的表單（`planner/decisions.py`，純程式產生選項，不呼叫 Claude）：接受現況或放棄景點直接生效，換日期、加預算、改步調、調整興趣會請 Claude 重新排。硬性錯誤不能選擇接受。決定後更新同一份行程和同一本手帳（檔名不變，日記和使用者的編輯保留），`build_site.py` 不會蓋掉已經決定過的行程
- 使用者接受過問題的行程顯示「照你的決定排好」，不顯示「全部檢查通過」
- 網頁只送回選項的 id（`POST /api/decide`），要改什麼由伺服器重新計算
- 興趣和不想去的偏好問題會多列「把 A 換成 B」的選項（`planner/swaps.py`，純程式）：B 從當天有開、符合興趣、還沒排的景點挑，換進原本的時段，必要時在時段內往後挪開始、往前挪結束讓出移動時間，換完交給 validator 檢查，時間排不下的不列出；門票比較貴而超支的照列，選項寫出「預算加到多少」。選了直接存檔，不呼叫 Claude，行程重點提到被換掉景點的句子拿掉，頁首顯示「照你的決定排好」
- 「下雨的話」：行程有室外景點（`indoor: false`）時列出雨天備案，用同樣的換景點規則換成室內景點，一定要去的和出發地點保留；超支的話寫出預算要加到多少。本機伺服器上可以按「改用雨天行程」（`POST /api/rain`，`rain_swap`）直接套用，一起更新手帳，記到「你的決定」。原本的行程存在 `before_rain`，按「改回沒下雨的行程」（`POST /api/rain-undo`，`rain_undo`）恢復景點、預算、決定和手帳日記；改用雨天之後又手動修改、重新排或做了別的決定，就不能再改回
- 「加到行事曆」下載 `.ics`（`planner/ics.py`），每一站一個行程，時間用 `cities.json` 的 `timezone`，備註寫門票和 Google 地圖連結，靜態網頁也能用
- 官網沒確認到的資料（`verified: false`）不在每一站標示，改在行程頁頁尾（`data_note`）和規劃行程頁最下面（`all_cities_note`）各寫一句，數字從資料檔的 `verified` 算，不要寫死
- 排行程、重新排、決定時，網頁每秒問一次 `GET /api/progress`（`apiPostWatched`），顯示進行到哪一步（`step_progress`）和經過幾秒；伺服器不把這個請求印在終端機
- 規劃行程頁選了日期和一定要去的景點，當天休館的景點馬上劃掉並寫出「某某在某天休館」（`opening_days`，判斷方式和 `find_conflicts` 一樣），不用等 Claude
- 存檔的行程頁有「修改行程」和「重新排」：
  - 修改行程（`POST /api/edit`，`edit_plan`）：手動增刪景點和三餐、改時間，不呼叫 Claude，存檔前由 `parse_stops` 檢查格式、validator 重新檢查硬性限制。改過之後拿掉 Claude 寫的行程重點和舊的偏好問題，通過時顯示「照你的修改排好」
  - 重新排（`POST /api/replan`，`replan_plan`）：用同樣的需求請 Claude 重排同一份行程，沿用已經接受的偏好
  - 兩種都會一起更新同一本手帳（標題、日記保留，拿掉的景點日記刪掉）、地圖首頁和規劃行程頁的清單，並記到「你的決定」
- 網頁上的規劃行程表單和決定表單只在本機 `scripts/serve.py` 能用，GitHub Pages 是靜態網頁，只能看已經排好的行程
