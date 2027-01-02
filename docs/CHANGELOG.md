# CHANGELOG — 停點 7：外部精準觸發 ＋ 30 分鐘更新 ＋ 四時段報告

每個子階段結束時追加一段：日期、改了什麼、怎麼驗證的（測試名稱與結果）、怎麼退回。
標籤 `stop7-1` ～ `stop7-4` 各對應一個子階段的 commit。

退回方式（通用）：
```bash
git log --oneline stop7-1 -1        # 看該標籤指到哪個 commit
git checkout stop7-1                # 只是看看（detached）
git revert --no-edit stop7-1..HEAD  # 把 stop7-1 之後的全部改動反轉成新 commit（main 已公開時用這個）
```

---

## 2026-09-08 · 7-1 時段與結束碼

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `scripts/fetch_data.py` | 刪掉用時間猜時段的函式；`--slot` 必填，選項 `light / morning / midmorning / close / review / manual`；`--source local` 只接受 `slot=light`（否則結束碼 2、不連網）；結束碼改成 0 全成功／2 部分失敗（印 `::warning::`）／1 程式壞掉；`merge_points` 加「同一天低等級不能蓋高等級」與「定案點清掉 provisional」；Yahoo 解析拆成 `parse_yahoo_chart()`：日期用交易所當地日期（`gmtoffset`），只有進行中的 bar 標 `provisional`；證交所即時價 13:30 前標 `intraday`＋`provisional`、13:30 後標 `close-realtime`；上櫃在完整更新時抓 Yahoo 5d 當定案來源 |
| `scripts/merge_latest.py` | `slot / slotLabel / mode` 只取雲端分片（雲端不見 → `unknown`／「（雲端尚未回報時段）」）；`updatedAt` 仍取兩邊較新；新增「暫定點留過夜（日期 ≤ 前天）」掃描，印 `::warning::`；台銀來源不掃 |
| `scripts/publish.py` | `--rebuild` 接受新時段名、拒絕 `midday`；`report:manual` 的擁有清單改成 `data/report-manual.json` |
| `scripts/dispatch_args.py` | 新增。workflow 第一步：`schedule` 一律 light/light；`workflow_dispatch` 檢查 `slot=light ⇔ mode=light`、其餘 ⇔ `mode=full`，不合法結束碼 2 並印 `::error::` |
| `.github/workflows/update-data.yml` | `inputs.mode`／`inputs.slot` 必填；備援 cron 併成一行（`41 */3 * * *`），只做 light、永遠不產報告；記錄 dispatch→開跑延遲（需 `actions: read`）；抓取步驟結束碼 2 不紅燈、其他非零紅燈；report 只在 `mode=full` 跑；publish 依 mode 決定 `--rebuild` |
| `scripts/update_local.ps1` | 永遠傳 `--slot light`；收到 `-Slot` 只寫 log 忽略（Task Scheduler 的三個工作不用改）；mode 不變 |
| `scripts/test_slots.py` | 新增 27 條 |
| `scripts/test_publish.py` | 新時段名、`report-manual.json`、拒絕 `midday` |

**怎麼驗證的**

- 單元測試 **93 條全綠**（既有 66 ＋ 新 27）：`python -m unittest discover -s scripts -p "test_*.py"`
- 突變對照組（改壞 → 只跑 `test_slots.py` → 必須紅 → 還原），五組全部抓到：

  | 改壞的方式 | 結果 |
  |---|---|
  | 把時段改回用時間猜（`--slot` 選填＋猜） | 2 條紅 |
  | 拿掉「本機只能 light」的檢查 | 1 條紅 |
  | 拿掉同一天的等級檢查（低等級可以蓋高等級） | 2 條紅 |
  | Yahoo 日期改回 UTC（不看 `gmtoffset`） | 2 條紅（第一版測試挑的時間戳在 UTC 與美東同一天、分辨不出來，已改成 02:00 UTC = 前一天 22:00 美東） |
  | latest.json 的時段改回取 runAt 較新的分片 | 2 條紅 |

- 沙盒（複製一份、把 nvda 代號改壞）跑 `--source cloud --slot manual --only nvda` → 結束碼 **2**、stdout 有 `::warning::這一輪有 1 項抓取失敗：nvda`
- `grep -rn guess_slot` 整個 repo：**沒有**
- 競態實測 `scripts/test_race_recovery.py`：全部通過（publish.py 有改，所以重跑）
- 相容性 `scripts/compat_check_latest.py`：合格
- `import probe_bot`：OK（停點 6 的量測沒被弄壞）
- 本機 light 路徑實跑 `fetch_data.py --source local --slot light --light` → 結束碼 0、分片 slot=light；接著 merge → latest.json 的 slot 取雲端分片的值（`manual`）
- 一次沒有重現的觀察：某一次實跑後 latest.json 印出 `slot=morning`，雲端分片明明是 `manual`。之後重跑兩次都是 `manual`。
  **2026-09-09 已查明原因（沙盒重現成功）**：突變對照組「把時段改回用時間猜」讓 `--slot` 變成選填、猜出 `morning`；
  `test_slot_is_required` 那條測試是把 `fetch_data.py --source cloud` 當子程序跑的，檢查一被拿掉它就**真的去抓了一次雲端資料**，
  把真實的 `data/sources/cloud.json` 寫成 `slot=morning`；之後 `git checkout -- data/` 才還原。不是 merge 的邏輯有問題，是測試在突變之下有副作用。
  已修：那兩條子程序測試多帶一個不存在的 `--only`，就算前面的檢查被拿掉，「--only 指到範圍外」也會在連網前擋下來（見收尾 A）。

**怎麼退回**

```bash
git revert --no-edit stop7-1        # 反轉 7-1 這一個 commit
```

---

## 2026-09-09 · 7-2 報告與前端

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `scripts/report.py` | 四個時段各一支：`morning`（不變）、`midmorning`（沿用舊 midday 的內容）、`close`（新：短的「台股收盤快報」，只有收盤價與跟晨報比較）、`review`（沿用舊 close 的骨架再加「今晚觀察」，只列事實）；每份加 `producedBy`（host／event／runId）；`manual` 寫 `data/report-manual.json`，不碰 `report-latest.json`，但照樣進 archive；`update_index` 排序與 `previous_close_report` 同時認得新舊名字（舊檔案不改名、不重寫歷史）；CLI 拒絕 `midday` |
| `js/history.js` | `SLOT_NAME`／`SLOT_ORDER` 加 `midmorning`、`review`，保留 `midday` 給舊的日子；「缺了哪些時段」依那一天是哪一套判斷（2026-09-09 前是三份、之後是四份），舊的日子不會被說成缺「午前、盤後」 |
| `index.html` | 只改標語那一行：「平日每 30 分鐘更新，09:30／11:30／13:35／15:30 出報告」 |
| `scripts/publish.py` | 報告檔的擁有清單同時列今天與昨天的 archive 路徑（跨午夜的 run 才不會漏掉剛寫的那份） |
| `scripts/test_reports.py` | 新增 10 條（輸入用真實 latest.json、寫入全導到暫存目錄） |
| `scripts/test_publish.py` | 加跨午夜那一條 |

**怎麼驗證的**

- 單元測試 **104 條全綠**
- 突變對照組（改壞 → 只跑 `test_reports.py` → 必須紅 → 還原），四組全部抓到：manual 也去蓋 report-latest（1 紅）、`update_index` 排序表改回只有舊名字（1 紅）、`previous_close_report` 不認得舊的 midday（1 紅）、盤後拿掉今晚觀察（1 紅）
- 競態實測：**第一次跑紅了 3 條**——時間剛好跨午夜，測試開頭算的 TODAY 是 09-08，`publish.py` 內部算擁有清單時已是 09-09，報告檔路徑對不上、工作區留下未提交的檔案（結束碼 3）。過午夜重跑全過。這不只是測試的問題，正式流程也會有同樣的邊角，所以 `publish.py` 改成今天與昨天的路徑都列，並補一條測試釘住
- compat：合格；`import probe_bot`：OK
- 前端（`python -m http.server`＋瀏覽器）：歷史頁 2026-09-08 顯示「收盤／手動更新」、缺「晨報、午盤」（正確，那一天是三份那一套）；2026-09-04 四個分頁齊全、沒有缺席提示；首頁標語已換、13 張卡片與圖表正常；console 零錯誤
- 測試沒有動到真實的報告檔（`git status data/` 零變動）

**怎麼退回**

```bash
git revert --no-edit stop7-1..stop7-2   # 只反轉 7-2
```

---

## 2026-09-09 · 7-3 schedule.json 與 freshness

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `data/schedule.json` | 回歸描述現實的排程（cron-job.org 的時間表）：`cloud.full` 平日 09:30／11:30／13:35／15:30；`cloud.light` 兩個時窗——平日 08:10～17:40 每 30 分（:10 與 :40）、週末 08:10～20:10 每 2 小時；`reports` 改成四個 slot；`graceMinutes` 30。原本「15:20 怎麼來的」那一大段改成「已改由外部精準觸發；量測資料見 git 歷史 dcf2ff4」。備援 cron 不在這張表裡（它只做 light、不產報告，不是正式排程） |
| `scripts/schedule_util.py` | `light` 可以是一串時窗（舊的單一物件寫法仍相容）；雲端因此預設 cadence 變成 light |
| `scripts/test_schedule_util.py` | 假排程對齊新現實；新增 7-F 四條：平日整天每 10 分鐘看一次零誤判、週末零誤判、外部觸發停 3 小時 → stale、單一報告 run 漏跑不算 freshness 問題（那是 watchdog 的事） |

**怎麼驗證的**

- 單元測試 **110 條全綠**
- 7-F：模擬「每個排定時間點都真的跑到、資料 +40 秒落地」，平日與週末每 10 分鐘看一次，**零誤判**；模擬 11:00～14:00 沒有任何觸發，13:30 判 **stale**、14:10 那一輪跑到後恢復
- 突變對照組（改壞 → 只跑 `test_schedule_util.py` → 必須紅 → 還原），四組全部抓到：只看第一個 light 時窗（2 紅）、light 不看自己的 days（8 紅）、舊寫法不再相容（10 紅）、寬限放大到 4 小時（7 紅）
- 一條測試改過斷言：原本以為「09:30 報告 run 漏跑 → 09:35 會 stale」，實際上 09:10 的 light 已更新過現價、資料在寬限內，說 fresh 才是對的。改成釘住這個語意（報告缺席由 watchdog 抓，不是 freshness）
- 競態實測全過、compat 合格、`import probe_bot` OK
- 用新排程對真實資料合併一次（週三 00:13）：13 項 fresh，`lastDue` 週二 17:40、下一次週三 08:10，合理

**怎麼退回**

```bash
git revert --no-edit stop7-2..stop7-3   # 只反轉 7-3
```

---

## 2026-09-09 · 7-4 文件與線上驗證

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `docs/scheduler-setup.md` | 新增。cron-job.org 六個 job 的名稱／URL／方法／三個 header／body／時區／排程、點哪裡打什麼、怎麼驗證（單一 job、兩小時觀察 7-H、隔天四份 7-I）、怎麼停用。文件裡沒有真鑰匙 |
| `README.md` | 「自己動手跑」的範例補上必填的 `--slot`（本機只能 light）；進度區加停點 7；維運區加「排程在哪裡、怎麼確認它有在跑」 |
| `docs/CHANGELOG.md` | 這份 |

**線上驗證（在分支 `feat/external-dispatch` 上用 `gh workflow run` 觸發）**

| 條件 | 結果 |
|---|---|
| 7-A `mode=light slot=light` | ✅ dispatch 到結束 27 秒；「產生時段報告」步驟 skipped；`latest.json` 更新（slot=light）；`archive/2026-09-09/` 沒有新報告；新增的歷史點只有 NVDA／GSPC 的 2026-09-08（美股盤中），都是 `intraday`＋`provisional` |
| 7-B `full/morning` | ✅ `archive/2026-09-09/morning.json` 產生；`report-latest.json` 換成晨報；`producedBy` 記了 host／event／runId |
| 7-C `full/manual` | ✅ `report-latest.json` 仍是 7-B 那份晨報；手動報告在 `report-manual.json`；`archive/2026-09-09/manual.json` 也在 |
| 7-D 加一行 raise | ✅ 紅燈：「產生時段報告」failure、「存檔並推上來」skipped、零資料推上去。拿掉之後 `full/review` 綠燈，`review.json` 產生、`report-latest` 換成盤後、含「今晚觀察」 |
| 7-E 兩個 dispatch 相隔 10 秒 | ✅ 兩個 run（相隔 13 秒）都 success；第二個走了 `publish.py` 的重試路徑（commit 訊息「第 1 次重試」）；本機分片的 runAt 沒被動到 |
| 7-F | ✅ 見 7-3 |
| 7-G | ✅ 110 條全綠；對照組：時段改回用時間猜 → 紅、本機傳非 light 的 slot → 紅（見 7-1） |

**一個自己造成的小事故，照實記**：7-D 注入 raise 時用了 `git commit -a`，把當時還沒 commit 的 README 修改一起掃進那個 commit；
之後 `git revert` 整個 commit，README 的三處修改也被退掉了。已從那個 commit 把 README 撈回來（`git checkout e14930a -- README.md`），
`report.py` 確認沒有 raise。分支歷史裡因此有一對「注入／反轉」的 commit，內容含 README 的來回，無害。

**還沒做（要等你）**：7-H（cron-job.org 建好後觀察 2 小時）、7-I（隔天四份報告準時到）。（→ 已於 2026-09-18 完成，四天全部 PASS，見停點 8 的 8-1）

**怎麼退回**

```bash
git revert --no-edit stop7-3..stop7-4   # 只反轉 7-4（文件）
git revert -m 1 56f96f6                 # 整個停點 7 從 main 退掉（見 README 維運區的回滾表）
```

---

## 2026-09-09 · 停點 7 收尾 A（cron-job.org 建好後的驗證）

**cron-job.org 六個 job 各按一次 Execute now（21:10～21:17）**

| created（台北） | event | mode | slot | 結果 | 耗時 | publish 重試 |
|---|---|---|---|---|---|---|
| 21:10:48 | workflow_dispatch | light | light | success | 22s | 無 |
| 21:12:58 | workflow_dispatch | full | morning | success | 40s | 無 |
| 21:14:13 | workflow_dispatch | full | midmorning | success | 32s | 無 |
| 21:15:46 | workflow_dispatch | full | close | success | 31s | 無 |
| 21:16:53 | workflow_dispatch | full | review | success | 28s | 無 |
| 21:17:40 | workflow_dispatch | light | light | success | 23s | 無 |

六筆 `workflow_dispatch`、mode/slot 與六個 job 一一對應、全部綠燈。**零重試**：每次相隔 1～2 分鐘、單次不到 40 秒，
根本沒有撞上，所以這六次**不構成競態壓力測試**（真正的競態證據是 7-E 那兩個相隔 13 秒的 dispatch，第二個走了重試路徑）。
另有四筆 `schedule`（備援 cron，light）：05:23、07:39、13:15、19:50。備援 cron 是 `41 */3 * * *`（台北 02:41、05:41 … 23:41，一天 8 次），停點 7 在 00:32 併進 main，整天都該照這張表跑；實際這四次若各自對應最近的前一個排定時刻，分別晚了 2 小時 42 分、1 小時 58 分、1 小時 34 分、2 小時 09 分，8 個時刻裡至少 4 個完全沒跑。這正是停點 6 在量的 GitHub 排程漂移、也是要外部觸發的原因——留字據，不當問題處理，停點 6 量完（09-10）再看。

資料檢查：`latest.json` 13 項、summary ok 13、`sources.local` 沒被清空；`data/history` 對照 `stop7-4`：
沒有任何日期消失、沒有任何等級被降回去。BTC 與 WTI 的 2026-09-08 有同等級（yahoo）的收盤值微調
（78302.53→78438.58、93.64→93.03），是 Yahoo 自己修正完成 bar，不是還原。

**測試的副作用，照實記、不刪檔**：`data/archive/2026-09-09/` 裡的 `morning / midmorning / close / review`
（產生時間 21:12～21:17）是 cron-job.org 設定驗證時的**手動觸發**，不是排程產出；同一天凌晨還有 7-B／7-D 測試產的晨報（00:22）與盤後（00:28），已被晚上這兩份覆蓋；午前與收盤快報是今晚才第一次有；另有一份 manual（00:23，7-B 測試）。它們都老實記著 `producedBy.runId`，可以追。
歷史頁**沒有**另外標「手動觸發」：`producedBy.event` 對 cron-job.org 與人手按 Execute now 都是 `workflow_dispatch`，
GitHub 那一層分不出來；用既有欄位做不到，要標的話得在 dispatch 的 inputs 多帶一個來源欄位（之後再說）。
歷史頁的時段分頁本來就顯示實際產生時間（例如「晨報 21:12」），看得出不是排定時間。

**測試堵洞**：`test_slots.py` 兩條會把 `fetch_data.py` 當子程序跑的測試多帶 `--only __no_such_asset__`，
突變對照時就算把檢查拿掉也不會真的連網、不會寫真實分片（7-1 那個「無法解釋的 morning」就是這樣來的）。
`test_reports.py` 的 CLI 測試改成看原始碼（`choices=list(REPORT_SLOTS) + ["manual"]`），不再把 `report.py` 當子程序跑——
突變之下那會把真實的 archive 寫壞。
對照組（沙盒＝`git worktree`，突變＝`--slot` 改回選填且預設 morning、拿掉 local 的檢查）：
第一次做錯了——沙盒從**已提交的 HEAD** 開出來，沒帶到還沒 commit 的測試修改，結果突變之下又真的連了網
（8 次請求，寫了沙盒裡的 cloud.json／local.json 與 13 個歷史檔；只在沙盒、已整個丟棄，主倉庫 `data/` 零變動）——
這恰好又重演了一次 7-1 的事故，證明沒有這道 `--only` 時後果就是這樣。第二次把工作區的測試檔複製進沙盒再跑：
兩條都紅、失敗訊息是「--only 指定的 __no_such_asset__ 不屬於 --source …」、4.7 秒跑完、沙盒 `data/` 一個檔都沒動。
教訓：對照組沙盒一定要用工作區的檔案，不能只 checkout HEAD。

**新增 `scripts/verify_schedule.py`**（只讀不寫）：給一個日期，拉那天的 run，對照 `data/schedule.json` 算
7-H（每個排定時刻有沒有對應的 dispatch、晚幾秒，門檻 60 秒）與 7-I（四份報告是否存在、是否在排定＋15 分內產生），
多出來的 run（備援 cron、手動）另列。用 2026-09-09 跑過一次確認腳本沒壞（今天的結果不算數，排程明天才生效）。
今天跑出來 7-H 24 個時刻全部「沒有對應的 dispatch」、7-I 四份全部晚 5～11 小時、另列 19 筆——與事實相符
（cron-job.org 今晚才建、四份報告是 21 點多手動觸發的）。對照組：`--grace-minutes 700` 之後午前／收盤／盤後翻成 PASS、
晨報仍 FAIL（晚 3 分），門檻邏輯有在分辨，不是永遠 FAIL。

**還沒做（明天）**：7-H、7-I 用 `python scripts/verify_schedule.py --date 2026-09-10` 彙整。（→ 已於 2026-09-18 完成，見停點 8 的 8-1）

---

# CHANGELOG — 停點 8：台銀 5 項脫離筆電（匯率先搬上雲，黃金留在筆電）

格式同停點 7：每個子階段一段，寫「改了什麼、怎麼驗證的、怎麼退回」。標籤與子階段的對應：

| 標籤 | 子階段 |
|---|---|
| `stop8-0` | 匯率改由雲端經 FinMind 抓（含前置：`.gitignore`、probe cron） |
| `stop8-1` | 停點 6 彙整（probe 結果表）＋ 7-H／7-I 正式紀錄 |
| `stop8-2` | 黃金 3 項的去向（只有紀錄，沒有程式變動） |
| `stop8-3` | 本機腳本：互斥鎖＋「工作區乾淨」只看已追蹤的檔案 |
| `stop8-4` | 卡片自己說「這是舊資料」 |
| `stop8-5` | `schedule.json` 對齊現實 |

退回任何一段：

```bash
git revert --no-edit stop8-(n-1)..stop8-n    # 只反轉第 n 段（第 0 段用 git revert --no-edit <stop8-0 的前一個 commit>..stop8-0）
git push
```

## 背景：2026-09-10～09-18 本機那一邊發生了什麼（照 `scripts/update_local.log` 寫）

雲端這一邊（台股 4、海外 4、四份報告）這段期間全部正常，不動。出事的全在家用電腦：

| 日期 | 本機啟動 | 發生什麼 |
|---|---|---|
| 09-10（四） | 0 次 | 筆電整天沒醒 |
| 09-11（五） | 3 次，14:28:21／:45／:48 | 筆電下午才醒，Windows 把錯過的三個工作一口氣補跑，三個實例互撞（見下） |
| 09-12（六） | 0 次 | 筆電整天沒醒 |
| 09-13（日） | 兩批各 3 個，23:15 與 23:20 | 同樣的互撞；23:21 **最後一次成功** |
| 09-14～09-18 | 每天 2～4 次 | **每一次都是結束碼 4**：原因不是睡覺，是 `Claude outputs/` 這個資料夾（見下） |

**兩個不同的根本原因，不要混為一談：**

1. **09-10、09-12、09-13 白天：筆電在睡。** 現代待機（S0）機種 `WakeToRun` 無效，README 早就寫過。這是「台銀 5 項不能靠筆電」的原因。
2. **09-14～09-18：一個不相干的資料夾卡住了整條管線。** 09-13 23:22（最後一次成功的七分鐘後），Claude 桌面 App 把它產出的
   交付文件存進倉庫根目錄的 `Claude outputs/`。`update_local.ps1` 用 `git status --porcelain` 判斷「工作區乾不乾淨」，
   未追蹤的檔案也算髒 → 跳過快轉 → 發現落後 origin/main → 結束碼 4。log 原文（09-15 13:05）：

   ```
   2026-09-15 13:05:09    工作區有未提交的變動，跳過自動快轉（不動你正在改的東西）
   2026-09-15 13:05:10  本機落後 origin/main 43 個 commit 且無法快轉 —— 中止。
   ```

   落後數一路從 29（09-14 22:23）漲到 141（09-18 22:08）。09-15 筆電在 00:42、13:02、13:05、22:08 都有醒、都有跑，
   所以當時「筆電整天沒跑」的判斷是**誤判**——它跑了，只是每次都被擋。資料夾 09-18 22:1x 移到倉庫外之後才恢復。
   另外 09-16 17:35 三個完整更新工作啟動後被系統直接終止（工作排程器結束碼 `0x8007042B`），log 一行都沒留。

**互撞（8-3 要修的那個 bug）比原本以為的早、也嚴重：**

- 不是 09-11 才有。log 裡最早的 `cannot lock ref` 在 **09-01 17:52**，最早的 `index.lock` 在 **09-04 19:50:46**。
- 09-11 14:28:56 `git merge: error: Unable to create '.git/index.lock': File exists.`——撞在 ps1 的 `git merge --ff-only`，
  而 ps1 不檢查那一步的結束碼；是另一個實例剛好先把共用的 HEAD 快轉好才沒事。
  `publish.py` 的重試救的是 14:30:24 那次 `! [remote rejected] HEAD -> main (cannot lock ref …)`（「第 1 次重試」後推送成功），
  **不是** index.lock——publish 在 add／commit 撞到 index.lock 會直接結束碼 1，沒有重試。
- 09-13 23:20 那一批把一個 **0 bytes 的 `data/sources/local.json`** 推進了 commit `809b441`，下一個 commit `8b56626` 才還原。
- 用「開始」的行數算啟動次數會**低估**：多個實例同時 `Add-Content` 會掉行。09-14 22:23:21 四個工作同一秒啟動，log 只留下一行「開始」。
- 四個 Windows 工作的實際設定（`Get-ScheduledTask` 查的）：UpdateLight＝週一～五 09:00 起每 30 分、持續 8 小時；
  Morning／Midday／Close＝每天 10:05／13:05／15:05；四個都是 `StartWhenAvailable=True`、`MultipleInstances=IgnoreNew`
  （只擋「同一個工作」的第二個實例，四個不同的工作互不相擋）——筆電一醒，錯過的工作同一秒一起補跑，這就是根因。

整份 log（274KB）在動工前另外存證了一份；它超過 300KB 會自己砍成最後 500 行，09-11 的原文屆時會消失。

---

## 2026-09-18 · 前置：`Claude outputs/` 與 probe 的 cron

**改了什麼**

| 檔案 | 內容 |
|---|---|
| （倉庫外） | `Claude outputs/` 移到 `D:\Claude_use\Claude outputs\`（使用者自己移的） |
| `.gitignore` | 加一行 `Claude outputs/`：就算它再出現，`git status` 也看不到它，不會再擋住本機排程 |
| `README.md` | 維運區記下這個資料夾的來歷與事故 |
| `.github/workflows/probe-bot.yml` | 拿掉 `schedule`（兩行）。量測 09-10 就到期了，但 cron 之後每 3 小時還是起一個什麼都不做的 run，白白累積了 28 個；`workflow_dispatch` 與到期檢查原樣留著 |

根治（未追蹤的檔案不該算「工作區不乾淨」）放在 8-3 跟互斥鎖一起做。

**怎麼驗證的**：`git check-ignore -v "Claude outputs/x.md"` 命中 `.gitignore:23`；probe-bot.yml 的 `on:` 只剩 `workflow_dispatch`。

**怎麼退回**：跟 8-0 在同一個 commit，見下一段。

---

## 2026-09-18 · 8-0 匯率改由雲端經 FinMind 抓

**為什麼**：台銀擋雲端，匯率只能靠筆電；筆電一睡（或像上面那樣被卡住）匯率就停——09-11 之後的匯率歷史一片空白。
FinMind 的 `TaiwanExchangeRate` 轉載的就是台銀的每日牌價，免 token，雲端抓得到。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `scripts/fetch_data.py` | 新 type `finmind_fx`：`parse_finmind_fx`（解析＋三條誠實規則）、`fetch_finmind_fx`（一個幣別一個請求）、`handle_finmind_fx`；`DATE_SOURCE` 與 `DATE_SOURCE_GRADE` 登記 `finmind`（第 3 級，跟 `csv` 同級）。`bot_fx` 的程式與測試原樣留著當「直接抓台銀」的備援路徑 |
| `data/assets.json` | `fx_usd`、`fx_cny`：`owner` local→**cloud**、`type` bot_fx→**finmind_fx**、加 `cadence: full`（一天一筆，盤中每 30 分去問沒有意義） |
| `scripts/merge_latest.py`、`scripts/cleanup_fake_history_points.py` | `BOT_TYPES` 加 `finmind_fx`（每日牌價是定案值、週末不掛牌，兩條規則照樣適用） |
| `scripts/report.py` | 報告裡的匯率多兩個小標籤：「資料來源 台銀每日匯率（經 FinMind）」「資料日期」 |
| `js/app.js`、`index.html` | 卡片小字列多印 `sourceLabel`（文字由資料層給，呈現層不猜）；今天那筆還沒發布時的說明文字；頁尾與免責的來源說明；頁尾「更新方式」原本寫「每日三時段」，是停點 7 之前的舊話，改成現況 |
| `scripts/audit_finmind_fx.py`（新） | 只讀的稽核：FinMind vs 本站既有歷史逐日比對，超過 0.3% 結束碼 1 |
| `scripts/test_finmind_fx.py`（新） | 20 條測試，全部不連網 |
| `scripts/test_schedule_util.py` | 「只有誰寫了 cadence」的確切清單：`["gold_bar", "fx_usd", "fx_cny"]` |
| `scripts/test_race_recovery.py` | 項數不寫死（從 assets.json 算）；剛換 owner、對方分片還沒有那一項時不會 `KeyError` |
| `scripts/update_local.ps1`、`.github/workflows/update-data.yml` | **只改說明文字與 commit 訊息**（「5 項」「8 項」「含匯率」），邏輯一個字沒動 |
| `README.md` | 標的表、分工表（整張重寫，舊表還停在停點 7 之前）、已知限制、`dateSource` 表、資料來源 |

**設計上的三個決定**

1. **純追加**。每次只問「歷史最後一天」起的資料，而且只收比它**新**的日期。舊的 132 個 `csv` 點與 4 個沒有 `dateSource` 的老點
   從此不會被重送，也就不可能被改寫（同等級的新點會整筆蓋過去、連 `dateSource` 一起洗掉——所以不靠等級保護，靠「不重送」）。
   含最後一天是為了對帳：來源對那一天的說法跟本站不同時只提醒、不覆寫。代價：FinMind 事後修正某天的值我們不會跟。
2. **今天那筆還沒發布不算失敗**。`msg=success` 但沒有新日期 → `status=ok`、卡片顯示最後一筆的日期（不是今天）、
   `historyNote` 說明原因、**歷史檔完全不碰**（連 `updatedAt` 都不改，少掉每次 full 一筆無意義的 diff）。
   `msg` 不是 success、`status` 不是 200、`data` 不是陣列 → 失敗，走既有的 `status=error`＋`lastGood`，一個點都不寫。
   注意 FinMind 出錯時 **HTTP 照樣回 200**，`msg` 這個判斷是唯一的防線。
3. **輕量更新沿用上次結果，但上次沒有結果或失敗就照抓**（跟實體條塊同一個寫法）。否則換 owner 之後、第一次完整更新之前，
   兩張匯率卡會因為「雲端分片裡還沒有這一項」而一路紅著。

卡片上的價格、買賣價、日期全部出自同一列（以前現價來自沒有日期的當日 CSV、日期來自歷史最後一點，會出現「09-13 抓的價格配 09-11 的日期」）。
現金買入／賣出只放在卡片，不進歷史點，歷史點的形狀不變。

**怎麼驗證的**

- **歷史稽核（0.3% 規則）**：`python scripts/audit_finmind_fx.py`，2026-09-18 22:33，共 2 個請求。

  | 標的 | 本站歷史 | 逐日比對 | 完全一致 | 有差異 | 超過 0.3% | 只有一邊有的日期 |
  |---|---|---|---|---|---|---|
  | fx_usd | 136 點（03-02～09-11） | 136 天 | **136** | 0 | 0 | 無 |
  | fx_cny | 136 點（03-02～09-11） | 136 天 | **136** | 0 | 0 | 無 |

  即期買入與即期賣出兩個欄位都比。切換後會補進歷史的新日期：09-14、09-15、09-16、09-17、09-18 共 5 天
  （CNY 即期賣出 4.75／4.768／4.779／4.777／4.774；USD 31.75／31.9／31.94／31.93／31.855）。
- 單元測試 `python -m unittest discover -s scripts -p "test_*.py"`：**130 OK**（原 110 ＋ 新 20）。`python scripts/test_race_recovery.py`：全部通過（在「assets.json 已換 owner、雲端分片還沒有匯率」的過渡狀態下跑的）。
- **突變對照組**（每一個案例：把工作區現在的檔案整份複製到暫存目錄 → 在副本改壞一處 → 只跑 `test_finmind_fx.py` → 必須紅）。
  11 個全部符合預期：

  | 改壞的方式 | 結果 |
  |---|---|
  | （基準）什麼都不改 | 綠（20 條全過） |
  | 把 `msg` 的判斷改壞（"success" 改成別的字，永遠不會擋） | 2 條紅：`test_failure_message_writes_nothing_at_all`、`test_message_other_than_success_is_a_failure_even_with_data` |
  | 拿掉 `status` 必須是 200 的判斷 | 1 條紅 |
  | 沒有新點時也回傳 `new_pts`（main 會拿空陣列去存檔＝清空歷史） | 3 條紅 |
  | 拿掉「只收比歷史最後一天新的日期」 | 1 條紅：`test_old_days_are_never_rewritten_even_if_the_source_disagrees` |
  | 歷史點的日期改用「現在」而不是回應的 `date` | 3 條紅 |
  | 拿掉輕量更新的跳過 | 1 條紅 |
  | 每次都從 2026-03-02 整段重抓 | 1 條紅 |
  | `DATE_SOURCE_GRADE` 忘了登記 `finmind` | 1 條紅 |
  | `assets.json` 的 fx_usd 忘了寫 `cadence=full` | 1 條紅 |
  | `merge_latest` 的 `BOT_TYPES` 忘了加 `finmind_fx` | 1 條紅 |

  「失敗時一個點都不准寫」那兩條測試刻意走到 `main()` 的存檔那一步，而且假回應**故意帶著看起來正常的資料列**：
  handler 自己從來不寫檔，只驗 handler 的話，把 `msg` 判斷拿掉之後歷史檔也「看起來」沒被動過，對照組會是假的綠。
- **端到端（暫存副本，真的連 FinMind，2 個請求）**：`fetch_data.py --source cloud --slot manual --only fx_usd,fx_cny` →
  兩項各 141 點、最新一筆 09-18、雲端分片 10 項；`merge_latest.py` → 13 項 ok、fx `source=cloud`、`freshness=fresh`。
  歷史檔的 diff 只有檔頭的 `count`／`updatedAt` 與**新增的 5 行**，舊的 136 行一個字元都沒變。
- **本機預覽**（`python -m http.server` 開暫存副本）：匯率卡小字列「即期賣出 · 台幣 / 1 人民幣 · 2026-09-18 · 台銀每日匯率（經 FinMind）」、
  四個買賣價都在、console 無錯誤；把副本裡 fx_cny 的日期改回前一天 → 出現「（最近一筆）」與說明框
  「這是台銀的每日牌價，經 FinMind 取得；當天那一筆要等它發布才有…」。

**FinMind 當天那一筆幾點出現**（誠實條款，持續補）：目前只有兩個下界——09-16 的那一筆在 09-16 22:16 已經存在；
09-18 的那一筆在 09-18 22:33 已經存在。09:30 與 15:30 兩次完整更新各觀察一次的結果，等 8-0 上線後的第一個營業日
（09-21）從 Actions 的 log 讀（handler 每次都會印「FinMind USD 最新一筆：…（就是今天／不是今天）」），再補進這裡與 PLAN 7.11。

**怎麼退回**

```bash
git revert --no-edit stop8-0          # 前置與 8-0 是同一個 commit；assets.json 的 owner 會回到 local
git push
```

退回之後匯率又歸家用電腦：雲端分片裡殘留的那兩項會被 merge 當成孤兒略過（無害），本機下一次完整更新就會接手。
FinMind 補進去的歷史點（`dateSource=finmind`）不會被退回，它們是真的牌價，留著沒有問題。

---

## 2026-09-18 · 8-0 上線後的實跑驗收（22:46～22:50）

8-0 單獨先合回 main（merge commit `6ce8498`），因為它的驗收只能在正式環境發生。

| 驗收 | 結果 |
|---|---|
| 手動觸發雲端 `mode=full slot=manual`（run 35358347438） | ✅ success。log：`FinMind USD 最新一筆：2026-09-18（就是今天）`、CNY 同；`已寫出分片 data/sources/cloud.json（10 項）`；成功 10／失敗 0，共 11 次請求（其中 FinMind 2 次）。**從 GitHub 的機器抓得到 FinMind。** |
| 雲端提交了匯率的歷史檔 | ✅ commit `52c9f9e`（github-actions[bot]）含 `data/history/fx_usd.json`、`fx_cny.json`；diff 只有檔頭的 `count`／`updatedAt` 與新增的 5 行（09-14～09-18，`dateSource=finmind`），舊的 136 行一字未動 |
| `latest.json` | ✅ fx_usd／fx_cny：`source=cloud`、`freshness=fresh`、`date=2026-09-18`、`points=141`、`sourceLabel=台銀每日匯率（經 FinMind）`；下一個排定點 09-21 09:30（cadence=full、週末不排） |
| 本機實跑一次 `update_local.ps1`（完整更新，22:47:59） | ✅ 結束碼 0，09-13 以來第一次成功。log：`標的數：3`（gold_twd、gold_cny、gold_bar）、`已寫出分片 data/sources/local.json（3 項）`、對台銀 5 次請求、`推送成功`。commit `5175557`「本機補抓（台銀黃金）」只動了三個黃金歷史檔、`local.json`、`latest.json`——**沒有碰匯率的任何檔案** |
| 合併結果 | ✅ 13 項全部 ok、全部 fresh；`sources.cloud` ok=10、`sources.local` ok=3 |
| 線上網站（`https://davidjjx.github.io/invest-watch/`，22:49） | ✅ 美元／台幣 31.855、人民幣／台幣 **4.774**，小字列「即期賣出 · … · 2026-09-18 · 台銀每日匯率（經 FinMind）」，四個買賣價都在；頁尾已是新文字；`app.js?v=20260918-1` |

規格寫的驗收值是「09-15 的 4.768」；實際上線時 FinMind 已經有 09-18 那一筆，所以卡片顯示的是 09-18 的 4.774，
09-15 的 4.768 在歷史檔裡（與稽核表一致）。

---

## 2026-09-18 · 8-1 停點 6 彙整 ＋ 7-H／7-I 正式紀錄

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `README.md` | 設計筆記新增「停點 6 的量測結果」：12 個 run × 5 個網址的結果表、量之前就寫死的判定規則、結論與這個結果的界線；進度區把「7-H／7-I 要等 09-10」收掉 |
| `.github/workflows/probe-bot.yml` | cron 已在前置那個 commit 拿掉（使用者要求立刻做），這裡不再動 |
| `docs/CHANGELOG.md` | 這一段；停點 7 那兩句「還沒做 7-H／7-I」補上去向 |

不改任何程式。

**probe 彙整**（`gh run list`＋逐一 `gh run view --log` 抓 `PROBE_RESULT`，只讀；不碰台銀）

- probe-bot 共 48 個 run，全部是 `schedule`：**有量測結果的 12 個**（09-08 12:51～09-10 19:31），
  其餘 36 個（09-11 00:32～09-18 19:28）是到期後的空跑，log 只有「量測期間已於 2026-09-10 結束」。
- 60 個樣本：**驗證頁 60、通過 0、連線失敗 0、HTTP 錯誤 0**；順位 1～5 都出現過；12 台不同的 runner。
- 三組判定（每組全部樣本通過才算）：匯率組 0/24、存摺組 0/24、條塊組 0/12 → **三組全部不通過**。
- 完整的表在 README 設計筆記。

**7-H／7-I**（`python scripts/verify_schedule.py --date …`，只讀）

| 日期 | 7-H：24 個排定時刻都有對應的 dispatch | dispatch 晚幾秒（最小／最大／平均） | 7-I：四份報告產生時間 |
|---|---|---|---|
| 09-10（四） | PASS 24/24 | 12／25／18.0 | PASS：09:30:56、11:30:49、13:35:43、15:30:58 |
| 09-11（五） | PASS 24/24 | 12／25／18.1 | PASS：09:30:52、11:31:01、13:35:42、15:30:53 |
| 09-14（一） | PASS 24/24 | 11／25／17.2 | PASS：09:30:59、11:30:48、13:35:37、15:30:52 |
| 09-15（二） | PASS 24/24 | 12／23／17.3 | PASS：09:30:54、11:30:49、13:35:38、15:30:49 |

門檻是 dispatch 晚 60 秒內、報告在排定＋15 分內。四天 96 個排定時刻沒有一個漏掉，最晚 25 秒；
十六份報告都在排定後 61 秒內產生。每天另有 4～5 筆不對應排定時刻的 run（備援 cron 的 light），另列、不計分。
規格要的是 09-14 與 09-15；09-10 與 09-11 是 cron-job.org 上線後的頭兩天，README 原本寫著要等它們，一併補驗。

**怎麼驗證的**：彙整腳本對自己的結論做了交叉檢查——樣本數＝run 數×5、三組樣本數相加＝60、
分類用 `fingerprint.title`（`Challenge Validation`）與錯誤訊息兩個獨立欄位，兩者結論一致。
對照組：把判定從「全部通過才算」改成「有一個通過就算」→ 結論仍是不通過（因為通過數是 0），
所以這張表對判定規則的寬嚴不敏感，結論不是規則選出來的。

**怎麼退回**

```bash
git revert --no-edit stop8-0..stop8-1   # 只有文件
```

---

## 2026-09-18 · 8-2 黃金 3 項的去向（只有紀錄）

**決定**：8-1 的存摺組與條塊組都不通過 → 黃金存摺 TWD／CNY、實體條塊**留在家用電腦**。使用者 2026-09-18 拍板：
這一輪把筆電這條路修好（8-3），下一階段 8-B 另案做「雲端用國際金價換算的估算序列當保底，台銀官方價留筆電並誠實標示」。
本停點**不做**估算序列。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `README.md` | 設計筆記新增「黃金 3 項的去向」：決定、下一階段的方向、以及日後若要把直接抓台銀搬上雲，規格必須先補的四件事 |
| `data/assets.json`、`data/schedule.json`、`scripts/fetch_data.py`、`.github/workflows/update-data.yml` | **不動**。黃金 3 項 `owner=local`；規格裡「通過的組」那一整段（改 owner、連續 3 次被擋退避、雲端實測、本機無標的時結束碼 0、停用 Windows 工作）都沒有觸發 |

**怎麼驗證的**：`git diff stop8-1..stop8-2 --stat -- data scripts .github js css *.html` 是空的；
`data/assets.json` 的 owner 統計仍是 cloud 10／local 3（黃金 3 項）。

**怎麼退回**

```bash
git revert --no-edit stop8-1..stop8-2   # 只有文件
```

---

## 2026-09-18 · 8-3 本機腳本：互斥鎖 ＋「工作區乾淨」只看已追蹤的檔案

黃金 3 項留在筆電，所以這一段要做。目標：筆電這條路「醒著就一定會成功」。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `scripts/update_local.ps1` | ① **互斥鎖**：具名 Mutex（`Global\InvestWatch-update_local-<倉庫路徑雜湊>`），拿不到就寫一行「另一個實例執行中，略過」、結束碼 **0**。接住 `AbandonedMutexException`（上一個持有者沒放鎖就死了＝鎖已經是我們的）。拿到鎖之後的每個出口都走 `Exit-Script` 先放鎖。② **「工作區乾淨」只看已追蹤的檔案**：`git status --porcelain --untracked-files=no`。③ **死掉的 `index.lock`**：拿到互斥鎖＋當下沒有任何 git 程序＋檔案放超過 2 分鐘，三個都成立才清並記 log；否則記 log 不動它。④ **`Write-Log` 改成獨占開檔再附加**（見下）。log 自砍挪到鎖後面 |
| `scripts/publish.py` | `dirty_paths()` 同樣加 `--untracked-files=no`，跟 ps1 的判斷一致 |
| `scripts/test_update_local_lock.py`（新） | 沙盒實測，正式組＋對照組（`--contrast`） |
| `scripts/test_publish.py` | 加一條：`dirty_paths` 一定帶 `--untracked-files=no` |
| `README.md` | 結束碼表加「0／另一個實例執行中，略過」、index.lock 的兩種訊息、沙盒測試怎麼跑；`Claude outputs/` 事故補上根治方式 |

**為什麼用 Mutex 不用 lock 檔**：持有鎖的程序不管怎麼死（工作排程器的時間上限、電腦睡著時被終止），
Windows 都會自己把鎖收回，不會留下一個要人手動刪的死檔——lock 檔正好會製造出跟 `index.lock` 一樣的問題。
鎖名帶倉庫路徑的雜湊，所以沙盒測試跟正式排程互不干擾；`Global\` 讓工作排程器啟動的與手動在視窗跑的互相看得到。

**做到一半才發現的事：log 掉行不是「寫不進去」，是「互相蓋掉」。** 第一版只給 `Add-Content` 加了重試，
沙盒實測照樣掉行（第 2 輪「開始」0 次、「略過」只有 1 次）。原因：多個程序同時 `Add-Content` 不會報錯，
而是各自從當時的檔尾寫下去，後寫的蓋掉先寫的。改成 `[System.IO.File]::Open(…, Append, Write, FileShare.None)`
獨占開檔、開不了就稍等重試（最多 40 次），之後三輪都是「開始 1 次、略過 3 次」，一行不掉。
這也解釋了背景段說的「用『開始』的行數算啟動次數會低估」。

**怎麼驗證的**

- 驗收與對照組**都不在正式倉庫做**：同時啟動多個實例等於對台銀打數倍請求、在公開倉庫製造互撞 commit，
  而且 ps1 在非 main 分支根本跑不到抓取。`python scripts/test_update_local_lock.py` 在暫存目錄建假遠端（bare repo）
  與假筆電，種子用**工作區現在的檔案**，把 `fetch_data.py` 換成替身（睡 4 秒、改寫本機分片的時間戳、不連網），
  `merge_latest.py` 與 `publish.py` 用真的，真的啟動 PowerShell 跑 ps1。
- **正式組：33 項檢查全部 PASS**

  | 情境 | 結果 |
  |---|---|
  | A. 同時啟動 **4** 個 ps1（2026-09-14 22:23 真的發生過四個工作同一秒啟動），連做 3 輪 | 每一輪：4 個結束碼都是 0、「開始」1 次、「另一個實例執行中，略過」3 次、log 沒有任何 `index.lock`／`cannot lock ref`／`rejected`、遠端**剛好**多 1 個 commit、本機分片是完整的 JSON、工作區乾淨 |
  | B. 倉庫根目錄放一個陌生的空資料夾、一個裝著文件的陌生資料夾、一個陌生檔案，而且遠端比本機新一個 commit | 結束碼 0；log 沒有「跳過自動快轉」、有 `git merge: … Fast-forward`；抓取與推送都做了；HEAD＝遠端 main；陌生檔案沒有被 commit、原封不動還在 |
  | C. `.git/index.lock` 放了 10 分鐘、沒有 git 在跑 | log「已清掉」、鎖檔消失、這一輪照常完成 |
  | C. 剛建立的 `index.lock` | **沒有**被刪、log「不動它」（那一輪結束碼 1，符合預期：你可能正在用 git） |

- **對照組（`--contrast`，把沙盒裡 ps1 的修正拿掉）：問題全部重現**

  | 拿掉的修正 | 結果 |
  |---|---|
  | 互斥鎖（每個實例都當自己拿到了鎖） | **第 1 輪就重現**：`fatal: Unable to create '…/.git/index.lock': File exists.`、`Another git process seems to be running in this repository`；4 個實例有 2 個結束碼 1、「開始」4 次 |
  | `--untracked-files=no` | **重現結束碼 4**；log「跳過自動快轉」「無法快轉 —— 中止」；什麼都沒推上去——就是 09-14～09-18 那五天的樣子 |
  | 死鎖檔清理 | 鎖檔留著、這一輪結束碼 1、沒有任何 commit；log 看得到 `index.lock` 的錯誤 |
  | `publish.py` 的 `--untracked-files=no` | `test_dirty_paths_ignores_untracked_files` 紅 |

- 單元測試 131 OK；`test_race_recovery.py` 全部通過（publish.py 有改所以重跑）；ps1 語法檢查 0 錯誤、UTF-8 BOM 還在（PowerShell 5.1 沒有 BOM 會把中文當 Big5）。

**已知取捨**

- 筆電一醒同時補跑的三、四個工作只剩一個真的跑。它們做的是同一件事（本機一律 `--slot light`；不帶 `-Light` 就是完整更新），
  但如果活下來的剛好是 UpdateLight，那一次就只有輕量更新——下一個排定時間會補上。
- 根因（四個工作各自「錯過就補跑」、互不相擋）沒有動，那要改 Windows 工作排程器的設定，不在這一輪的範圍。
- 開發期間（倉庫停在功能分支上）本機排程會以結束碼 3 中止，這是既有的設計；今晚沒有排定的本機工作，沒有影響。

**怎麼退回**

```bash
git revert --no-edit stop8-2..stop8-3
```

---

## 2026-09-18 · 8-4 卡片要自己說「這是舊資料」

**為什麼**：09-10、09-13、09-14～18 三次，網站上的黃金與匯率都停在好幾天前，資料裡老實標了 `stale`，
但卡片上就是那個數字、沒有任何提示——三次都是使用者自己比對數字才發現。前端從來沒有讀過 `freshness` 這個欄位。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `js/freshness.js`（新） | 純函式 `Freshness.classify(標的, 現在)` → 要掛什麼標示（黃／紅／灰）、要不要隱藏價格、carriedOver 的小字、要不要收掉「今天還沒有新報價」那段黃字。不碰 DOM、不發請求 |
| `js/app.js` | 卡片去問 `freshness.js`；原本叫 `stale` 的變數其實是「牌價日期不是這次更新的那一天」，改名 `dateBehind` 免得兩種意思混在一起；carriedOver 統一成一行灰色小字；`freshness=error` 時價格與買賣價都不顯示；網址帶 `?now=` 可以假裝「現在」（頁面上方會明講是示範模式） |
| `css/style.css` | 三個最小樣式 `.fresh-badge.stale／error／weekend`，沿用既有的顏色變數，不動版面 |
| `index.html` | 在 `app.js` 之前載入 `freshness.js`；`bump_assets.py` 更新版本號 |
| `scripts/test_freshness.html`、`scripts/test_freshness_js.py`（新） | 16 題寫死的假資料＋假時間，用無頭 Edge／Chrome 開頁面、把 DOM 倒出來逐題檢查；另外 2 條檢查卡片真的有接上 |
| `README.md` | 「資料壞掉的時候會怎樣」新增一節，列出五種情況各看到什麼、規則在哪、已知限制 |

**跟規格字面不同的兩個地方（理由）**

1. **週末灰色看的是牌價日期，不是「最後成功時間是週五」。** `lastSuccessAt` 是機器去抓的時間：本機排程週六日也跑，
   筆電週日 23:21 抓成功時它是週日，牌價卻是週五 19:57。若筆電週六醒來抓過一次再睡到週日，照字面會顯示黃色
   「沿用週六 14:00 的資料」——但那筆就是週五牌價、也就是現行牌價，該灰不該黃。改看 `a.date`（牌價自己的日期）
   是不是剛過去的星期五，兩種情況都對；規格裡的驗收（週六＋週五的資料 → 灰）照樣成立。
   台股 8 項雲端週末照抓，`lastSuccessAt` 永遠是週末當天，照字面永遠進不了灰色。
   週末時就算 `freshness=fresh` 也掛灰色、並收掉原本那段黃色的「今天還沒有新報價」——那正是「週五的數字被說成舊資料」的來源。
2. **「把 lastSuccessAt 改成 3 小時前 → 黃色」不一定成立，這是對的。** 新舊比的是「上一個排定的更新時間」不是「距今多久」：
   週五 23:45 把黃金存摺的成功時間改成 3 小時前（20:45），它還是 fresh——因為本機最後一個排定點是 17:00。
   示範改用「早於最後一個排定點減 30 分寬限」的時間（當天 15:00）。前端不自己用距今多久算，那會重演停點 2 砍掉的誤判。

**怎麼驗證的**

- 單元測試：`test_freshness_js.py` 19 條全綠（17 條經無頭瀏覽器、2 條看原始碼接線）；全套見下一段。
- **驗收示範（沙盒副本＋`python -m http.server`，真資料、不 commit）**：
  1. 把沙盒裡本機分片的 gold_twd `lastSuccessAt` 改成當天 15:00、gold_cny 改成沒有成功紀錄 → 重跑 `merge_latest.py`
     （新舊判定：error 1、fresh 11、stale 1）→ gold_twd 卡片出現**黃色**「沿用 09-18 15:00 的資料（牌價日期 2026-09-18）——排定的更新沒有跑到」；
     gold_cny **紅色**、價格變「—」、買賣價收起來；其餘 11 張沒有任何標示。
  2. 分片改回原樣、重跑合併（fresh 13）→ 頁面上 `.fresh-badge` 0 個，價格回來。**黃色出現、改回就消失。**
  3. 網址加 `?now=2026-09-19T10:00:00+08:00`（週六）→ 台銀黃金 3 張與台股 4 張全部**中性灰**
     「週末不掛牌／不開盤，沿用週五 …」，海外 4 張沒有；頁首出現紅色「示範模式」。**沒有改系統時間**
     （那會讓四個 Windows 工作大量補跑、也會弄髒資料裡的時間戳）。
  4. console 零錯誤；兩張示範截圖存檔（檔名標明 SANDBOX，不是線上）。
- **突變對照組**（工作區整份複製到暫存目錄 → 改壞一處 → 只跑 `test_freshness_js.py` → 必須紅），9 個全部符合預期：

  | 改壞的方式 | 結果 |
  |---|---|
  | （基準）什麼都不改 | 綠（19 條全過） |
  | 把 stale 的判斷改壞（`'stale'` 改成 `'fresh'`） | 8 條紅（含 `test_stale_is_yellow_and_says_since_when`、`test_fresh_has_no_badge`） |
  | 週末的灰色不再要求「牌價日期是星期五」 | 1 條紅：test_weekend_but_the_quote_is_older_than_friday_is_yellow |
  | 星期幾改用瀏覽器的時區算（拿掉 +8 小時） | 1 條紅：test_weekday_is_judged_in_taipei_not_in_the_browsers_timezone |
  | freshness=error 時照樣顯示價格 | 1 條紅：test_freshness_error_is_red_and_hides_the_price |
  | 週末那個理由也套用到海外標的 | 1 條紅：test_overseas_assets_never_get_the_weekend_excuse |
  | carriedOver 不再產生小字 | 2 條紅：test_carried_over_is_small_text_with_the_reason、test_carried_over_without_a_reason_says_when_it_was_fetched |
  | app.js 不去問 freshness.js（函式寫對了但卡片沒接上） | 1 條紅：test_app_js_asks_freshness_js_and_does_not_judge_by_itself |
  | 找不到瀏覽器（IW_BROWSER 指到不存在的路徑）→ 必須紅，不是跳過 | 1 條紅：setUpClass |

  最後一列是刻意的：找不到瀏覽器時這一組是**紅**的，不是跳過——「測試沒跑」不可以看起來像「測試過了」。

**怎麼退回**

```bash
git revert --no-edit stop8-3..stop8-4
```

---

## 2026-09-18 · 8-5 `schedule.json` 對齊現實

本機仍有標的（黃金 3 項），所以 `local` 那一段要留著、而且要描述現實。

**先查現實，再動檔案。** 規格的前提是「log 證明 UpdateLight 整天每 30 分鐘跑，不是 09:00–17:00」。
用 `Get-ScheduledTask` 查四個工作的實際設定（09-14、09-18 各查一次，結果相同）：

| 工作 | 觸發 | 重複 | 錯過就補跑 | 同一工作重複啟動 |
|---|---|---|---|---|
| InvestWatch-UpdateLight | 每週，`DaysOfWeek=62`（一～五），09:00 | 每 `PT30M`、持續 `PT8H`、到期即停 | True | IgnoreNew |
| InvestWatch-Morning／Midday／Close | 每天 10:05／13:05／15:05 | 無 | True | IgnoreNew |

**設定值跟 `schedule.json` 原本寫的一字不差**（`light` 平日 09:00～17:00 每 30 分、`full` 每天三個時間）。
log 裡排程時間以外的執行全部是「錯過就補跑」造成的，而且行為不固定：

| 日期 | 本機實際啟動的時間（log 的「開始」） | 說明 |
|---|---|---|
| 09-07 | 16:12、17:28、20:36、20:42、21:12 … 23:42、隔天 00:12 | 20:42 起每 30 分連跑到 00:12（都是 `--light`） |
| 09-09 | 19:50 ×2、20:20、20:50 … 23:20 | 19:50 補跑後每 30 分連跑到 23:20 |
| 09-16 | 21:26、21:35、22:05、22:35 | 補跑後每 30 分 |
| 09-18 | 18:36、19:06、22:07 | 22:07 之後筆電一直醒著，**22:37、23:07 都沒有再跑** |

「補跑之後 8 小時的重複窗從補跑那一刻重算」可以解釋 09-07（16:12＋8 小時＝00:12），卻解釋不了 09-18。
所以它只能算觀察，不是規則；什麼時候補跑取決於筆電什麼時候醒，寫不成 `days／from／to`。

**決定**：`local.full`／`local.light` 的值**不動**——它們已經是現實（設定的排程）。
把 `light` 改成整天反而不對：`freshness` 會在晚上與半夜（台銀根本沒有新牌價）一直判成過期，那是誤判，
而且 8-4 之後卡片會因此整晚掛著黃色。改的是「把查到的現實寫下來」。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `scripts/test_schedule_util.py` | 補一條對真檔案的健檢 `test_every_days_field_only_names_real_weekdays`（對照組抓到的漏洞，見下） |
| `data/schedule.json` | `local` 加 `_排程在哪裡`（跟 `cloud` 那一段同樣的寫法）：四個工作的實際設定、查證日期、本機現在只負責黃金 3 項、補跑的觀察（含不一致的那一天）、為什麼不把 light 寫成整天。`full`／`light` 的值一個字沒動 |
| `README.md` | 四個 Windows 工作的表照現實重寫（舊表還寫著本機會產晨報／午盤／收盤報告，那是停點 7 之前的事）；加上查實際設定的一行 PowerShell 與怎麼讀它的輸出 |

**怎麼驗證的**

- `python -m unittest discover -s scripts -p "test_*.py"`：151 OK（`TestRealScheduleFile` 會重新健檢真的 `schedule.json`）；
  用新檔對真資料合併一次：13 項、新舊判定與改之前一致（值沒動，只多了說明）。
- 突變對照組（只跑 `test_schedule_util.py`）：

  | 改壞的方式 | 結果 |
  |---|---|
  | （基準）什麼都不改 | 綠 |
  | `local.light` 的 `days` 寫成 `"8"`（不存在的星期） | **第一次沒有紅**，補測試之後 1 條紅：`test_every_days_field_only_names_real_weekdays` |
  | 整個 `local` 段刪掉（本機明明還有黃金 3 項） | 紅：`test_every_owner_has_a_usable_schedule` 等 |

  第二列第一次跑是綠的——對照組失敗。原因：`parse_days` 對超出範圍的數字取 7 的餘數，`"8"` 不會報錯，
  而是被安靜地當成週一；真檔案的健檢只看「算不算得出時間」，看不出時窗被搬到別天。
  這正是對照組存在的理由：沒有它，我會以為這個檔案有測試在顧。補了一條只針對真檔案的健檢（days 只能用 0～6），
  重跑之後紅。`parse_days` 本身沒有動（改它的行為不在這一段的範圍）。
- 人工核對：`Get-ScheduledTask` 的輸出（上表）與 `schedule.json` 的 `local.full`／`local.light` 逐項一致。

**怎麼退回**

```bash
git revert --no-edit stop8-4..stop8-5
```

---

## 2026-09-18 · 停點 8 收尾：合回 main 之後的實跑（23:25～23:35）

8-1～8-5 合回 main 的 merge commit 是 `3ffe155`（8-0 是 `6ce8498`）；六個標籤 `stop8-0`～`stop8-5` 都已推上遠端。

| 實跑 | 結果 |
|---|---|
| 手動觸發一次雲端 `mode=light slot=light`（run 35362593804） | ✅ 匯率兩項 log：「跳過：台銀每日匯率一天一筆，盤中的輕量更新不重抓（沿用上次結果）」；這一輪共 5 次請求，**沒有任何一次打 FinMind**；分片仍是 10 項 |
| 【0】c 在**真倉庫**上實測：倉庫根目錄放一個陌生的空資料夾、一個裝著文件的陌生資料夾、一個陌生檔案，此時遠端比本機新 1 個 commit，跑 `update_local.ps1 -Light` | ✅ 結束碼 0。log：`git merge: Updating 3ffe155..b1b1d08`／`Fast-forward`，**沒有「跳過自動快轉」**；`標的數：3`、實體條塊跳過、對台銀 3 次請求；`推送成功`（commit `5bf7257`）。陌生檔案沒有被 commit，測完已刪，`git status` 乾淨 |
| 線上網站（23:31，`app.js?v=20260918-2`、`freshness.js` HTTP 200） | ✅ 13 項全部 fresh，沒有黃色或紅色；匯率兩張卡與實體條塊各有一行灰色小字「這一輪未更新，沿用上次結果（…）」（最近一輪是輕量更新）；匯率仍是 09-18 的 31.855／4.774 |
| 線上網站加 `?now=2026-09-19T10:00:00+08:00`（模擬週六） | ✅ 黃金 3、台股 4、匯率 2 共 9 張卡是中性灰「週末不掛牌／不開盤，沿用週五 …」，海外 4 張沒有；頁首紅色「示範模式」 |

**還沒做、要等時間的事**

- FinMind 當天那一筆幾點出現：要等第一個營業日（2026-09-21）09:30 與 15:30 兩次完整更新，
  到 Actions 的 log 找「FinMind USD 最新一筆：…（就是今天／不是今天）」，再補進 8-0 那一段與 PLAN 7.11。
- 真正的驗收是哪天筆電整天關機、匯率照樣在 09:30 之後更新——09-21 起看得出來。黃金 3 項筆電睡著時仍會停，
  卡片會掛黃色；那要等下一階段 8-B（雲端估算序列）或一台不會睡的機器。
- 資料裡另有一則跟這次無關的既有警告：`wti 有 1 個暫定點留過夜沒被定案：2026-09-13`（週日的盤中點），沒有處理，留給之後。


---

# CHANGELOG — 分析系列：A0 資料來源探測 → A1～A4 各面向事實卡

格式同停點 7、8：每個停點一段，寫「改了什麼、怎麼驗證的、怎麼退回」。這個系列的共同鐵則寫在每個停點 Prompt 的前面，摘要：
**絕不做加權總分**——每個面向獨立表態＋一句理由；每個指標標證據等級（★★★／★★／★，★ 級註明「參考性低」）；
資料不足就顯示「資料不足」、估算值標明估算；分析只在雲端 15:30 那一輪完整更新算一次、輕量模式完全不碰；
不增加對台銀的任何請求；任何需要「我的持倉」參與的計算一律在瀏覽器裡做、結果不寫回公開倉庫；
頁尾固定「以上為量化整理，未經回測驗證，不構成投資建議。」

| 標籤 | 停點 |
|---|---|
| `stopA0` | 新資料來源探測——只測不接（探測腳本＋離線測試＋手動 workflow；結果在本機 PLAN.md 7.12） |
| `stopA1-1` | 資料層＋風險＋拆解：`assetClass`、國際金價、週線長歷史、risk／decompose、檢視頁（A1-5 起併入分析分頁）、公開版方法文件、守門測試 |
| `stopA1-2` | （待排）成本（追蹤差、折溢價、黃金價差、靜態費用表）＋ 個人集中度（只在瀏覽器） |
| `stopA1-6` | 人民幣補齊（週線長歷史、日線回補、存摺價差、拆解）＋卡片「52 週」的說法照實際天數＋換匯助手（fx.json、分批規則表、歷史模擬）＋「一眼看懂」呈現原則 |
| `stopA2` | （待排） |
| `stopA3` | （待排） |
| `stopA4` | （待排） |

A0 是兩段式合併（先合併只讀的工具、跑完探測再合併文件），退回要退兩個合併：

```bash
git revert -m 1 <第二次合併的 commit> && git revert -m 1 3782bbe && git push    # 先退文件那一次，再退工具那一次；編號用 git log --oneline --merges -3 查
```

## 2026-09-21～09-23 · A0 新資料來源探測（只測不接）

**為什麼要測**：分析系列 A1～A4 需要 10 年長歷史、美債殖利率、CPI、CAPE、ETF 淨值等這個專案沒抓過的東西。
停點 6～8 的教訓是「雲端的 IP 跟家裡的 IP 待遇不一樣」（台銀在雲端 60 次全被擋），
而分析只會在雲端 15:30 那一輪算，所以「雲端抓不抓得到、能回溯到哪年、15:30 當下最新一筆是哪天」要先量過再決定接什麼。
**這個停點不接任何來源、不改 assets.json、不動排程、不 commit 任何資料檔。**

**改了什麼**（三個新增檔，全部只讀；第二次合併再加三個文件檔）

| 檔案 | 內容 |
|---|---|
| `scripts/probe_analysis_sources.py` | 新增。對 35 項來源各發一個請求（最多 34 個，台銀 0 個），記狀態（可用／降級／失敗／未測）、回溯到、最新一筆、欄位、備註、失敗指紋、耗時。**永遠 exit 0** 但綠燈不騙人：summary 第一行是四種狀態的統計、每個失敗另發 `::warning::`、測完一項就留一份（中途中斷也留得下已測的）。**「可用」的判準逐項寫死、不看 HTTP 200**：Yahoo 同時檢查宣告的粒度（`meta.dataGranularity`）與時間戳的實際中位間距；FinMind 看 `msg`／`status`（它出錯時 HTTP 照樣 200）；主計總處 API 把「還沒公布的月份回 0.0」當陷阱剔除；ETF 淨值「未結出」算降級。**兩列活的對照列**：`00679B.TW` 必須「失敗」、GC=F `range=max&interval=1wk` 必須「降級」，任一被判「可用」就在表頂端印「探測判準失效」。主機**白名單**（台銀永遠拒絕、就算被加進白名單也擋；轉址逐跳檢查；`https://好主機@壞主機/` 這種寫法不算數）；所有請求固定間隔 3 秒（證交所 3.5）；FinMind 一律不重試、第一個 402／403 整組停手改記未測；只有 Yahoo 的 429 等 10 秒重試一次；15.7MB 的大檔用串流讀到需要的那一段就斷線（上限 400KB）；**永遠不關憑證驗證**；結果只准寫到倉庫以外；輸出不帶電腦名稱與本機路徑；00679B 的 Yahoo 代號讀 `data/assets.json`（`.TWO`）。`--dry-run` 只列請求不連網；`--only` 只測某幾組；`--compare` 把兩個環境的結果並排 |
| `scripts/test_probe_analysis.py` | 新增。**100 條離線測試**，餵假回應、完全不連網：白名單與台銀禁令、間隔、不重試、402／403 停手、串流上限、每一種判準（HTTP 200 但月線／HTML／空結果／缺欄位／太舊／哨兵值／0.0 陷阱／未結出…）、對照列失效要吭聲、永遠 exit 0、結果不准寫進倉庫、公開輸出沒有機器名與路徑 |
| `.github/workflows/probe-analysis.yml` | 新增。只有 `workflow_dispatch`（可選 `only` 輸入）、`permissions: contents: read`、同時只准一個在跑、20 分鐘上限。**第一步跑離線測試，紅就到此為止、不發任何真實請求**；探測步驟 `--summary "$GITHUB_STEP_SUMMARY"`；最後一步 `git status --porcelain` 必須是空的 |
| `.gitignore` | 加 `docs/InvestWatch_分析方法目錄_*.md`：分析方法目錄的原始版本含個人資產配置，留在本機當規格來源、不進公開倉庫（A1 再產去識別化公開版） |
| `docs/CHANGELOG.md`、`README.md` | 這一段；README 的進度、回滾表、檔案結構 |
| 本機 `PLAN.md`（不進倉庫） | 新節 7.12（結果表、三行結論草稿、資料條款、三次探測的時間分開記）；7.8 補放棄的來源；7.11 補「FinMind 當天那一筆幾點出現」的觀察。改之前備份到 `backup/PLAN.md.before-A0` |

**怎麼驗證的**

- **順序規則**：正式探測前先跑離線測試，離線測試紅就停、不打任何真實請求（三次探測都照做；workflow 也是這個順序）。
- 離線測試 **100 條全綠**；全套 **251 條全綠**（`python -m unittest discover -s scripts -p "test_*.py"`，既有 151＋新 100）。
- **突變對照 29 個**（工作區複製到暫存目錄→改壞一處→只跑 `test_probe_analysis.py`→必須紅；真倉庫一個位元組不碰）：基準綠，**28 種改壞全部紅**——

  | 改壞的方式 | 結果 |
  |---|---|
  | Yahoo 拿掉「宣告的粒度」這一道 | 2 條紅 |
  | Yahoo 拿掉「實際時間間距」這一道 | 1 條紅 |
  | 兩道都拿掉＝只看 HTTP 200 就說可用 | 4 條紅（含 `test_full_run_states`：對照列 Y-00 被判成可用，`AssertionError: '可用' != '降級'`） |
  | Yahoo 404 的錯誤內容不看了 | 1 條紅 |
  | FinMind 不看 msg／status | 2 條紅 |
  | FinMind 402／403 之後不停手 | 2 條紅 |
  | 台銀那一條禁令拿掉（只剩白名單） | 2 條紅（`HostNotAllowed not raised`） |
  | 白名單不檢查 | 1 條紅 |
  | 轉址不逐跳檢查 | 1 條紅 |
  | 探測程式出錯時回 1 | 1 條紅 |
  | 請求間隔 3 秒改 0.5 秒 | 1 條紅 |
  | 429 重試不限 Yahoo | 1 條紅 |
  | 對照列被判可用也不吭聲 | 2 條紅 |
  | 結果檔可以寫進倉庫 | 1 條紅 |
  | 00679B 用規格寫的 `.TW` | 3 條紅 |
  | FRED 改送瀏覽器 User-Agent | 1 條紅 |
  | 主計總處 XML 把年增率列當成指數 | 3 條紅 |
  | 官方淨值「未結出」也算可用 | 1 條紅 |
  | 大檔不設上限、整檔拉完 | 2 條紅 |
  | FRED 缺值（空字串）硬轉數字 | 2 條紅 |
  | 主計總處 API 解析不出任何月份也不算失敗 | 1 條紅 |
  | 連不上的那一次不算進請求數 | 2 條紅 |
  | 禮貌性的等待算進來源回應時間 | 1 條紅 |
  | 憑證驗不過就 `verify=False` | 1 條紅 |
  | 查網址的那一項照樣報「最新一筆」日期 | 1 條紅 |
  | 主計總處 API 尾端的 0（未公布）當真的數字 | 1 條紅 |
  | 白名單只看網址「長得像」哪一台 | 1 條紅 |
  | 被轉址帶走前已送出的那一跳不計數 | 1 條紅 |

- `--dry-run`：最多 34 個請求；各主機分布如預期；**台銀 0 個**。
- **真實探測**（台北時間；每次都是離線測試綠之後才跑）：

  | 次 | 環境 | 時間 | 結果 | 對照列 |
  |---|---|---|---|---|
  | 1 | 筆電（驗證解析） | 09-21 23:16:45～23:18:42 | 可用 25／降級 3／失敗 2／未測 5，30 次連線（表印 29，連不上那次沒計數，已修） | Y-00 降級 ✔、Y-07 失敗 ✔ |
  | 2 | 雲端 GitHub Actions run 35833365570 | 09-23 15:45:09 由 cron-job.org 觸發、探測 15:46:00～15:47:41 | 可用 23／降級 3／失敗 4／未測 5，30 次 | Y-00 降級 ✔、Y-07 失敗 ✔ |
  | 3 | 筆電（與雲端同時段） | 09-23 15:45 **沒有跑**（S0 待機：任務 20:01 才被啟動、程序 22:36 才執行，包裝腳本在時段外拒跑） | 0 次請求 | — |

  第 1 次實跑抓出探測腳本自己的三個毛病（計時把禮貌性的 3 秒等待算進去、連不上的那一次沒計入請求數、錯誤訊息截掉了真正的原因），
  以及主計總處 API 的「未公布月份回 0.0」陷阱——都補了判準與測試（M21～M28 就是為這些加的對照組）。
  修過的 T-03 判準在 9/21 只用離線樣本驗過，9/23 雲端是第一次對真實端點跑：可用（宣告 549 個月、剔除 2026-09 的 0 之後 548 個月、最新 2026-08＝112.32）。
  兩個環境的差異（`--compare` 雲端 9/23 對筆電 9/21）：狀態不同的只有 **N-01 all_etf.txt 與 N-02 e添富——證交所在雲端回「因為安全性考量，您所執行的頁面無法呈現」**（502／307）；但正式抓取用 `getStockInfo.jsp`＋Referer 在同一種 runner 上每 30 分鐘都成功（9/23 20:08 台股四檔 ok），所以擋的是端點或標頭、不是整站，A1 接之前用正式抓法再測。其餘差異全是「最新一筆」因日期不同。
- 對外請求總數：09-21 共 36 次（完整探測 30＋偵錯 2＋重測 cpi 組 4）；09-23 雲端 30＋筆電 0；**台銀全部 0**。
- 誠實交代：A0 覆述階段（批准前）我對資料端點打了約 100 個請求、還整檔下載了主計總處 15.7MB 的 XML 一次，違反「對來源克制」的精神。
  使用者沒有要補救，但立了新規則：**批准前的偵察只准 (a) 讀本機與倉庫檔案 (b) 讀官方說明文件頁；資料端點留給批准後；大檔先看 Content-Length 或分段讀。**
- 結果本身寫在本機 `PLAN.md` 7.12（含資料條款與三行結論草稿），這裡只留摘要：
  Yahoo 長歷史要用 `period1=0&period2=<now>`（`range=max` 無聲變月線）、00679B 只有 9.7 年；證交所的 all_etf.txt 與 e添富 在雲端被擋（正式抓法沒被擋，A1 再測）；FinMind 各表都夠 10 年但 15:30 拿到的是前一交易日、
  匯率當天那一筆 09-21／09-22 兩天都要到晚上才出現；FRED 三條可用但條款禁止儲存、要誠實 UA；台灣 CPI 用主計總處 API（XML 憑證鏈驗不過）；
  CAPE 只有 multpl.com（★ 級）；淨值長歷史只有 e添富的 00646，00679B 得自己每天累積。

**怎麼退回**

- 第二次合併（文件＋`.gitignore`）：`git revert -m 1 <第二次合併的 commit> && git push`（它是 3782bbe 之後的第一個合併，`git log --oneline --merges -3` 可查）。
- 第一次合併（三個只讀的工具檔）：`git revert -m 1 3782bbe && git push`。沒有任何正式流程引用這三個檔，退回不影響抓取、排程與網站。
- 標籤 `stopA0` 打在分支上第二次合併前的最後一個 commit（`git log --oneline stopA0 -1` 可查）。

## 2026-12-23 · 停點 AI1 請 Claude 分析（雲端施工、接收模式；私人 workflow 需新增；2027-01-02 合併 1f5c1ff）

分析分頁最下面多一段「請 Claude 分析」：選一個標的與大腦、按送出，使用者**自己私人倉庫**的 workflow 呼叫 Claude API，把一份只列事實與要考慮的點的白話報告寫回私人倉庫，分析分頁讀回來顯示。**報告不下進出的指令、不給合計的評等、不自己生價位；公開倉庫不存任何代號、日誌、要求、報告或金鑰。** 這一包是公開倉庫的這一半：純計算的 `scripts/ai_report.py`、分析頁的 `js/ask.js`、兩份給私人倉庫用的範本。排程、公開倉庫的 workflow、資料檔、`assets.json`、`net_policy.py`、`js/storage.js`、`js/analysis.js` 一個字都沒動。做法與規則寫在 `docs/ANALYSIS.md` 5.15。

**私人 workflow 需新增**：上線後要在私人倉庫放 `.github/workflows/ai-analyze.yml`（內容＝`docs/ai-workflow.example.yml`）與 `ai/config.json`（照 `docs/ai-config.example.json`，填模型代號），並把 Claude API 的金鑰存成私人倉庫的 Secret `ANTHROPIC_API_KEY`。這三樣都只有倉庫主人能做；沒做之前，分析頁那一段按「讀取」會寫明「私人倉庫還沒有設定」，其他什麼都不會發生。

**改了什麼**

- `scripts/ai_report.py`（新；不連網、不 import 任何連線用的套件；只在私人倉庫的 Actions 裡跑）。四個子指令：
  - `pending`：列出 `ai/inbox` 裡還沒有結果的要求，由舊到新，一次最多 `PENDING_MAX` 筆。
  - `adhoc-args`：要求看的是不在清單上的代號時，印出 `analyze.py --adhoc` 要的參數（不含 `--out`）。
  - `prepare`：檢查要求與私人設定檔 → **先**看這個月的次數到上限了沒有 → 讀 `journal/*.md` 的全文（超過 `journalMaxChars` 就拒絕，不截斷）→ 收集這個標的的數字（清單上的讀公開倉庫的 `data/latest.json` 與 `data/analysis/*.json`；不在清單上的讀私人倉庫**當天**的試算結果）→ 使用者兩個價位都填了才算風險報酬比 → 寫出 `call.json`（要送給 API 的模型、思考強度、輸出上限、規則、內容）。不該送的（超過次數、設定不對、日誌太長、要求不對、當天沒有試算結果）直接寫出「沒有送出」的結果檔。
  - `finish`：讀 API 的回應 → 只有 API 真的回了訊息才把這個月的次數加一 → 依結束原因分成完成／回答被截斷／Claude 沒有回答／失敗，各有自己的狀態 → 檢查五個固定的段落少了哪幾段、有沒有出現守門清單上的詞（照樣顯示、列在 `flaggedWords`）→ 寫 `ai/reports/<編號>.json`、`ai/index.json`、`ai/usage.json`，把要求檔從 `ai/inbox` 拿掉。
  - 兩層禁寫：`--private`、`--work` 落在公開倉庫目錄裡就結束；之後每一次寫檔都要在這兩個目錄底下。`--work` 不可以在私人倉庫裡面。程式壞掉時也會寫一筆「失敗」的結果，畫面不會空等。
  - 規則（`system_prompt()`）裡不准用的詞直接取自 `scripts/test_analysis_guards.py` 的清單，這支程式自己不寫死任何一個。
- `docs/ai-workflow.example.yml`（新；私人倉庫用的範本）：`ai/inbox/**` 有新檔就跑；權限只有 `contents: write`；公開倉庫 main 唯讀取出、不留 credential；呼叫 Claude API 的是範本裡的一小段 Python（官方 SDK、串流、取最後的訊息、不重試；失敗照實寫進回應檔），金鑰只交給那一個程式；最後把 `ai/`（與 `adhoc/`）commit 回私人倉庫，訊息不含代號。
- `docs/ai-config.example.json`（新；私人倉庫 `ai/config.json` 的範本）：兩個大腦、預設、每月 30 次。**故意不寫模型代號**（填的是佔位字，不改就會被 `prepare` 拒絕）；公開倉庫的程式、頁面、範本裡沒有任何模型代號，有測試釘住。
- `js/ask.js`（新）、`analysis.html`：`#adhoc` 後面多一段 `#ask`。開頁不讀任何東西；按「讀取」才讀私人倉庫的設定與清單、公開的 `data/latest.json`。送出＝先 `Storage.testConnection()` 確認倉庫是私人的，再用原本就有的 `Storage.saveFile` 把要求寫進 `ai/inbox/<編號>.json`；之後每 20 秒讀一次結果、最多 36 次。報告的文字一律先跳脫，只認「## 標題」與「- 條列」。金鑰與模型代號不進畫面。`analysis.html` 的 meta description 補了幾個字（同一個標籤，內容變長）。
- `scripts/test_analysis_guards.py`：`CORE_FILES` 加這一段的 7 個檔（擋字與隱私掃描都掃得到它們）。這是要先給 David 看 diff 的檔，只加了這 3 行。
- 五個頁面的 css/js 版本號 `20261222-1` → `20261223-1`（`scripts/bump_assets.py`）；`scripts/test_theme.py` 釘住的那一行跟著換。`settings.html`、`records.html` 是要先給 David 看 diff 的檔，這次只有版本號那幾行。
- `scripts/mutations_feature/AI1.json`（新）：F-AI1-01～51。`MUT1.json`、`WK1.json`、`FS1.json` 與 `scripts/mutations/` 沒有動。
- 文件：`docs/ANALYSIS.md` 新的 5.15 與第 5 節標題；`README.md` 檔案結構、「請 Claude 分析（AI1）怎麼用」一段、回滾表一列。

**跟 11/8 設計稿、12/23 草稿不同的地方**

- **送出不是觸發 workflow，是寫一個要求檔**。草稿第 8 點原本要在 `js/storage.js` 加一個觸發 workflow 的函式，使用者的 GitHub 金鑰要多開 Actions 的讀寫權限。改成把要求寫進私人倉庫的 `ai/inbox/`、私人 workflow 看到新檔就跑：金鑰不必多開權限（權限越少越好）、`js/storage.js` 與 `settings.html` 的內容不必改、每一筆要求都留在檔案裡不會漏。
- **真的呼叫 Claude API 沒有在任何地方實測**。公開倉庫的驗收機與外部審查都沒有金鑰（11/3 的原則）。測試用假的回應走完 `prepare` → 呼叫 → `finish`，範本裡呼叫 API 的那一小段配假的 SDK 跑過。第一次真的呼叫是上線、私人倉庫設定好之後使用者按的那一次；那一次要核對結果檔與實際用量。
- **不開 API 的自動改用別的模型**：選了哪個大腦就是哪個，沒有回答就照實寫成「Claude 沒有回答」。
- 設計稿把整段放私人倉庫；這裡只有 workflow 與設定檔在私人倉庫，計算與檢查在公開倉庫（才有測試、突變、外部審查與審查代理）。在網站上輸入日誌這一版不做。

**既有測試的改動**（其他既有測試一條都沒改，既有突變一個都沒動）

1. `test_analysis_guards.py`：`CORE_FILES` 加 7 個檔（見上）。
2. `test_theme.py`：版本字串。

**怎麼驗的**

- 新測試（假的私人倉庫、假的回應；代號、名稱、數字都是隨手編的）：`test_ai_report.py` 78 條（設定檔決定模型、強度與輸出上限；每月次數的邊界、月份照台北時間、只有真的回了才加一；日誌全文、剛好到上限、超過就整份拒絕、只讀 `journal/` 底下的 `.md`；數字從哪幾個檔來、長清單不送、缺的照實寫；不在清單上的代號只用當天的試算；風險報酬比的算法與四種不算的情況；要求的每一種錯；規則的字句與五個標題；每一種結局；清單與待處理；兩層禁寫與不連網；範本裡呼叫 API 的那一段配假的 SDK；命令列從頭到尾；常數只有一份）、`test_ask_js.py` 22 條（無頭瀏覽器開 `test_ask.html` 的 18 題，加 3 條看原始碼的）。
- 突變（`python scripts/mutations/run_mutations.py F-AI1-01 … F-AI1-51 --no-baseline`）：51 個**全部紅**。另外把改到同一批檔案或測試的既有突變 61 個重跑一遍，結果跟預期一致。`--check-anchors`：732 個錨點都剛好出現一次（施工前 681 個）。
- 全套 `python -m unittest discover -s scripts -p "test_*.py"`（雲端 Python 3.13、有瀏覽器）：施工前 1372 條 → 施工後 1472 條全綠（跳過 3 條：沒有鹽）。
- 首屏請求數：`test_dashboard_requests_js.py` 全綠；`index.html` 不載 `js/ask.js`（有測試）。
- DOM 只增不減：施工前後各用無頭瀏覽器開 `index.html` 與 `analysis.html`（本機 127.0.0.1 的伺服器、倉庫現在的資料）逐行比。`index.html` 一行不差（只有走勢小圖的亂數 id 不同）；`analysis.html` 舊的每一行都在、多 18 行（新的那一段、它的樣式、多載的一支 js），另外 meta description 那一行內容變長。
- 守門：新加的 7 個檔與改過的文件，擋字與隱私掃描都是 0 筆；`docs/ANALYSIS.md` 79 KB（上限 120 KB）。
- 上線後要看的：私人倉庫三樣設定好之後按第一次——私人倉庫的 Actions 有跑、`ai/reports/` 有結果檔、`ai/usage.json` 這個月是 1、分析頁顯示報告與固定聲明；核對那一次實際用了多少 token。

**第二包（2026-12-24）：第一包在筆電的全套測試紅 1 條，修掉**

- 為什麼有這一包：第一包在雲端（Linux）全套 1472 條全綠，套到筆電（Windows）之後 `test_ai_report.py` 的 `test_end_to_end_through_the_command_line` 紅：`pending` 印出來的編號後面應該是 `\n`，筆電上是 `\r\n`。Windows 預設把印到標準輸出的每一行結尾換成 `\r\n`；`scripts/ai_report.py` 開頭只把標準輸出的編碼設成 UTF-8，沒有固定換行。筆電照規則停在推送之前，沒有開 PR。
- 改了什麼：`scripts/ai_report.py` 開頭那一行加 `newline="\n"`（1 行，另加 2 行說明）。私人 workflow 跑在 Linux 上，本來就不會多 `\r`，行為沒有變；變的是在 Windows 上跑測試或手動執行時，`pending`、`adhoc-args` 印出來的每一行不再帶 `\r`。其他檔的程式沒有動。
- 測試：`test_ai_report.py` 78 → 79 條。新的一條 `test_printed_lines_end_in_a_plain_newline_on_every_system` 先把標準輸出換成「會自動補 `\r` 的那一種」（等於 Windows 的預設）再跑真的程式，`pending` 與 `adhoc-args` 印出來的位元組只能是 `\n` 結尾；這樣在 Linux 的驗收機上也抓得到同一個問題，不必等到 Windows 才紅。
- 突變：`AI1.json` 加 F-AI1-52（拿掉 `newline`）。**紅**（雲端實跑）。F-AI1-01～51 一個字都沒動；733 個錨點都剛好出現一次。
- 全套（雲端 Python 3.13、有瀏覽器）：1472 → 1473 條全綠（跳過 3 條：沒有鹽）。前端、文件的規則、範本、五個頁面的版本號都沒有動，所以這一包沒有要先給 David 看 diff 的檔。
- 沒有外部審查的意見要回（第一包沒有推上去、還沒有 PR），所以沒有 `replies.md`。

**第三包（2026-12-24）：外部審查（Codex）第 1 輪 3 條 P1——兩條採納並修，一條不採納、等 David 裁決**

- 留言 5042031186（`docs/ai-workflow.example.yml`，取出私人倉庫那一步）**採納並修**。意見是對的：同時送兩筆時第二次執行會排隊，但 checkout 預設取出的是「觸發它的那個 commit」，看不到第一次寫回的結果與次數，第一筆會再送一次（多付一次錢）、次數也數錯。範本改兩處：取出私人倉庫時指定 `ref: main`；讀待處理清單之前先 `git pull --ff-only` 更新到最新，更新不了就整次不處理。
- 留言 5042031197（`scripts/ai_report.py`，`collect_symbol`）**採納並修**。意見是對的：同一個代號今天稍早成功過、這一次重跑失敗時，範本的 `|| true` 把失敗吞掉，`prepare` 只看「代號對、日期是今天」就收下稍早那一份（類別、費用率可能都不一樣）。改成把結果綁在這一次的試算與這一筆要求上：範本把這一次試算的結束碼寫進暫存目錄的 `adhoc.exit`（不再 `|| true`）；`prepare` 要結束碼是 0、狀態檔是成功而且說產生的就是這一份、結果裡的類別與費用率跟要求一樣，才用。任何一樣不對就拒絕並附這一次的錯誤。
- 留言 5042031203（`docs/ai-workflow.example.yml`，呼叫 Claude API 那一段）**不採納**（P1 不採納要 David 的裁決，這一包先把理由寫明）。意見要的是把 Claude API 的主機加進 `scripts/net_policy.py` 的白名單、讓呼叫經過同一套檢查。不照做的理由：那一份白名單管的是**公開倉庫自己的程式**可以連哪裡，加進去等於放寬公開程式的連線範圍，而公開倉庫的程式、workflow 與測試都不連這個主機（有測試釘住：`ai_report.py` 不 import 任何連線用的套件、公開的 workflow 不跑它也不碰金鑰）；`net_policy.py` 是動不得的檔，這一段的規格第 3 節也寫明不改；呼叫發生在倉庫主人自己的私人倉庫、用他自己的金鑰，是他 12/23 看過草稿同意的做法。意見裡有道理的那一半照做了：呼叫的那一段把主機寫死（`API_BASE_URL`），環境變數改不掉，並加了離線測試。
- 改到的檔：`scripts/ai_report.py`（`ADHOC_EXIT_FILE`、`adhoc_exit_code`、`same_expense_ratio`、`collect_symbol` 多三道檢查）、`docs/ai-workflow.example.yml`（上面四處）、`scripts/test_ai_report.py`、`scripts/mutations_feature/AI1.json`、`docs/ANALYSIS.md` 5.15 三處、這一段。前端、五個頁面、要先給 David 看 diff 的檔都沒有動。**私人 workflow 還沒有放進私人倉庫，所以這次改範本不需要任何人更新已經在跑的東西。**
- 測試：`test_ai_report.py` 79 → 87 條。新的 8 條：重跑失敗不拿稍早的結果、沒有結束碼不送、狀態檔要是這一次成功產生這一份、類別不一樣不用、費用率不一樣不用、範本把結束碼交給 `prepare`、呼叫只連寫死的主機（故意給一個別的主機的環境變數）、用真的 git 走一次「落後的那一份照範本那一行更新之後，待處理的只剩還沒做的那一筆」。原有的試算測試只改了假資料（補上結束碼與狀態檔），斷言沒有放寬。
- 突變：`AI1.json` 加 F-AI1-53～61（9 個）。**全部紅**（雲端實跑）；F-AI1-01～52 一個字都沒動，重跑也都照舊。742 個錨點都剛好出現一次。
- 全套（雲端 Python 3.13、有瀏覽器）：1473 → 1481 條全綠（跳過 3 條：沒有鹽）。
- 回覆表：這一包附 `replies.md`，三條各一列。

**第四包（2026-12-25）：外部審查（Codex）第 2 輪 1 條 P1——採納並修**

- 留言 5047712065（`scripts/ai_report.py`，`collect_listed` 組成本的那一段）**採納並修**。意見是對的：標的沒有成本項目時一律送「不適用或資料不足」一句；而且讀 `cost.json`、`static-costs.json` 時把不在的檔當成空的內容，檔案不在也落進同一句。Claude 分不出「這一類本來就沒有」「該有還沒有」「檔案讀不到」，違反 AGENTS.md 鐵則 6。
- 改法：沒有數字的每一項都寫明是三種狀態的哪一種（`noData`＝不適用／資料不足／暫時讀不到，原因以那個狀態詞開頭；字跟系統提示第 4 條、跟卡片上的一樣）。`read_analysis` 記住每一個分析檔在不在，不在就是「暫時讀不到」，不當成空的內容。
- 成本各項的適用範圍跟卡片同一套（`js/card-analysis.js` 的 `costAspect`；不適用的原因一字不差，有測試對著那個檔釘住）：黃金存摺與條塊看自己那一段；匯率看換匯檔的即期價差；ETF 看折溢價與追蹤差；指數、個股、加密貨幣、原物料沒有可比的動態成本＝不適用。靜態費用表另外一項：股票與 ETF 該有（沒收到＝資料不足），其他類別沒有（不適用）。不知道是哪一類就不說不適用。成本檔裡「這一輪沒算出來、只剩原因」的那一段＝資料不足並帶原因；別的標的的追蹤差不拿來充數。
- 同一個毛病在同一個函式的其他項也有，一起修（不然同一條規則下一輪還會被提）：風險、趨勢、財報、相關原本在 `risk.json` 不在時寫成「資料不足」，現在是暫時讀不到；狀態檔、換匯檔、拆解檔不在也各自寫明；趨勢的日線檔讀不到（分析檔寫 `error`）＝暫時讀不到；財報那一筆的 `status` 換成三種狀態的字（`notApplicable`／`noSource`／其他）；匯率位置與拆解不屬於這個標的時寫不適用。`data/latest.json` 不在＝這一筆要求被拒絕並寫明讀不到，不再說成「清單上沒有這個標的」。分析檔的內容不是物件＝大聲失敗。
- 系統提示第 4 條改成寫明三種狀態各是什麼、照資料寫的那一種說、三種不混成一句。其餘各條一個字沒動。
- 沒有動的：算法與任何數字、要求檔與結果檔的格式、前端（`js/ask.js`、`analysis.html`）、workflow 範本、每月次數與花費的兩道保險、tier2 的檔。
- 改到的檔：`scripts/ai_report.py`、`scripts/test_ai_report.py`、`scripts/mutations_feature/AI1.json`、`docs/ANALYSIS.md`（5.15 兩句）、`docs/CHANGELOG.md`。
- 測試：`test_ai_report.py` 87 → 113 條。新的 26 條：意見要的三種情境各一條（這一類沒有、該有還沒有、檔案不在），同一個標的同一項在三種情境得到三句不同的話，每一類各自的不適用原因，個股沒有動態成本但固定費用照列，黃金三個標的各看自己那一段，那一段沒有或這一輪失敗，追蹤差，匯率，不知道類別，原因跟卡片一字不差，風險檔／狀態檔／拆解檔不在，匯率位置，趨勢，財報的三種 `status`，沒有財報那一塊時照類別，`latest.json` 不在，內容不是物件，整包掃一遍每一句原因只以一個狀態詞開頭，分析檔自己的 `state` 欄位原樣送出，文件寫了這一段。原本 4 條跟著改（期望的字換成新的說法；趨勢的假資料補齊欄位）。
- 突變：`AI1.json` 加 F-AI1-62～96（35 個）。**全部紅**（雲端實跑）；F-AI1-01～61 一個字都沒動，重跑也都照舊。777 個錨點都剛好出現一次。
- 全套（雲端 Python 3.13、有瀏覽器）：1481 → 1507 條全綠（跳過 3 條：沒有鹽）。
- 回覆表：這一包附 `replies.md`，一列。

**第五包（2026-12-25）：驗收審查的兩條必改**

- 風險報酬比「沒有現價」那一句原本兩種情況共用、狀態詞也用錯。現在分開寫：不在清單上的代號只有週線的統計，這一版不算＝不適用；清單上的標的這一輪沒抓到現價＝暫時讀不到。兩種都不印比值。規格沒寫不在清單上的代號怎麼辦，由 David 決定：不算。
- 呼叫 Claude API 的那一段明寫不重試（`.with_options(max_retries=0)`）。官方 SDK 預設會自己重試，原本只有註解寫不重試。
- 順手：從頭到尾的那一條測試改挑「有現價的」第一個標的，不會因為某一天剛好沒抓到價而無故變紅。
- 沒有動的：有現價時的算法、前端、tier2 的檔。
- 測試：`test_ai_report.py` 113 → 116 條（清單上的沒抓到價、不在清單上的代號、不重試）。突變加 F-AI1-97～99（3 個），全部紅；F-AI1-01～96 一個字都沒動。780 個錨點都剛好出現一次。
- 全套（雲端 Python 3.13、有瀏覽器）：1507 → 1510 條全綠（跳過 3 條：沒有鹽）。

**怎麼退回**

- 合併前：分支還沒進 main，不必退。
- 合併後：主目錄 `git revert -m 1 1f5c1ff && git push --no-verify`（請 David 在主目錄的終端機下，要加 `--no-verify`；不改寫歷史、不刪標籤）。退回後分析分頁沒有那一段。私人倉庫的 workflow、設定檔、金鑰與已經產生的報告都還在；之後如果還有要求檔進來，workflow 會因為公開倉庫沒有 `ai_report.py` 而失敗，不會呼叫 API、不花錢。要連私人倉庫那一半也停掉，刪掉私人倉庫的 `.github/workflows/ai-analyze.yml` 與 Secret 即可。`scripts/mutations_feature/AI1.json` 跟著消失；排程、其他 workflow、資料檔不受影響。

## 2026-12-20 · 停點 FS1 個股財報事實＋EPS 推算（雲端施工、接收模式；2026-12-23 合併 195cae7）

**合併紀錄（2026-12-23）**

- David 手打「放行 FS1」，程式開通行證，只准合併分支 `feat/stopFS1` 的頂端 `e9dad90`。標籤 `stopFS1` 在 `8676450`（第一包的頭），其後尚有 `121cd84`（第二包，Codex 第 1 輪的 P1）、`e9dad90`（第三包，David 2026-12-22 裁決丙：畫面逐季標出淨利用的是哪一種），同一個合併。
- 合併 commit **195cae7**（`--no-ff`；第一個 parent 是 main 的 8f0bf05，第二個是分支的 e9dad90）。合併在另一個暫時的 worktree 做，主目錄留在 main、排程照跑。推送前的檢查印的是「David 放行的合併」。
- 合併後的樹上全套測試 1372 條全綠（Python 3.12、Chrome，有帶鹽；main 1300 條，加這一段的 72 條）。
- **外部審查（Codex）**：3 輪（上限 4）。第 1 輪（`8676450`）1 條 P1（淨利欄位拿了綜合損益總額），第二包修掉；第 2、3 輪（`121cd84`、`e9dad90`）沒有新意見。
- **驗收機**（`e9dad90`）：1372 條測試（1369 過、3 條跳過＝驗收機上沒有鹽）；突變 679 個（main 623 個）、紅 678、存活的只有已知例外 M105；既有突變沒有動、既有測試沒有刪（被改 6 條，理由見「既有測試的改動」）。
- **審查代理**（Fable 5.2）：驗收第 1 輪（`121cd84`）升級給 David（歸屬母公司淨利的口徑跟規格字面不同，沒有裁決）；David 裁決選丙（`裁決-20261222-214133.md`）；驗收第 2 輪（`e9dad90`）批准。
- **跟規格字面不同的地方，第二包那一條**：規格第 1 節把綜合損益表的 `EquityAttributableToOwnersOfParent` 當成「歸屬母公司淨利」，其實是綜合損益總額；改成來源直接給的那一列優先、沒有就用本期淨利並用公布的 EPS 核對（差 5% 以內才用）、對不上寫資料不足。以 David 2026-12-22 的裁決為準。
- **合併後第一個 15:30 要核對**（第一次真的抓 FinMind；施工時雲端與驗收機都連不到）：`risk.json` 有 `fundamentals`、台積電那一筆是 `ok`；最近三季單季 EPS 對得上公開的季報；每一季的 `netIncomeSource` 是 `direct` 還是 `checked`；挑一個第四季對公開的單季 EPS；`status.json` 請求數多 4、沒有新的錯誤。
- 這一筆文件 commit 只改 README 的回滾表與這一段的標題與合併紀錄；沒有動程式。

台股個股（目前只有台積電）的卡片多第五個面向「估值」，分析分頁多一段「財報」。**只列事實與標明「推算」的數字**：不加總、不打分，沒有任何進出的字眼、目標價或停損。數字只在雲端 15:30 那一輪由 `scripts/analyze.py` 向 FinMind 抓四個資料集算好，放在 `data/analysis/risk.json` 的 `fundamentals`；前端只讀，不新增任何檔或請求。排程、workflow、資料檔、`assets.json`、白名單一個字都沒動。

**改了什麼**

- `scripts/analyze.py`：新的一段 `fs_*` 與 `build_fundamentals`，`run()` 把結果放進 `risk["fundamentals"]`、方法說明放進 `risk["method"]["fundamentals"]`，抓不到的原因併進 risk.json 的 `problems` 與 status.json 的 `errors`。
  - 哪些標的：資產類別是個股、id 是台股代號的才抓（`TaiwanStockPER`、`TaiwanStockFinancialStatements`、`TaiwanStockMonthRevenue`、`TaiwanStockBalanceSheet`，每個個股每輪 4 個請求，主機是白名單上本來就有的那一個）。每個標的一筆，`status` 四種：`ok`、`notApplicable`（不是個股）、`noSource`（個股但這一版沒有來源，例如美股個股）、`unavailable`（這一輪抓不到；不帶任何舊數字，只把推算紀錄原樣帶著）。
  - 三個比率：現值、資料日期、近 5 年與近 10 年的百分位（視窗裡比現在低的日子佔幾 %，一樣的不算；來源寫 0 或空白的日子不算；涵蓋不到九成寫資料不足）。
  - 估值的三態在這裡判：本益比的近 10 年百分位低於 `FS_PER_LOW_PCT`＝low、高於 `FS_PER_HIGH_PCT`＝high、其餘＝mid；門檻只有這一份，JSON 帶著 `thresholds`。
  - 季報：最近 8 季的單季 EPS、營收、歸屬母公司淨利、淨利率（只收已結束的季末日）；近四季 EPS；ROE（近四季歸屬母公司淨利 ÷ 期初期末平均權益）。缺一季就寫資料不足。
  - 月營收：最近 13 個月與年增率；月份只認 `revenue_year`／`revenue_month`（來源的 `date` 是次月 1 日）；還沒結束的月份不收。
  - EPS 推算（`label` 是「推算」）：下一季營收＝已公布月份的實際值＋還沒公布的月份用已公布的最近 3 個月平均代入；淨利率取最近 4 季的最低／平均／最高；股數＝股本 ÷ 10，先回算最新一季的 EPS、跟公布的差超過 5% 就不推算；全年＝已公布各季＋還沒公布各季的推算。
  - 推算對實際的紀錄 `forecastLog`：某一季的實際 EPS 公布後，把公布前最後一次推算的區間與實際值記一筆；只增不改、同一季不記第二次。`pendingForecasts` 是還沒公布的季最後一次的推算。
  - `--offline` 不抓財報、沿用上一輪抓到的那一筆；`--dry-run` 只印會抓哪四個資料集。
- `js/plain.js`：`ASPECTS.valuation` 從「A3 起才有」換成正式的：狀態詞「本益比偏低／中間／本益比偏高」、圖示用色點、附註「跟自己過去比」；`valuationRule`（規則句的門檻從 JSON 拿）、`valuationState`（三態照 JSON 的 `state.key`，不拿百分位比門檻）；五個白話模板 `ratio`、`epsTtm`、`roe`、`revenueYoy`、`epsForecast`（推算句一定寫「這是推算，不是公布的數字」）。
- `js/card-analysis.js`：面向清單多 `valuation`（排最後；原本那一行不動，另加一行）、`valuationAspect`（純函式，只讀 `ctx.risk.fundamentals`）。細節列本益比、股價淨值比、殖利率、近四季 EPS、ROE、最新月營收年增、下一季與全年 EPS（後兩列的資料標籤是「推算」），並連到分析分頁。舊的分析檔還沒有財報那一塊時：個股寫資料不足與原因，其他類別不適用。
- `js/analysis.js`、`analysis.html`：成本後面多一段 `#fundamentals`（比率表、單季 EPS 長條、季表、月營收表、推算的依據與「推算對實際」的紀錄；不適用的標的不列）；總覽表自動多一欄「估值」。
- `js/glossary.js`：7 個新詞（本益比、股價淨值比、殖利率、EPS、ROE、月營收年增、推算）。
- 五個頁面的 css/js 版本號 `20261109-1` → `20261220-1`（`scripts/bump_assets.py`）。`settings.html`、`records.html` 是要先給 David 看 diff 的檔，這次只有版本號那幾行；不換版本號的話，瀏覽器可能拿新的卡片程式配舊的白話層。
- `scripts/mutations_feature/FS1.json`（新）：F-FS1-01～37。`MUT1.json`、`WK1.json` 與 `scripts/mutations/` 沒有動。
- 文件：`docs/ANALYSIS.md` 新的 5.14、面向 1 與面向 4 各補一句、第 6 節表格的估值列與那一段說明、下一步；`README.md` 檔案結構三行與回滾表一列。

**跟規格字面不同的地方**

- **明細也放在 risk.json，沒有另開 `data/analysis/fundamentals.json`**。兩個原因：雲端的發布程式（保護檔）只提交清單上的分析檔，新檔不會被推上去；既有的測試釘住「首屏之後最多 5 個請求、展開卡片不再抓任何檔」。放進 risk.json 之後，規格「首屏請求數不得增加」自動成立，突變清單裡「首屏多抓明細檔」那一項也就沒有對象（請求數由 `test_dashboard_requests_js.py` 照舊釘住）。代價：退回時這一塊連同推算紀錄會在下一次 15:30 消失。
- **真實數字沒有在施工時核對**。雲端施工的機器與驗收機都連不到 FinMind，測試全部用假資料（代號 9999、營收 300／400／500）。規格寫的「2330 的 2026 Q1～Q3 單季 EPS」留到合併後第一個 15:30 核對。
- **狀態詞**寫「本益比偏低／本益比偏高」，「跟自己過去比」放在圖示旁的附註與規則句裡（狀態詞本身要短）。
- 規格的「讀檔失敗當成資料不足」對應到這裡是「這一輪抓不到」：後端、卡片、分析頁各有一個突變。

**既有測試的改動**（理由逐條；其他既有測試一條都沒改，既有突變一個都沒動、662 個錨點都剛好出現一次）

1. `test_aspects.html`：面向的順序與個數四個 → 五個；台積電那張卡「不畫成本」的兩處，圖示從三個變四個（多估值）；資料標籤的檢查式多認「推算」；詞表與假的 risk.json 加估值。規格把估值排在最後。
2. `test_aspects_js.py`：測試頁的題數 27 → 33；趨勢接線那一條切原始碼的終點改成估值那一段的開頭（`valuationAspect` 現在排在 `trendAspect` 與 `BUILDERS` 之間），其餘斷言不動。
3. `test_analysis_page.html`：總覽表的表頭多「估值」、每列 7 → 8 格、細節跨 7 → 8 欄、「四個面向各一塊」→ 五個（指數的估值是不適用，不印規則）；假的 risk.json 加財報那一塊、測試頁多一個區塊。`test_analysis_page_js.py`：題數 39 → 45、區塊清單多 `fundamentals`。
4. `test_dashboard_requests_js.py`：詞表加估值，其餘一字不動（請求數的斷言沒變）。
5. `test_plain.html`：估值的狀態詞那一行改成新的三個詞；模板測試表加 5 個新模板。`test_plain_js.py`：題數 13 → 15。
6. `test_theme.py`：版本字串。

**怎麼驗的**

- 新測試（假數字）：`test_analyze.py` 124 → 166 條（百分位的邊界與視窗起點、涵蓋不足、0 與空白、門檻 20／80 剛好等於算中間、只收已結束的季、近四季與 ROE、缺季不硬加、月份歸屬、不偷看未結束的月、13 個月與年增、0／1／2／3 個月已公布四種情境、全年合計、跨年、缺季沒有全年、股數檢查、推算一定帶標記、紀錄只增不改、四種 status、只連白名單上那一個主機且剛好 4 個請求、HTTP 200 裡的失敗、離線、上一輪的檔讀不懂、輸出沒有禁用的鍵與字、整輪跑完寫進 risk.json 且沒有新檔、時段不對不跑、文件的數字等於常數）；`test_aspects_js.py` 33 → 40 條；`test_analysis_page_js.py` 51 → 57 條；`test_plain_js.py` 21 → 23 條。
- 突變（`python scripts/mutations/run_mutations.py F-FS1-01 … F-FS1-37 --no-baseline`）：37 個**全部紅**。另外把改到同一批檔案或測試的既有突變 71 個重跑一遍，結果跟預期一致。
- 全套 `python -m unittest discover -s scripts -p "test_*.py"`（雲端 Python 3.13；這一次雲端裝得起瀏覽器，瀏覽器那幾組也跑了）：施工前 1300 條全綠 → 施工後 1357 條全綠（跳過 3 條：沒有鹽）。
- 首屏請求數：`test_dashboard_requests_js.py` 全綠（用倉庫現在的資料開真的儀表板：首屏的請求與之後那 5 個都沒變；台積電那張卡多一個「估值：資料不足」的圖示，因為 risk.json 還沒有財報那一塊）。
- DOM 只增不減：施工前後各用無頭瀏覽器開 `index.html` 與 `analysis.html`（本機 127.0.0.1 的伺服器、倉庫現在的資料），每個標籤一行逐行比（版本號與走勢小圖的亂數 id 先換成固定字）。`index.html` 舊的每一行都在、多 46 行；`analysis.html` 多 197 行，舊的 30 行不再原樣出現，全部是同一個元素多了東西（14 列多 `data-s-valuation`、14 個細節列跨欄 7 → 8、總覽表的說明句多列「估值」欄名、頁面描述多「個股財報」）。沒有任何元素或文字少掉。
- 上線後要看的：合併後第一個 15:30，`risk.json` 有 `fundamentals`、台積電那一筆是 `ok`、最近三季的單季 EPS 對得上公開的季報；卡片的估值從「資料不足」變成三態之一；`status.json` 的請求數多 4、沒有新的錯誤。

**第二包：Codex 第 1 輪 1 條 P1，採納並修**（留言 4992091947，`scripts/analyze.py`）

- 意見：綜合損益表裡 type 叫 `EquityAttributableToOwnersOfParent` 的那一項，FinMind 的官方欄位範例寫的是「綜合損益總額歸屬於母公司業主」，不是歸屬母公司淨利；第一包把它當淨利，含其他綜合損益時，季表的淨利率、ROE、EPS 推算的分子都會錯，差超過 5% 時還會被誤判成股數不符。查過官方說明，意見是對的：範例那一季它比本期淨利多了 7% 左右。這也是 11/29 規格第 1 節寫錯的地方（規格說那一項是「歸屬母公司淨利」）。
- 改了什麼（只動 `scripts/analyze.py`、測試、突變清單與文件；前端一個字都沒動，所以不必再換版本號）：
  - 欄位的對應分開：`FS_EQUITY_PARENT` 只在資產負債表用（歸屬於母公司業主之權益）；綜合損益表用 `FS_NET_INCOME`（`IncomeAfterTaxes`，本期淨利）。綜合損益表裡同名的那一項從頭到尾不拿來算任何獲利數字。
  - 歸屬母公司淨利怎麼來（`fs_direct_parent_net`、`fs_parent_net`）：來源直接有「淨利（淨損）歸屬於母公司業主」那一列（只看來源附的中文科目名，要有「淨利」與「歸屬於母公司」、沒有「綜合損益」；同一天兩列數字不一樣就不用）就用它；沒有的話用本期淨利（含非控制權益），而且只在它除以那一季的股數之後、跟公布的 EPS 差不超過 5%（`FS_SHARE_CHECK_PCT`，沿用同一個門檻）時才用；對不上就是資料不足、原因照實寫。
  - 每一季多記 `netIncomeSource`（`direct`／`checked`）或 `netIncomeReason`；ROE 與推算算不出來時，原因後面帶第一個缺的季與它的原因。`notes` 多一句交代（`FS_NET_NOTE`，分析分頁原本就會印 notes）。
  - 為什麼不是「沒有直接給就一律資料不足」：照官方範例，來源多半沒有直接給的那一列；一律資料不足的話，淨利率、ROE 與推算在真實資料上會全部空白。本期淨利先用公布的 EPS 核對過再用，非控制權益不小的公司會被擋下、寫明原因。
- 測試：`test_analyze.py` 的假資料改成照來源實際的樣子（綜合損益總額一律比淨利多 50；本期淨利另外一列），新增 `TestFundamentalsNetIncome` 7 條（綜合損益總額不會被當成淨利、沒有本期淨利時寫資料不足而不是拿它頂替、直接給的那一列照名稱找而不是照 type、同一天兩列不一樣不採用、本期淨利要對得上 EPS 才用、權益只從資產負債表拿、notes 的交代）與文件一致性 1 條；166 → 174 條。第一包自己的測試改了三處：假資料的兩個產生函式、季表最後一列多 `netIncomeSource`、股數檢查那一條分成「來源直接給」與「只有本期淨利」兩種情況。
- 突變：`FS1.json` 加 F-FS1-38～42（拿綜合損益總額當淨利、本期淨利不核對就用、名稱裡有「綜合損益」的也當成直接給的、直接給了也不用、同一天兩列不一樣也照用），**全部紅**；F-FS1-01～37 與動到 `scripts/analyze.py`、`docs/ANALYSIS.md` 的既有突變重跑，結果照舊。錨點 667 個都剛好出現一次。
- 全套（雲端 Python 3.13，含瀏覽器那幾組）：1357 條 → 1365 條，全綠（跳過 3 條：沒有鹽）。
- 文件：`docs/ANALYSIS.md` 5.14 多一點「歸屬母公司淨利從哪來」，有測試釘住欄位名與 5%。

**第三包：David 2026-12-22 的裁決（丙）：算法不變，畫面逐季標出用的是哪一種淨利**

- 為什麼有這一包：第二包「歸屬母公司淨利怎麼來」的做法（來源直接給的那一列優先；沒有就用本期淨利，除以股數後跟公布的 EPS 差不超過 5% 才用）跟 11/29 規格的字面不同。Codex 第 2 輪沒有新意見，審查代理因為這一點沒有裁決而升級。三個選項是甲（照第二包上線）、乙（來源沒有直接給的那一列就一律資料不足）、丙（算法不變，畫面逐季標出用的是哪一種）。David 2026-12-22 選丙；選丙也就確認了 5% 這個核對的門檻。
- 這一包只做「標出來」：算法、門檻、任何一個算出來的數字都沒有動（`FS_SHARE_CHECK_PCT` 還是 5，有測試釘住）。
- 改了什麼：
  - `scripts/analyze.py`：兩種淨利在畫面上的字只有一份（`FS_NET_LABELS`：`direct`＝「來源直接給」、`checked`＝「本期淨利，EPS 核對過」），寫進 `fundamentals.netIncomeLabels`；`method.netIncome` 一句話交代兩種各是什麼。ROE 算得出來時 `ttm.netIncomeSources` 列出近四季各用哪一種，推算算得出來時 `forecast.basis.netIncomeSources` 列出算淨利率的那幾季各用哪一種（`fs_net_sources`）；算不出來時不帶清單（原因本來就寫在資料不足那一句）。每一季的 `netIncomeSource`／`netIncomeReason` 是第二包就有的。
  - `js/plain.js`：`netIncomeLabel`、`netIncomeNote` 兩個只排字的函式（都同一種寫「4 季都是「…」」，不只一種就一種一段列出是哪幾季；對不到標籤時寫「分析檔沒有標明是哪一種」，不猜）。字照 JSON 給的，前端不另寫一份（有測試查三個 js 檔裡沒有那兩個標籤的字）。
  - `js/analysis.js`：季表「歸屬母公司淨利」那一格，數字下面多一行標出是哪一種；沒有值的那一季改寫「資料不足」與原因（原本只印一條橫線；審查代理另外列的、不擋合併的意見裡也有這一點）。季表下面印 `method.netIncome`；ROE 那一行後面接「ROE 用的歸屬母公司淨利：…」；推算的依據後面多一行「算淨利率用的歸屬母公司淨利：…」。
  - `js/card-analysis.js`：卡片估值細節的 ROE 那一格，附註後面接「；歸屬母公司淨利 …」。
  - 表頭、欄數、既有的每一行字都沒變；分析檔沒有新欄位時（退回、或舊的分析檔）畫面跟第二包一模一樣。不多抓任何檔、不多任何請求。
  - 五個頁面的 css/js 版本號換成 `20261222-1`（`python scripts/bump_assets.py`）。`settings.html`、`records.html` 只有版本號那幾行變了，其他一個字都沒動。
- 既有測試的改動：三個瀏覽器測試頁各加一題，所以 `test_plain_js.py`、`test_aspects_js.py`、`test_analysis_page_js.py` 裡釘的題數各加一（15 → 16、33 → 34、45 → 46）；`test_theme.py` 釘的版本號跟著換。其他既有測試一條都沒改：季表、ROE 那一行、推算的依據、卡片 ROE 附註原本的斷言都原樣通過。
- 新測試（假數字）：`test_analyze.py` 174 → 178 條（JSON 帶的標籤與說明、ROE 與淨利率的清單在都同一種／都直接給／只有一季直接給三種情況、算不出來時不帶清單、文件與三個 js 檔的字只有一份）；`test_plain_js.py` 23 → 24、`test_aspects_js.py` 40 → 41、`test_analysis_page_js.py` 57 → 58（逐季的標記、沒有值的那一季、ROE、推算的依據、沒有標籤時不猜、ROE 算不出來時不寫、舊的分析檔照原樣）。
- 突變：`FS1.json` 加 F-FS1-43～56（標籤對調、清單一律寫成同一種、JSON 不帶標籤、ROE 或推算不帶清單、不只一種時只寫第一種、對不到標籤時印內部代號、季表不標、沒有值的那一季不寫原因、ROE 那一行不寫或算不出來也寫、推算的依據不照標籤、卡片不寫或不照標籤），14 個**全部紅**。改到同一批檔案或測試的既有突變 107 個重跑，結果照舊。錨點 681 個都剛好出現一次。
- 全套（雲端 Python 3.13，含瀏覽器那幾組）：1365 條 → 1372 條，全綠（跳過 3 條：沒有鹽）。
- DOM 只增不減：第二包的頭與這一包各用無頭瀏覽器開 `index.html` 與 `analysis.html`（本機 127.0.0.1 的伺服器；版本號與走勢小圖的亂數 id 先換成固定字）逐行比。用倉庫現在的資料：兩頁都一行不差（`risk.json` 還沒有財報那一塊，新的字要等上線後第一個 15:30 才會出現）。另外在兩份暫存的副本裡放同一份假的財報（測試用的假數字，沒有進 commit）再比一次：`index.html` 只有卡片 ROE 的附註那一行變長；`analysis.html` 多 11 行，舊的 9 行不再原樣出現，全部是同一個元素多了字（季表 8 格的數字下面多一行標記、ROE 的附註變長）。沒有任何元素或文字少掉。
- 上線後要多看的：第一個 15:30 之後，`fundamentals.netIncomeLabels` 有兩個標籤；台積電每一季的 `netIncomeSource` 是哪一種，分析頁季表每一季的淨利下面有那一行字、ROE 那一行與卡片的 ROE 附註寫得出是哪一種；如果有哪一季是 `netIncomeReason`，畫面上看得到原因。
- 文件：`docs/ANALYSIS.md` 5.14 多一點「畫面逐季標出用的是哪一種」，有測試釘住那兩個標籤與欄位名。

**怎麼退回**

- 退回：主目錄 `git revert -m 1 195cae7 && git push --no-verify`（請 David 在主目錄的終端機下，要加 `--no-verify`；不改寫歷史、不刪標籤）。退回後卡片與總覽表回到四個面向。資料：`risk.json` 的 `fundamentals` 連同推算紀錄在下一次 15:30 消失（舊程式重寫整個檔）；之後再上線，紀錄從空的記起。`scripts/mutations_feature/FS1.json` 跟著消失；排程、workflow、其他資料檔不受影響。

## 2026-12-13 · 停點 WK1 週線重複 K 棒修正（雲端施工、接收模式）

Yahoo 在 2026-09～10 把幾個標的的週起點標成星期日，後來又回到星期一。`scripts/analyze.py` 合併週線時以日期為鍵，同一個交易週因此留下「星期日」「隔天星期一」兩根同值的棒，週報酬多出 0% 的週。這一段讓同一個交易週只留一根，並讓分析在檔案還沒重寫之前就用去重後的序列。只動 `scripts/analyze.py`、它的測試、功能類突變清單與文件；排程、workflow、前端、資料檔一個字沒改（資料檔由下一次每週重抓自己改寫）。

**施工前查到的實況**（main `af32152`，2026-12-13）

- 有重複的是 6 個檔：`sp500tr`、`gspc`、`nvda`、`wti`、`gold_intl` 各有 4 對（09-27／09-28、10-04／10-05、10-11／10-12、10-18／10-19，每一對收盤相同），另有一根只有星期日的 2026-10-25（隔天那一根沒有進檔，不是重複）；`usdcny` 也是 4 對（09-20／09-21～10-11／10-12），另有一根只有星期日的 2026-10-18。其餘 7 個檔（`btc`、`twii`、`tw2330`、`tw00646`、`tw00679b`、`fx_usd`、`fx_cny`）沒有重複。6 個檔的 `barsStartOn` 都還寫 `Mon`。
- 另一個同源的問題：最後一根標星期日時，「最後一根早於最近一個完成週的週一才補抓」直接比日期，那一週會每天重抓。git 紀錄裡 `data/history-long/sp500tr.json` 平常只在星期一改寫，2026-11-03～11-06 卻每天都被改寫，就是這個原因。

**改了什麼**

- `scripts/analyze.py`
  - 新的純函式 `trading_week_day`／`trading_week_key`／`trading_week_monday`：標星期日的棒算隔天開始的那一週（星期日先加一天再取 ISO 週），其他星期幾照舊。`iso_week`、`monday_of` 不動，匯率照舊用 ISO 週。
  - Yahoo 的合併改用交易週當鍵（`merge_weekly(old, new, key=yahoo_week_key)`），新的蓋舊的；`merge_weekly` 本身的行為不變。
  - 自我修復：`dedupe_yahoo_weeks`（同一個交易週留日期較晚的那一根；只有星期日的照留）與 `long_points`（讀舊檔的唯一入口，Yahoo 的先去重、匯率原樣）。`update_long_history` 一進來就去重，所以「這週不必抓」、`--offline`、`--dry-run`、`--only` 這幾條提早回傳的路回的也是每週一根；抓取失敗時退回舊檔、試算清單讀公開序列這兩處也走 `long_points`。這三條路都不寫檔；檔案在下一次每週重抓時改寫成每週一根。
  - `status.json` 的 `longHistory[<id>]` 多一個 `duplicateWeeksDropped`（這一輪讀檔時去掉幾根；0 就不寫這一欄）。
  - 檔頭的 `barsStartOn` 改寫檔案裡實際的星期幾分佈（`describe_bar_weekdays`，例如 `Mon（～2026-10-19）→ Sun（2026-10-25）→ Mon（2026-11-02～）`；段數超過常數 `BAR_WEEKDAY_MAX_RUNS` 就只寫各幾根，數字只寫在 `docs/ANALYSIS.md` 5.1）。`status.json` 那一欄與「多半不是星期一」的警告照舊看這一批抓到的。
  - 相關矩陣（`returns_by_week`）與拆解、成本的週對齊（`week_map`）改用 `trading_week_monday`。之前標星期日的棒會落到前一週的格子：有隔天那一根時互相蓋掉，沒有時整週錯位。
  - `refetch_plan`：拿最後一根代表的那一週來比，標星期日的最後一根不再讓那一週每天重抓；補抓的起點照舊從實際的最後一根往前 21 天。
  - `risk.json`：`notes` 多一句固定的交代（`WEEK_DEDUPE_NOTE`），`method.weekDate` 補一句星期日的算法。
- `scripts/test_analyze.py`：新增 `TestTradingWeek` 13 條（假數字 100～110 與 7.1 上下）。既有測試一條都沒改。
- `scripts/mutations_feature/WK1.json`（新）：F-WK1-01～10。`MUT1.json` 沒有動。
- `docs/ANALYSIS.md`：5.1 補「同一個交易週只留一根」與補抓那一句；5.2 相關矩陣那一列與 notes 的交代；5.3 人民幣拆解的對齊；5.4 的 `duplicateWeeksDropped`。

**跟規格字面不同的兩處**

- notes 那一句：規格寫「2026-12-xx……之前的波動與相關略為低估」。日期只寫到月（`2026-12`）：打包時不知道合併是哪一天，寫死一個日子會是錯的。後半句改成「之前的波動略為低估，相關係數也有小幅出入」：實際重算，波動全部變大，相關係數有的變大、有的變小（見下面的數字），寫「低估」不符合事實。
- `refetch_plan` 那一項規格沒有列，是施工時從 git 紀錄查到的同源問題，一併修。

**怎麼驗的**

- 新測試 13 條：星期日算隔天那一週（含跨年 2025-12-28、星期六與星期五不動）；合併每個交易週一根、留新的（新的標星期日、舊的標星期一，與反過來，與同一批兩根都有）；去重留星期一、只有星期日的照留、再跑一次不變、輸入順序亂了也一樣；匯率不走去重；「這週不必抓」、offline、dry-run 三條路回的是去重後的序列、status 記下 4 根、檔案一個位元組都沒變；重抓那一條路寫進檔案的是每週一根、`barsStartOn` 是實際分佈；去重後沒有 0% 的週報酬（對照：去重前剛好 4 個）；相關矩陣與拆解的週對齊各一條；標星期日的最後一根在 11-02～11-08 不重抓、11-09 才抓；`describe_bar_weekdays` 四種情況；離線全跑時 notes 有那一句、帶重複的檔跟沒重複的檔算出來一模一樣；抓取失敗退回舊檔時也是去重後的。
- 突變（`python scripts/mutations/run_mutations.py F-WK1-01 … F-WK1-10 --no-baseline`）：10 個**全部紅**（各跑 1 條、紅 1 條）：合併的鍵改回日期、星期日不加一天、去掉幾根不記進 status、讀舊檔不去重、相關矩陣對齊改回 ISO 週的星期一、拆解對齊改回、補抓判斷改回直接比日期、去重改留較早的、notes 少那一句、`barsStartOn` 改回只寫這一批。錨點 623 個都剛好出現一次（`--check-anchors`；施工前 613 個，既有的一個都沒動到）。
- 全套 `python -m unittest discover -s scripts -p "test_*.py"`（雲端 Python 3.13）：施工前 1110 條 → 施工後 1123 條。雲端這台沒有 Edge／Chrome，瀏覽器那 17 組在施工前後都一樣跑不起來（同樣的 17 個 setUpClass 錯誤，逐行比對相同），其餘全綠、跳過 3 條（沒有鹽）。瀏覽器那幾組與完整的綠燈以筆電全套與驗收機為準；這一段沒有動任何前端檔。
- 拿 main `af32152` 的真實資料離線重算（`analyze.py --slot review --offline`，輸出寫到倉庫外的暫存資料夾），施工前後對照：

  | 項目 | 施工前 | 施工後 |
  |---|---|---|
  | S&P 500 總報酬 1 年波動 | 15.49% | 15.61% |
  | S&P 500 1 年波動 | 15.51% | 15.63% |
  | NVIDIA 1 年波動 | 46.04% | 46.69% |
  | WTI 原油 1 年波動 | 61.48% | 61.74% |
  | 國際金價 1 年波動 | 26.04% | 26.90% |
  | 比特幣、加權指數 1 年波動 | 48.54%、34.47% | 不變 |
  | S&P 500 5 年波動 | 16.77% | 16.85% |
  | S&P 500 × 加權指數 3 年相關 | 0.543 | 0.555 |
  | S&P 500 × 國際金價 3 年相關 | 0.212 | 0.208 |
  | 國際金價 × WTI 原油 3 年相關 | −0.044 | −0.035 |
  | 用到的週棒數（5 個 Yahoo 檔各） | 帶 4 根重複 | 各少 4 根 |

  人民幣拆解：施工前美元兌人民幣標星期日的棒被對到前一週（2026-09-14 那一週用到 09-20 的棒，依此類推），2026-10-19 那一週整週不見；施工後每一週都在、用對的棒。1 年視窗的起點從 2025-11-21 變成 2025-11-28，美元兌人民幣那一塊從 −6.30% 變成 −5.88%，殘差從 −0.11% 變成 −0.23%；3 年殘差從 0.40% 變成 1.02%。施工後 `status.json` 裡 6 個檔各有 `duplicateWeeksDropped: 4`，兩次都沒有錯誤與警告、結束碼 0。成本（00646 追蹤差等，`cost.json`）施工前後的數字逐項相同。
- 上線後要看的：(1) 合併後第一個星期一 15:30 那一輪，6 個檔改寫成每週一根（各少 4 根）、`barsStartOn` 變成帶日期的那種寫法、`duplicateWeeksDropped` 消失；(2) 在那之前的每一輪 15:30，`risk.json` 的數字就已經是上表「施工後」那一欄的口徑。

**第三包：Codex 第 1 輪的意見（留言 4903243050，P1，採納並修）**

- 意見：檔頭 `barsStartOn` 的段數門檻 `BAR_WEEKDAY_MAX_RUNS`，文件另外寫了一份數字、沒有測試釘住兩邊相等；`test_describe_bar_weekdays` 只測少量分段與遠超過門檻的情況，常數改掉測試照樣綠。
- 改了什麼：`scripts/analyze.py` 沒有動。`docs/ANALYSIS.md` 5.1 補上門檻那一句，文件裡只有那裡寫數字；本段「改了什麼」那一句改成只提常數的名字。`scripts/test_analyze.py` 的 `TestTradingWeek` 加 2 條（13 → 15）：`test_bar_weekday_runs_at_and_over_the_limit`（段數照常數算：少一段、剛好到門檻都逐段寫，多一段才改寫各幾根）與 `test_analysis_md_states_the_same_run_limit`（`docs/ANALYSIS.md` 寫的數字等於常數）。既有測試一條都沒改。`scripts/mutations_feature/WK1.json` 加 F-WK1-11（常數改成別的數字）與 F-WK1-12（「超過」改成「到了就算」），既有的 10 個一個字沒改。
- 怎麼驗的：`TestTradingWeek` 15 條綠；F-WK1-01～12 與 F-MUT1-02 **全部紅**（各跑 1 條、紅 1 條）；錨點 625 個都剛好出現一次；全套（雲端 Python 3.13）1123 條 → 1125 條，瀏覽器那 17 組一樣跑不起來，其餘全綠、跳過 3 條。對照：只把常數改掉、不看文件那一條時，其餘測試全綠，所以釘住它的是文件那一條；這正是意見指出的洞。

**怎麼退回**

- 合併紀錄（2026-12-14）：David 放行，合併 `e2868db`（接在 main 的 `1d00579` 後面）。驗收機（run 49109073901，commit `23aecf3`）：測試 1300 條、突變 623 個、紅 622、倖存只有既有的 M105；Codex 審了 2 輪、沒有 P0；合併後的樹上全套 1300 條全過（Python 3.12，帶鹽）。上面「怎麼驗的」的雲端數字（錨點 625、全套 1123→1125）是雲端那台算的，以驗收機的數字為準，兩邊的增量一致（突變 +12、測試 +15）。本段「跟規格字面不同的兩處」比的是 11/08 原稿；12/13 更新版的規格已照實作寫。
- 退回：主目錄 `git revert -m 1 e2868db && git push --no-verify`（它是 `1d00579` 之後的第一個合併；請 David 在主目錄的終端機下，要加 `--no-verify`；不改寫歷史、不刪標籤）。退回後合併又以日期為鍵、分析又直接讀檔。資料檔：還沒被改寫的話原樣不動；已經改寫成每週一根的檔留著無害（舊程式照讀，重複的棒不會回來，除非 Yahoo 再換一次週起點）；`barsStartOn` 的新寫法與 `duplicateWeeksDropped` 舊程式與前端都不讀。`scripts/mutations_feature/WK1.json` 跟著退回一起消失。排程、workflow、前端不受影響。

## 2026-11-29 · 停點 MUT1 功能類突變改放純資料清單（標籤 `stopMUT1`；一般模式，2026-12-12 合併 5ddf782）

**合併紀錄（2026-12-12）**

- David 手打「放行 MUT1」（一般模式），程式開通行證，只准合併分支 `feat/stopMUT1` 的頂端 `d78d23a`。2026-12-08 第一次放行之後工作階段中斷（登入過期），沒有做任何合併動作，通行證 24 小時後過期；照 Cowork 裁決 05，2026-12-12 以同一個 commit、同一份報告重寄「可以合併」的信（程式把關卡全部重查一次、把狀態帶回等放行），David 再手打放行。合併分兩個指令：先單獨建 worktree，再進去合併。
- 合併 commit **5ddf782**（`--no-ff`；第一個 parent 是 main 的 b348212，第二個是分支的 d78d23a）。合併在另一個暫時的 worktree 做，主目錄留在 main、排程照跑。分支開出來之後 main 只多了排程的資料 commit，這是原封不動的合併：推送前的檢查自己用 `git merge-tree` 算過，內容一模一樣才推得上去。
- 合併後的樹上全套測試 1285 條全綠（Python 3.12、Chrome，有帶鹽；main 1224 條，加這一段的 61 條）。
- **外部審查（Codex）**：2 輪（上限 4），兩輪都沒有任何意見；第 2 輪審的是 `d78d23a`。
- **驗收機**（`d78d23a`）：1285 條測試（1282 過、3 條跳過＝驗收機上沒有鹽）；突變 611 個（main 554 個）、紅 610、存活的只有已知例外 M105（Y01～Y55、F-MUT1-01、02 全紅）；每一段都在封鎖裡跑、台銀 0；被刪改的既有測試與突變都是 0。之前兩次：`5e4230d` 綠；`0d6102d` 紅（Y48 沒有跑到任何測試，見下面「怎麼驗的」）。
- **審查代理**（Fable 5.2）：覆述第 1 輪升級，Cowork 裁決 04 之後第 2 輪批准；驗收第 1 輪（`5e4230d`）要改一條（不收 `\u` 跳脫），第 2 輪（`d78d23a`）批准。
- 標籤 `stopMUT1` 在 `5e4230d`，其後尚有 `0d6102d`、`d78d23a`（驗收審查第 1 輪的修正、驗收機上 Y48 沒有跑到任何測試的修正），同一個合併。
- 這一段改了技能檔（`SKILL.md`、`receive-steps.md`）：合併、主目錄快轉之後要開新的工作階段，才會讀到新的技能內容。
- **待辦，留給下一段**（驗收報告第 6 節第 21 點；都不是這一段新開的洞）：(1) 驗包那一關不跑讀法，帶 `\u` 的清單會被收下、套上，要到本機全套才紅；要補是在驗包就擋 `\u`（要改 hook，留給下一個動到 hook 的一般模式段）。在那之前，清單被「不收 `\u` 跳脫」擋下時，如果內容可能有不該公開的字，不能只疊一筆修正，要停下來問 David；(2) 原文與內容還有三種不同（名稱中間夾跳脫的空白或控制字元、用 `\/` 寫斜線），要刻意寫才會出現：可以在有鹽時對解析後的字串也跑一次具名字串、`\/` 也不收、補一條釘住 0x1F／0x20 邊界的測試，`docs/AUTOPILOT.md`「原文就等於內容」那一句下次改文件時寫精確。
- 這一筆文件 commit 只改 README 的回滾表與進度、這一段的標題與合併紀錄、下面「怎麼驗的」裡 Y48 那一句的順序（原本讀起來像本機在 `0d6102d` 上 Y48 也紅了，其實那一次本機的 Y48 也沒有跑到任何測試，`d78d23a` 之後才紅）、「怎麼退回」的合併編號；沒有動程式。

接收段（雲端寫程式、筆電收包）與自動駕駛都寫不到 `scripts/mutations/`（第一層），新的功能類突變以前只能先放 `scripts/mutations_pending/`，驗收機不跑、要等下一個一般模式段手動併入（A1-4、A2a 都發生過），這段期間安全網有缺口。這一段讓功能類突變寫成純資料放在不在保護範圍的 `scripts/mutations_feature/<段>.json`，驗收機當天就跑。一般模式（要改第一層的 `autopilot_mutations.py` 與 `AGENTS.md`）。覆述審查代理第 1 輪升級兩件，Cowork 裁決 04（2026-11-29）：「跟 main 比」那一欄選乙、「倉庫根有 `.git` 才比 main」同意；第 2 輪批准。

**改了什麼**

- **讀法**（`scripts/mutations/autopilot_mutations.py` 末尾，載入時執行；驗收機四個檔一字未改）：
  - 分支那一份（定義檔在 `<倉庫>/scripts/mutations/`）嚴格地讀 `scripts/mutations_feature/*.json`：最外層一串、每一筆剛好 `id`／`desc`／`file`／`old`／`new`／`tests` 六欄；編號 `F-<段>-NN`、段名等於檔名、不跟既有的重複；嚴格 JSON（不收 BOM、非 UTF-8、`\u` 跳脫、重複的鍵、NaN；不收 `\u` 是為了讓原文就等於內容，具名字串的掃描都只看原文）；錨點檔不可以在第一層、自動駕駛自己的檔、驗收機的檔、接收模式一律不收的檔、清單自己、`data/`，寫法跟驗包第 6 條同一套、檔要在；測試參數只准 `scripts/test_*.py` 與「`-k` 名稱」；資料夾裡只准 `<段>.json`（只差大小寫的兩個檔名也不行）。任何一處不對整個載入失敗，不跳過。
  - **只准新增**：倉庫根有 `.git`（資料夾或 worktree 的檔，不往上層找）時讀 `refs/remotes/origin/main` 上同一個資料夾（`rev-parse`／`ls-tree --full-tree`／`show --no-textconv`，git 的環境變數先拿掉、有逾時），main 上的每一筆分支上要有六欄都相等的一筆；讀不到 main 也是失敗。例外 `FEATURE_CHANGE_ALLOWED` 綁 main 上舊內容的雜湊（`feature_entry_sha256`），現在是空的。
  - main 那一份（驗收機「跟 main 比」把 main 上的定義檔寫到倉庫外再載入）：從目前資料夾（＝checkout）讀 main 上的清單、讀不到當沒有、任何例外都不丟錯；那幾種情況分支那一份一定失敗（成對的測試）。「跟 main 比」那一欄因此兩邊都含功能類突變。
- **示範**（`scripts/mutations_feature/MUT1.json`，新）：F-MUT1-01 分析頁頁尾的固定聲明少了「未經回測驗證」；F-MUT1-02 換匯助手的固定說明少了「未經實盤驗證」那一句。兩處現在都沒有突變、都有測試會抓。
- **突變** Y01～Y55（讀法的每一條規則一個；錨點就在同一個檔裡，每個原文都含引號或換行）；`BASELINES` 加 `featuremut`。既有突變一個都沒改。
- **測試**：`scripts/test_autopilot_mutations.py`（新，60 條）；`scripts/test_autopilot_receive.py` 新方法一條（驗包不擋 `scripts/mutations_feature/`、`scripts/mutations/` 照樣擋）；`scripts/test_autopilot_config.py` 的 `autopilot_files()`（取檔清單的函式，不是測試函式）多收新資料夾，公開檔的隱私掃描因此涵蓋它。既有的測試函式一條都沒改。
- **說明**：`AGENTS.md` 第 5 點補「`scripts/mutations_feature/` 的突變同樣不得減少或被改，Codex 看到刪改標 P1。」；`receive-steps.md` 驗包那一步、`SKILL.md` 第 4 步、`docs/AUTOPILOT.md`「接收模式段的突變」、README 改成功能類突變寫進 `scripts/mutations_feature/<段>.json`，`scripts/mutations_pending/` 已停用。`docs/AUTOPILOT.md` 另外：「保護的版本」那一句過時的 P3-fix 改成 P3-fix2（版本本身不換：這一段沒有改守門與 hook 的行為）；待辦表兩列補句（「判定納入被刪改的既有測試與突變」補功能類突變 MUT1 起刪改就紅；「一般模式的信末那一行」補審查代理的模型是所有段合起來、MUT1 的信因此印出舊紀錄）、加七列（Cowork 裁決 04 的兩列；G8B、P3-fix2 合併紀錄交代下一個一般模式段寫進待辦的五件——只記、這一段不實作）。
- **跟規格字面不同、經裁決同意的**：「倉庫根有 `.git` 才比 main」（規格 2.2 寫「載入時執行」）：突變的副本沒有 `.git`，副本裡只驗格式；真正判紅的兩處（跟 main 比的分支那一半、每一片突變）都在有 `.git` 的 checkout 裡載入。「一字不差」讀成以編號對、六欄解析後相等（空白、鍵的順序不算改）。

**怎麼驗的**

- 新測試 `scripts/test_autopilot_mutations.py` 60 條（全部離線；比 main 的幾條在暫存資料夾裡用真的 git、`git update-ref` 做出 `refs/remotes/origin/main`）：好的清單讀得進來、形狀跟突變清單一樣；格式錯逐項各一條（否定的每一條都斷言那一條的原因字樣）；一個壞檔整個失敗、不只回好的；錨點檔在每一類保護範圍與 `data/`（每一類另外用「只有那一類」的設定檔測）、驗包擋的路徑讀法一定擋；測試參數；刪一筆／一個檔／整個資料夾、改任何一欄都失敗，換順序、改寫法、新增照常；例外綁雜湊（對得上才准、main 換成新內容就失效）；main 用全名（同名的標籤蓋不過）、讀不到 main 失敗；副本只驗格式、放在別的倉庫裡也不往上找；worktree 照樣比；`GIT_DIR` 指到別的倉庫不受影響；main 那一份從目前資料夾讀、不往上找、任何例外都不丟錯，三種狀態各一對「main 那一份回空的、分支那一份丟錯」；真倉庫的對照；流程檔沒有 `working-directory`；在暫存倉庫上實跑 `verify_ci.py compare`：main 那一欄多 1、分支那一欄多 2、改了 main 上那一筆就整個丟錯；常數跟 hook、驗收機的那幾份釘住；倉庫裡的真清單真的讀到、真的比過、在隱私與擋字串的掃描裡（原文與解析後）；文件與 `AGENTS.md` 寫了。另外 `test_autopilot_receive.py` 一條：雲端的包只加 `scripts/mutations_feature/R1.json` 驗包接受。
- 突變：本機 Y01～Y53 與 F-MUT1-01、02 共 55 個，分 4 片、每片先在副本裡跑基準（沒有 `--no-baseline`；新測試檔在沒有 `.git` 的副本裡 56 條全綠），**55 個全紅**。Y17（錨點檔在 `data/` 也收）第一次沒有紅：那一條測試的原因字樣用了「data/」，錨點檔的路徑本身就有，換成「錨點檔不存在」那一句也過得了——測試改成真的放那個檔、原因字樣用「排程會改它」，重跑紅。錨點都剛好出現一次（`run_mutations.py --check-anchors`）。
- 驗收審查第 1 輪（`5e4230d`）要改一條：Python 預設的 `json.dump` 把中文寫成 `\uXXXX`，那樣寫的名稱，公開檔的具名字串掃描、驗包與寄信前的掃描都只看原文、比不到，文件卻寫看得到。修正：讀法不收 `\u` 跳脫（控制字元除外；新突變 Y54），文件改寫；順手補 Y55（`.git` 開頭與短檔名那一行）、「錨點檔是清單自己」那一條測試改成檔案真的在、錨點檔不是文字的情況、「已在 main 上的清單不要重排」。修正之後（`0d6102d`）本機重跑受影響的突變（Y01、Y16、Y19、Y28、Y29、Y40、Y48、Y50、Y54、Y55）：Y48 以外的 9 個紅；Y48 在本機也沒有跑到任何測試，跟驗收機一樣。驗收機在那個修正上紅了一個：Y48「沒有跑到任何測試」——不收 `\u` 之後，Y48 在載入定義檔那一步就失敗，測試檔在載入時就當掉、一條都沒算到。再修一次（`d78d23a`）：測試檔先接住載入的錯，由新的一條 `test_the_real_definitions_load` 寫出來（其他用到它的測試照樣錯），Y48 由這一條殺；本機重跑 Y48 紅（跑 5 條、紅 4 條），這 10 個最後一次都紅。
- 沙盒演練（暫存資料夾裡真的倉庫，main＝這個分支的整棵樹；驗收機那一步是本機跑同一支 `verify_ci.py compare`，沒有系統層封鎖）：包只新增 `scripts/mutations_feature/DRILL.json` 一筆→驗包接受、分支突變數比 main 多 1、main 那一欄含 main 上 `MUT1.json` 的兩筆、跟突變有關的紅沒有，那一筆跑紅、排在驗收機的第 2 片；同一個包另外把 F-MUT1-01 的說明多一個句號→驗包照樣接受，「跟 main 比」交不出分支那一塊（判定「突變數變少」「錨點有 1 個問題」＝紅）、執行器一載入就失敗、載入真定義檔的那條測試錯；對照組（只換順序、改寫法）沒有紅。8 項全符合。
- 全套：本機 1285 條全綠（Python 3.12、Chrome，有帶鹽；施工前 1224 條，多的 61 條是上面那兩處）。驗收機的數字見 PR 與合併紀錄。

**怎麼退回**

- 合併之後：主目錄 `git revert -m 1 5ddf782 && git push --no-verify`（David 在主目錄的終端機下；`--no-verify` 是給 David 的），再主目錄 `git merge --ff-only origin/main`。`scripts/mutations_feature/` 裡的 JSON 留著無害（舊版不讀）——但退回之前先看那個資料夾裡有幾個檔：退回之後那些功能類突變安靜地不再被跑，驗收機也看不出來。之後要退回一個加過功能類突變的階段：主目錄 `git revert` 可以（推之前本機跑測試會紅，是預期的）；走分支退回會被讀法擋，要先在一般模式加綁內容的例外。

## 2026-11-10 · 停點 P3-fix2 一般模式也記得下「David 看過 diff」＋審查代理改用 Fable 5.2（標籤 `stopP3-fix2`；一般模式，2026-11-10 合併 008b7fb）

**合併紀錄（2026-11-10）**

- David 手打「放行 P3-fix2」（一般模式），程式開通行證，只准合併分支 `feat/stopP3-fix2` 的頂端 `3a5d6e6`。合併分兩個指令：先單獨建 worktree，再進去合併。
- 合併 commit **008b7fb**（`--no-ff`；第一個 parent 是 main 的 8a093f2，第二個是分支的 3a5d6e6）。合併在另一個暫時的 worktree 做，主目錄留在 main、排程照跑。
- 合併後的樹上全套測試 1171 條全綠（Python 3.12、Chrome，有帶鹽）。第一次以 `0d6060d` 為底的合併測完時，正式版多了一筆排程的資料 commit（11/10 23:13 雲端），照 `merge-steps.md` 第 5 步以新的正式版重做合併、重跑全套，沒有強推。
- **外部審查（Codex）**：1 輪（上限 4）。開 PR 自動審（`3a5d6e6`），沒有任何意見；完成的訊號是它的「Codex Review Summary」留言寫 Completed。
- **驗收機**（`3a5d6e6`）：1171 條測試（1168 過、3 條跳過＝驗收機上沒有鹽）；突變 525 個、紅 524、存活的只有已知例外 M105（Z01～Z10 全紅）；七段都在封鎖裡跑、台銀 0。被改的既有測試 6 條、既有突變 2 個（M15、R19），理由在上面「既有測試與突變的改動」。
- **審查代理**（Fable 5.1，主目錄當時生效的設定）：驗收第 1 輪批准，沒有必改。
- 標籤 `stopP3-fix2` 在 `3a5d6e6`，就是合併的那一個 commit。
- **合併後要確認的**：(1) 審查代理用 Fable 5.2 的實測排在結案之後（一般模式只驗得到「它自己的紀錄是 5.2」「跑完那一下不被判成模型被換掉」），結果記在本機的驗收報告；(2) 動作前那一道 `_reviewer_gate` 第一次在線上走到是下一個接收段（WK1）的審查，看 log 的 `agent_has_id` 與沒有誤擋（`docs/AUTOPILOT.md` 待辦）；(3) 新的「繼續」第一次在線上用是 G8B：結案之後先替 G8B 重寄一次「請看 diff」（寄信會把狀態檔的階段換掉），David 再打「繼續 G8B」。
- **待辦，等下一個動到保護的一般模式階段**（審查代理驗收時提的，這一段不再動程式）：(1) 補一條突變「核對時把指紋換成 worktree 現在的」與對應測試（David 打「繼續」之後、下一個動作之前檔案又改了、沒有寄新信）——現在的程式在這種情況照樣擋「可以合併」，缺的是釘住它的測試；上面「怎麼驗的」說的「等價突變」只對「核對時寫成送出當下記的那一份」那種改法成立；(2) `scripts/test_autopilot_config.py` 兩處 `protectionVersion` 斷言的註解還寫「P3-fix 換版本」。
- 這一筆文件 commit 只改 README 的回滾表與進度、這一段紀錄與下面「怎麼退回」的合併編號；沒有動程式。

G8B（一般模式）動了第二層的檔、寄了「請看 diff」，可是「繼續 G8B」在不在進行中的階段什麼都不記，寄「可以合併」那一關的「看過 diff」永遠過不了。這一段補上：一般模式手打「繼續 <段>」只記下看過。另外併進一項：審查代理改用 Claude Fable 5.2（David 2026-11-10 指示、Cowork 裁決併進這一段）。一般模式（David 在場；保護檔只能這樣改）。覆述審查代理第 1 輪升級、第 2 輪要改，兩次都由 Cowork 裁決（別的階段寄過的 diff 怎麼排除選「乙」；照第二版直接施工）。

**改了什麼**

- **一般模式的「繼續 <段>」**（`.claude/hooks/iw_events.py`）：不在自動駕駛中、狀態檔裡有寄過「請看 diff」還沒看過的檔時，手打「繼續 <段>」只記下 David 看過那一段的 diff——不啟動、不改 status、不清暫停、不發通行證、不寫登記、指紋不動。四個條件：(a) 是他親手輸入的：跟通行證同一套，下一個動作之前回頭核對對話紀錄，**核對過才記**（不是人打的走原本的冒充處理；送出當下不先記，免得別的工作階段在那幾秒裡寄出 ready）；(b) 段名等於狀態檔的階段；(c) 只記那一段的分支跟 main 比真的改了、而且寄信時記的指紋等於那個檔現在的指紋的——跟寄「可以合併」那一關同一套（`tier_files`／`tier2_hash`）：別的階段寄過、留在狀態檔裡的不算，寄信之後又改了的不記（要等新的信）；(d) 不在自動駕駛中。核對當下再比一次指紋：送出之後又寄了新的一版就不算看過新的那一版。找不到那一段的 worktree、查不出分支改了哪些檔都不記，畫面寫原因；沒有要看的就回「也沒有要你看的 diff」。「待看的檔」（寄過信、還沒看過）寫成一個小函式 `tier2_unseen`，送出與核對兩處共用。log 多三種：`tier2-ack-asked`、`tier2-ack`、`tier2-ack-refused`。**自動駕駛中的「繼續」一個字不變**；「停在等放行」「已合併等補文件」兩個狀態的回覆也不變。
- **審查代理改用 Fable 5.2**（2026-11-10 起）：`.claude/agents/iw-reviewer.md` 的 `model`、`.claude/autopilot/config.json` 的 `reviewer.model` 改成 `claude-fable-5-2`（強度 Extra high 不變）；`SKILL.md` 鐵則 5、`docs/AUTOPILOT.md` 模型分工表跟著改。合併、主目錄快轉之後才生效；P3-fix2 自己的審查仍是 Fable 5.1。改之前實測過：這台 Claude Code 起得了 5.2 的子代理，它自己的對話紀錄寫的模型就是 `claude-fable-5-2`（暫存資料夾、不帶本專案的 hook、沒改設定檔）。
- **說明**：`docs/AUTOPILOT.md` 第二層那一段補一般模式的做法、「你的九句話」的「繼續」那一列、待辦三列（寄信會把「目前階段」換掉；一般模式信末「本階段使用模型」印的是上一段的紀錄；5.2 的線上對照等 WK1 的第一次審查）；「怎麼用」第 1 步的「模型選 Fable 5.1」改成「Opus 5.5」（現行的開工步驟、早就過時：P2 起施工是 Opus 5.5，照舊寫的去選啟動不了）；`SKILL.md` 停止條件 3、`pr-steps.md` 第 5 步各補一句。
- **保護的版本** `P3-fix` → `P3-fix2`（`.claude/autopilot/config.json`）。
- **既有測試與突變的改動**（理由逐條；沒有刪任何測試或突變）：
  1. `scripts/test_autopilot_config.py` 兩處 `protectionVersion == "P3-fix"` 改成 `P3-fix2`（換版本；之前每一段都改這兩處）。
  2. 同一檔「審查代理固定、唯讀」那一條的模型字串 `claude-fable-5-1` → `claude-fable-5-2`（只換字串；意思不變：審查代理固定一個、不是施工的模型）。
  3. `scripts/test_autopilot_flow.py` 常數 `FABLE` → `claude-fable-5-2`（用到它的幾條跟著常數走，不改字）；「審查代理固定自己的模型」那一條的說明文字 5.1 → 5.2；`TestLegacyStateFiles` 的 P1 樣本 `models_seen` 改成字面 `claude-fable-5-1`（照 2026-10-03 真實狀態檔寫的樣本，P1 施工用的就是 Fable 5.1，跟著常數變會讓歷史樣本失真；那幾條沒有斷言 `models_seen`）。
  4. `scripts/test_autopilot_guard.py`「呼叫審查代理不可以帶 model 參數」那一組帶的值 5-1 → 5-2（帶什麼值都擋，意思不變）；「審查代理的模型不是施工的模型」那一條的訊息字串 5.1 → 5.2（比的值讀設定檔，沒改）。
  5. 突變 M15、R19 的錨點 `model: claude-fable-5-1` → `model: claude-fable-5-2`（代理設定改了、舊錨點找不到；替換字串 `inherit`、`claude-opus-5-5` 不變，意思不變）。R20（施工的模型改回 Fable 5.1）不動：它測的是「施工的模型被改回 P1 那時候的」；改了之後殺它的是 `requiredModel` 那兩條斷言，不再是「代理設定的模型不等於施工的模型」那一條。

**怎麼驗的**

- 新測試 `TestGeneralModeSecondTierAck`（`scripts/test_autopilot_flow.py`，12 條；一般模式＝不啟動；假的第二層改動）：全成立（核對之前不記、核對之後記下、指紋不動、其他欄位一個都沒變、之後 ready 寄得出去）；不是人打的（不記、走冒充處理）；對話紀錄還沒寫進去（先擋、寫進去之後才記）；段名不符；沒有要看的（回「也沒有要你看的 diff」、狀態檔一個字都沒變）；寄信之後又改了（不記、ready 仍擋）；別的階段寄過的（不記；這一段自己也寄了時只記這一段改的）；worktree 不在；沒寄過信的不算（分支真的改了、指紋也是現在的，唯一擋它的是沒寄過信）；核對前又寄了新的一版；記過之後又改了 ready 仍擋；自動駕駛中照原本的路。
- 突變 Z01～Z10 本機 10 個全紅（Z01～Z08 跑上面那一組加既有兩條第二層測試，共 14 條；Z09、Z10 跑設定檔的測試）。規格點名的「拿掉人打核對」「段名不比」「active 時也走新路」「順手把 status 改成 running」＝Z01～Z04；「ack 時把 hash 改成現在 worktree 的」在只記指紋一樣的檔之下是等價突變，由 Z05「不比指紋就記」、Z06「不看那個分支有沒有改這個檔」取代（Cowork 裁決）。既有的審查代理、模型、冒充、繼續相關的 30 個（M13～M16、M34、M49、M51、M106、N11、N29、Q09、R08、R09、R18～R20、X01～X14）重跑也全紅。驗收機跑全部的數字見 PR。
- 全套：本機 1171 條全綠（Python 3.12、Chrome，有帶鹽；施工前 1159 條，多的 12 條是上面那一組）。驗收機的數字見 PR。

**怎麼退回**

- 合併之後：主目錄 `git revert -m 1 008b7fb && git push --no-verify`（David 在主目錄的終端機下；第二道對沒有通行證的 main 推送對誰都擋，`--no-verify` 是給 David 的），再主目錄 `git merge --ff-only origin/main`。退回後一般模式的「繼續」又什麼都不記（動了第二層的一般模式階段寄不出 ready），審查代理回到 Fable 5.1。要退 P3-fix 得先退這一筆。
## 2026-11-09 · G8B 台銀黃金被擋 → 國際換算估算序列＋停止硬打（標籤 `stopG8B`；一般模式，2026-11-12 合併 9724f9f）

**合併紀錄（2026-11-12）**

- David 手打「放行 G8B」（一般模式），程式開通行證，只准合併分支 `feat/stopG8B` 的頂端 `feabe95`。合併分兩個指令：先單獨建 worktree，再進去合併。
- 合併 commit **9724f9f**（`--no-ff`；第一個 parent 是 main 的 373d418，第二個是分支的 feabe95）。合併在另一個暫時的 worktree 做，主目錄留在 main、排程照跑。這是原封不動的合併：推送前的檢查自己用 `git merge-tree` 算過，內容一模一樣才推得上去。
- **先把 main 合回分支**（2026-11-11，合併 commit `feabe95`；Cowork 裁決，本機 `.autopilot/runs/G8B/04_Cowork裁決_合回分支.md`）：這一段開工之後，main 先合併了停點 P3-fix2，兩邊都在這個檔的同一個位置各加一段，直接合進 main 會衝突，而有衝突、手動解過的合併推送前的檢查一律擋。所以先在分支上合、在分支上解：只有這個檔衝突；P3-fix2 那一段與這一段都逐字保留、只刪衝突記號、新的在上。兩段之間少一行空白：兩邊加的那一段最後都是一行分隔用的空白，git 把這一行共同的空白移到衝突記號之後，照裁決不補。這一段自己的程式、測試、資料設定檔一個字都沒變；逐項的證據在本機 `.autopilot/runs/G8B/mergeback-evidence.md`。
- 合併後的樹上全套測試 1224 條全綠（Python 3.12、Chrome，有帶鹽；分叉點 1159 條，main 合了 P3-fix2 之後 1171 條，加這一段的 53 條）。
- **外部審查（Codex）**：4 輪（上限 4）。第 1 輪 2 條 P1、第 2 輪 1 條 P1，都採納並修（下面「Codex 第 1 輪」「Codex 第 2 輪」）；第 3 輪沒有新的意見；第 4 輪審的是把 main 合回分支之後的 `feabe95`。
- **驗收機**（`feabe95`）：1224 條測試（1221 過、3 條跳過＝驗收機上沒有鹽）；突變 554 個、紅 553、存活的只有已知例外 M105（G01～G29 全紅）；每一段都在封鎖裡跑、台銀 0。被改的既有測試 6 條（4 個檔）與 `CORE_FILES` 一行，理由在下面「既有測試的改動」。
- **第二層「看過 diff」**：2026-11-09 寄「請看 diff」時，一般模式記不下「看過」（保護的缺口），由停點 P3-fix2 補上；2026-11-10 重寄同一份 diff，2026-11-11 David 手打「繼續 G8B」，程式核對過是親手輸入的，記下 5 個檔都看過（P3-fix2 的新路第一次在線上用）。把 main 合回分支之後，那 5 個檔的 diff 指紋不變。
- **審查代理**：覆述兩輪要改，Cowork 裁決接受補過的覆述。驗收第 1 輪（Fable 5.1）升級（第二層還沒看過）；第 2 輪（Fable 5.2）要改（合併時這個檔會衝突）；第 3 輪（Fable 5.2）升級（合併時才解衝突的做法推不上 main）；第 4 輪（Fable 5.2，審 `feabe95`）批准。
- 標籤 `stopG8B` 在 `f1e3f38`，其後尚有 `349f9e1`、`c63bfec`（Codex 第 1、2 輪的修正）、`feabe95`（把 main 合回分支），同一個合併。
- **待辦，留給下一段**（這一筆文件 commit 只准改 README 與 CHANGELOG，下面幾件放不進來；由下一個一般模式段寫進 `docs/AUTOPILOT.md` 待辦或順手改）：(1) 兩段並行、都改這個檔的同一個位置時，後合併的那一段要先把 main 合回分支再寄放行信；排程時避免兩段並行，或在規格裡先講明；(2) `docs/ANALYSIS.md` 5.13 引的誤差是「每天重新校正」那一組（起日寫 2025-09-23），要跟下面「怎麼驗的」與驗收報告引的固定係數那一組（台幣 中位 0.59%、90% 1.84%、最大 8.5%）分清楚；(3) 「國際換算估算」加進 `js/glossary.js` 的名詞解釋；(4) 一般模式下，信末程式加的「本階段使用模型」與本機 `status.json` 的 `mode`、`inbox`、`reviewer` 是上一段留下的紀錄，「請看 diff」信末程式加的「分支還沒推上 GitHub」在一般模式（先推、開 PR 再寄信）不成立；(5) 停點 P3-fix2 合併後列的三件（改了審查代理、設定或技能檔的階段，合併快轉之後一律換新的工作階段；改正「合併後就會換模型」的說法；合併後的實測不要把已合併那一段的審查標成無效）照舊。
- 這一筆文件 commit 只改 README 的回滾表與進度、這一段的標題與合併紀錄、下面「怎麼退回」的合併編號；沒有動程式。

台銀黃金 10-29 起被驗證頁擋住（要真的瀏覽器，雲端與筆電都過不了）。本站不繞過驗證，改在雲端用國際金價與同一時刻的匯率換算一條「估算」序列，並讓筆電在被擋期間不再每 30 分鐘去敲。一般模式（改到第一層的 `data/assets.json`、第二層的 `scripts/fetch_data.py`）。覆述經審查代理兩輪、Cowork 裁決八件（`01_Cowork裁決_覆述八件.md`，規格指定的檔）後施工。

**改了什麼**

- **估算序列**（`data/assets.json` 新兩項 `gold_twd_est`、`gold_cny_est`，type `gold_est`、owner cloud；`scripts/fetch_data.py` 的 `handle_gold_est`）：估算＝GC=F ÷ 每盎司公克數（沿用 `analyze.py` 的 31.1035，裁決 8）× 匯率 × 校正係數。匯率用 Yahoo `TWD=X`、`CNY=X`，跟金價在同一輪、同一時刻取（`regularMarketPrice`／`regularMarketTime`），時刻相差超過 60 分鐘就這一輪不算、沿用上一次（不算失敗）。點的日期＝報價時刻的台北日期（同一天、週一～五才寫點），15:30 那一輪定案。校正係數寫死在 `assets.json`（台幣 1.005767、人民幣 1.003326；台銀被擋前最後 20 個交易日 2026-09-24～10-28，金價前後一天收盤平均、匯率台銀即期中價）。第一次跑只讀倉庫的檔回補 2025-09-24 起的日線（標 `estimate-backfill`）。新的日期來源三種都登記了等級。估算只寫自己的歷史檔，`save_history` 擋下任何帶估算日期來源的點寫進別的檔。對 Yahoo 的請求先過 `net_policy` 的白名單。條塊不做估算。
- **估算不自成一列**（裁決 5(a)）：儀表板（`js/app.js`）、分析頁總覽（`js/analysis.js`）、每日報告（`scripts/report.py`）、15:30 的趨勢（`scripts/analyze.py`）都不替估算各出一筆；它只出現在它估算的那一項台銀黃金裡。
- **台銀卡**（`js/app.js`、`js/freshness.js`、`js/card-analysis.js`、`css/style.css`）：這一輪失敗時主數字仍是台銀牌告、寫「沿用 <日期> 牌告（當時的掛牌時間）」，「更新失敗」與錯誤說明照舊；下面一行標「國際換算估算」：估算值與取值時刻。台銀落後超過 1 個交易日時，走勢線、燈號、展開後的指標、圖示列的位置與 15:30 的趨勢改用估算序列，畫面與細節都寫出來；展開時一行白話（平常差約 0.6%、大波動可能差好幾 %、回補到哪一天是收盤價事後算的）。條塊卡寫沿用哪一天的掛牌、要看估算去看台幣那張卡。狀態列的計數不算估算那兩項。首屏仍是每張卡最多 1 個日線檔（切到估算的卡抓估算的檔代替自己的），上限 23 不變。門檻與白話裡的數字由雲端每輪抄進 `latest.json`（前端不另外抓 `assets.json`）。
- **頁尾**（`index.html`）：「估算＝國際金價換算，再用台銀被擋前的本行賣出價校正，所以對應的是本行賣出價，不代表本行買入價；平常與台銀差約 0.6%，金價大波動時可能差好幾 %；不是台銀牌告，實際交易以台銀為準。」（裁決 1）
- **停止硬打**（`scripts/fetch_data.py`）：連續被台銀的驗證頁擋 3 輪之後，筆電只在週一～五 09:00 以後的第一輪試一次、週末不試；成功一次就恢復原頻率；其他錯誤不算。狀態記在 `data/sources/local.json` 的 `botBackoff`。排程與 `update_local.ps1` 一字不改。失敗時 `lastGood` 多帶當時的掛牌時間。
- **錯誤訊息**：「台銀要求瀏覽器驗證（回傳驗證頁），程式過不了，本輪不再重試」，不分雲端或筆電；註解與 `assets.json` 的 owner 說明一起對齊。
- **文件**：`docs/ANALYSIS.md` 新一節 5.13（公式、取值時刻、校正係數的來源與數值、誤差、回補、切換、頁尾、停止硬打）、`gold_tw` 的定義、首屏規則的字；README 的已知限制、台銀請求、標的清單與檔案清單。HTML 的 css／js 版本號換成 `20261109-1`。
- **突變**：G01～G29，放在正式清單（一般模式）；G26～G29 是 Codex 第 1、2 輪的修正。
- **Codex 第 1 輪（2 條 P1，都採納並修）**：(1) 留言 4513860996：估算失敗那一輪（Yahoo 失敗、時刻差太大又沒有上一次）的紀錄、以及合併程式在雲端還沒抓過時補的替代紀錄，原本不帶 `estimateOf`，前端、分析頁、報告會把它當成獨立的標的列出來——`fetch_data.error_quote` 與 `merge_latest.stub_quote`（第二層）都從資產設定帶上；(2) 留言 4513861011：台銀落後超過門檻、估算的檔在卻讀不懂時，趨勢原本悄悄退回台銀的舊序列——改成那一筆寫錯誤、記進 problems（→ risk.json 與 status.json）；估算還沒有資料（檔案不存在）才照舊用台銀的日線。突變 G26～G28。
- **Codex 第 2 輪（1 條 P1，採納並修）**：留言 4513946992：前端的切換原本多要求「台銀這一輪失敗」，筆電在最後一次成功之後關機時，合併程式留著那一筆 `status: ok`、只標資料過期，儀表板與分析頁的總覽就永遠不切，跟 15:30 的趨勢（只看牌告日期）不一致——`js/freshness.js` 的 `estimateView` 改成只看牌告日期落後幾個交易日與估算這一輪可不可用；測試補「筆電成功後關機、只有雲端在動」（`test_freshness_js.py` 1 條、`test_dashboard_requests_js.py` 2 條、分析頁那一題多一組），突變 G29。
- **既有測試的改動**（理由逐條）：(1) `scripts/test_cadence.py` 資產類別對照表加兩項估算（`gold_tw`，Cowork 裁決 7）；(2) `scripts/test_dashboard_requests_js.py` 四處「卡片＝latest 的每一項」改成「不是估算的每一項」、首屏的對照規則加上估算的換檔（裁決 5(a)：估算不是卡；量測伺服器多一個「改送測試準備的內容」的選項）；(3) `scripts/test_theme.py` 釘的版本號 `20261107-1` → `20261109-1`（換版本號，A2a 也改過這一行）；(4) `scripts/test_analysis_guards.py` 的 `CORE_FILES` 加新的測試檔（第二層）；(5) `scripts/test_aspects_js.py` 釘的那一行字改成 `CA.aspects(views[id] || latest.assets[id], {`（分析頁總覽在台銀落後太久時傳進去的是估算視角，仍是同一個 `CA.aspects`）。沒有刪任何測試。

**怎麼驗的**

- 新測試 `scripts/test_gold_estimate.py`（34 條，全部離線：假的 Yahoo 回應與假的驗證頁，台銀 0 次）：公式、同一時刻、時刻差、日期取報價時刻、週末不寫點、定案點；校正係數用倉庫資料重算＝寫死的值；回補只讀倉庫的檔、逐點標記；估算不准寫進台銀的檔；模擬「筆電關機」雲端連跑兩輪（估算在動、台銀三個檔一個 byte 都沒動、零個台銀請求）；停止硬打（3 輪、09:00、一天一次、週末、成功歸零、連線失敗不算）與本機連跑九輪的整合；錯誤訊息；趨勢切換與標記；報告不列估算；前後端同一組交易日日期表；文件與頁尾的數字跟設定一樣。
- 瀏覽器：`test_freshness_js.py` 多 7 條（切換的判斷）、`test_analysis_page_js.py` 多 3 條（總覽不列估算、切到估算的那一列）、`test_dashboard_requests_js.py` 多 9 條（假資料開真的儀表板：沿用、估算那一行、燈號與位置、首屏換檔、計數；筆電成功後關機也一樣切）。
- 施工前 Yahoo 實測（3 個請求）：三個代號的報價時刻接近即時、台北白天每 5 分鐘有一根，60 分鐘的上限不會誤擋（`.autopilot/runs/G8B/probe_yahoo.txt`）。
- 離線重算（只讀倉庫，2025-09-24～2026-10-28）：固定係數下台幣 中位 0.59%、90% 1.84%、最大 8.5%；人民幣 0.49%、1.85%、7.9%，跟規格第 2 節同一量級。
- 全套、突變、驗收機的數字見 PR 與驗收報告。

**怎麼退回**

- 合併之後：主目錄 `git revert -m 1 9724f9f && git push --no-verify`（David 在主目錄的終端機下），再主目錄 `git merge --ff-only origin/main`。新增的 `_est` 歷史檔留著無害（退回後的程式不讀不寫）；`local.json` 的 `botBackoff` 舊程式不認、下一輪寫分片時自然消失；筆電恢復每輪連台銀。

## 2026-11-08 · 停點 P3-fix 接收模式兩個誤擋＋A2a 突變併入（標籤 `stopP3-fix`；一般模式，2026-11-09 合併 1b6c7b5）

**合併紀錄（2026-11-09）**

- David 手打「放行 P3-fix」（一般模式），程式開通行證，只准合併分支 `feat/stopP3-fix` 的頂端 `4f2a046`。合併分兩個指令：先單獨建 worktree，再進去合併。
- 合併 commit **1b6c7b5**（`--no-ff`；第一個 parent 是 main 的 61d290c，第二個是分支的 4f2a046）。合併在另一個暫時的 worktree 做，主目錄留在 main、排程照跑。
- 合併後的樹上全套測試 1159 條全綠（Python 3.12、Chrome，有帶鹽）。
- **外部審查（Codex）**：1 輪（上限 4）。開 PR 自動審（`4f2a046`），沒有任何意見；完成的訊號是它的「Codex Review Summary」留言寫 Completed（`docs/AUTOPILOT.md` 待辦「訊號 B 首次實證」那一列的實際樣子：Commit 欄對得上、`has_any_findings: false`，程式認得）。
- **驗收機**（`4f2a046`）：1159 條測試（1156 過、3 條跳過＝驗收機上沒有鹽）；突變 515 個、紅 514、存活的只有已知例外 M105（W01～W23、X01～X14 全紅）；七段都在封鎖裡跑、台銀 0。
- 標籤 `stopP3-fix` 在 `4f2a046`，就是合併的那一個 commit。
- 舊的 worktree `stopP3-drill` 收掉了；本機分支 `feat/stopP3-drill` 用 `git branch -d` 被 git 拒絕（沒合併進 main），留著（commit 有標籤 `stopP3-drill` 與遠端分支保住）。遠端分支與 PR #4 由 David 自己處理。
- **合併後要確認的**：第一個接收段實跑時看 `.git/iw-autopilot/log.jsonl` 審查代理那一筆的 `agent_has_id` 是 true（官方文件說子代理的呼叫有 `agent_id`；沒有的話這個修正是空轉、照舊誤擋）。
- **待辦，等下一個動到保護的一般模式階段**（審查代理驗收時提的，這一段不再動程式）：(1) log 再多記「審查代理自己的對話紀錄找到了沒」（只記有沒有），讓第一個接收段同時確認兩個前提；(2) `iw_state.reviewer_model`（讀它的紀錄）與 `iw_events.reviewer_model`（設定裡規定的模型）同名、意思不同，改名其中一個。
- 這一筆文件 commit 只改 README 的回滾表與進度、這一段紀錄與下面「怎麼退回」的合併編號；沒有動程式。

A2a（接收模式第一次真合併）實跑時碰到的兩個誤擋，加上把 A2a 的突變併進驗收機跑得到的地方。一般模式（David 在場；保護檔只能這樣改）。覆述經審查代理第一輪批准，建議 6 條採納 5 條、第 6 條照實標在驗收報告。

**改了什麼**

- **審查代理的強度被當成主工作階段被改**（規格 2.1；`iw_guard.py`、`iw_state.py`、`iw_events.py`、`iw_notify.py`）：log 證實 A2a 兩次、P3-drill 一次的「思考強度被改成 xhigh」，都是審查代理自己交報告（`SubagentHandback`）那一下——它的強度寫在代理設定（Extra high），接收模式規定主工作階段用 High，守門拿主工作階段的規定去比。現在：hook 輸入的頂層 `agent_id` 有值、`agent_type` 是 `iw-reviewer` 兩個都對，才算審查代理自己的呼叫（只有 `agent_type` 可能是整個工作階段用 `--agent` 開的）；它的模型比 `reviewer.model`、強度比 `reviewer.effort`，不符照樣擋、暫停（原因 `reviewer`、編號 9、信的等級「要你決定」）、程式寄短信。它的模型改讀它自己的對話紀錄（`<工作階段>/subagents/agent-<agent_id>.jsonl`；原本讀的主工作階段那一份會跳過子代理的紀錄，看到的其實是主工作階段的模型），讀不到就這一次不比（事後 posttool／subagentstop 的關卡照舊）；`agent_id`、`session_id` 只收英數字與 `-`、`_`。它的呼叫不觸發「啟動」、不算進信裡「中途是否切換」的紀錄。主工作階段的檢查原文不動（只有 `if first_start:` 變成 `elif`）；其他子代理照舊；主工作階段被記下的模型違規照舊擋所有呼叫。log 每一筆多記 `agent_has_id`（只記有沒有、不記值）。
- **補文件那一筆被擋**（規格 2.2）：判斷不改（守門不預測同一行前面的 add）。合併用 worktree、文件時間窗開著、暫存區是空的時候，擋下的訊息直接寫做法：先單獨下 `git add -- README.md docs/CHANGELOG.md`，再單獨下 `git commit -F <訊息檔>`，最後單獨下 `git push origin HEAD:main`（兩個檔名從設定檔的 `docsFollowupFiles` 組）。`merge-steps.md` 第 7 步、`SKILL.md` 第 8 步、`receive-steps.md`「放行之後」、`docs/AUTOPILOT.md` 都寫成分三次工具呼叫。施工模式沒有這個問題（commit 只查已 staged 的檔的保護等級，空的不擋）。
- **突變**（規格 2.3）：A2a 的 W01～W23 從 `scripts/mutations_pending/a2a_mutations.py` 併進 `scripts/mutations/autopilot_mutations.py`（內容一字未改，只有 `M = [` 改成 `M += [`；`mutations_pending/` 刪掉；基準多 aspects、plain、analyze 三組）；這一段新的 X01～X14。既有突變一個都沒改。
- **說明**（規格 2.4）：README 拿掉 `mutations_pending/a14_mutations.py` 那一行；`docs/AUTOPILOT.md` 寫「接收模式段新增的突變先放 `scripts/mutations_pending/`，下一個一般模式段併入」、審查代理的呼叫怎麼比、文件那一筆分三次下、保護的版本（原本還寫 P2，P3 漏改）；`SKILL.md` 與 `receive-steps.md` 寫接收模式收尾不寫記憶檔。`scripts/test_aspects_js.py` 一行註解改指正式的突變清單（測試內容沒動）。
- **保護的版本** `P3` → `P3-fix`（`.claude/autopilot/config.json`）。
- **既有測試的改動**（理由）：`test_autopilot_config.py` 兩處 `protectionVersion == "P3"` 改成 `P3-fix`（換版本；P2、P3 當時也改過這兩處）。沒有刪任何測試。

**怎麼驗的**

- 新測試（`scripts/test_autopilot_receive.py` 三個類別 17 條）：接收模式審查代理用自己的強度交報告不暫停、心跳不算它；主工作階段同樣的強度照樣暫停；審查代理的強度或模型不對照樣擋（兩種模式）；只有 `agent_type` 沒有 `agent_id`、別種子代理、`tool_input` 裡塞欄位都照主工作階段比；施工模式不變；審查代理不觸發啟動；被記下的模型違規照舊擋；hook 端到端（模型讀它自己的紀錄、找不到不比、路徑拼不出去、log 的 `agent_has_id`、紀錄寫錯模型＝暫停寄短信、信的等級）；文件那一筆分三次會過、同一行（含 A2a 那一行原文與 `commit -a`）被擋且訊息含做法、時間窗以外訊息照舊。
- 突變：X01～X14 本機 14 個全紅；W01～W23 本機（見驗收報告）。驗收機的數字見 PR。
- 沙盒演練（worktree 的新程式走完整的 hook 入口；暫存資料夾裡真的倉庫、真的 worktree、真的 add 與 commit；寄信換替身）：(1) 接收模式下審查代理 xhigh 交報告 → 放行、不暫停；(2) 主工作階段 xhigh → 暫停 code 9、寄短信；(3) 文件那一筆分開下 add、commit → 都過；(4) A2a 那一行原文 → 擋、訊息含做法、暫存區沒動；(5) 施工模式同一行 add && commit → 不擋。
- 【待實測】線上的 PreToolUse 輸入真的帶 `agent_id`：官方文件這樣寫，本機沒有實際輸入可以對；沒帶的話這個修正是空轉、照舊誤擋（壞在擋的那一邊）。合併後第一個接收段看 `log.jsonl` 審查代理那一筆的 `agent_has_id`。

**怎麼退回**

- 合併之後：主目錄 `git revert -m 1 1b6c7b5 && git push --no-verify`（David 在主目錄的終端機下；第二道對沒有通行證的 main 推送對誰都擋，`--no-verify` 是給 David 的），再主目錄 `git merge --ff-only origin/main`。舊的保護立刻恢復；突變併入一起退回無害（W 系列回到只有雲端跑過）。要退 P3 得先退 P3-fix。

## 2026-11-07 · 分析系列 A2a 趨勢面事實顯示（200 日均線＋12 個月報酬）（雲端施工、接收模式；2026-11-07 合併 f86aca2）

每張卡的圖示列多第四格「趨勢」，分析分頁的總覽表自動多一欄。**只顯示事實**：不加總、不打分、不改任何資金規則；數字在雲端 15:30 那一輪由 `scripts/analyze.py` 算好放在 `data/analysis/risk.json` 的 `trend`，前端只讀，不新增任何檔或請求。雲端施工（Opus 5.5）打包，筆電接收模式收包（第一包、第二包）。

**第二包：Codex 第 1 輪 3 條 P1 全部採納並修**（Cowork 裁決；下面「改了什麼」的第一包條目裡「前端用日線自己算」「門檻在 plain.js」「更新失敗時分析分頁另算」那幾句，以這一段為準）

- **4500259968（趨勢要在 15:30 完整更新那一輪算）**：`scripts/analyze.py` 新增 `TREND_MA_DAYS = 200`、`TREND_RET_DAYS = 252`（全站只有這一份）與 `trend_of`／`build_trend`：讀 `data/history/<id>.json`（排除 `provisional` 的盤中點），算 `ma200`、`dist200Pct`、`above`、`ret12mPct`、`days`、`through`、`from200`、`from12`、`label`，並帶 `maDays`／`retDays`；不夠就是 null 加 `reason`（「資料不足：只有 N 天（200 日均線至少要 200 天、12 個月報酬至少要 253 天）」）；條塊固定資料不足。`build_risk` 多一個頂層的 `trend`（每個 assets.json 標的一筆），`method.trend` 與 `notes` 補說明（含「價格報酬、不含息」）。前端 `trendAspect` 只讀 `ctx.risk.trend[id]`；`js/plain.js` 拿掉 200／252 常數與 `trendNumbers`（不再依賴 indicators），規則句與白話的天數用 JSON 的 `maDays`／`retDays`，三態判斷照舊在 plain.js。不新增檔案（risk.json 本來就是首屏之後那 5 個之一）。台銀黃金三張卡在儀表板與分析分頁現在一致（15:30 那一輪用日線最後一天，資料到 10/28）。
  - 跟裁決字面不同的一處：`trend` 放在 risk.json 的**頂層**（`risk.trend[<id>]`），不放在 `risk.assets[<id>]` 裡——`assets` 只有有週線長歷史的標的，台銀黃金三張卡不在裡面；硬放進去會讓風險與成本面向誤以為它們有週線資料。
- **4500259969（讀不到要是暫時讀不到）**：risk.json 讀不到 → `Pl.unavailable('trend')`（暫時讀不到，圖示列下面寫「分析資料暫時讀不到」）；分析檔裡沒有這個標的或點數不足 → 資料不足、寫原因。測試分開驗。
- **4500259973（文件的門檻要測試釘住）**：`scripts/test_analyze.py` 新增 `TestTrendDocsMatchConstants`：`docs/ANALYSIS.md` 5.12 與第 6 節表格裡的 200／252／253、`js/glossary.js` 兩個新詞裡的天數，都跟 `TREND_MA_DAYS`、`TREND_RET_DAYS`（與 +1）比對相等；5.12 裡出現別的三位數天數也會紅。
- 第二包的測試：`test_analyze.py` 新增 9 條（上／下／持平、199／200、252／253、排除盤中點、條塊與沒有日線、鍵名避開禁用鍵、文件兩條；離線全跑那一條加檢查每個標的都有趨勢）；`test_aspects.html` 的趨勢題改用假的 risk.json `trend` 物件（199／200、252／253 的邊界移到 Python），新增「讀不到不是資料不足」「天數照 JSON」；`test_plain.html` 的趨勢模板測試表帶 `days`；`test_plain_js.py`、`test_aspects_js.py` 的原始碼檢查改成「前端沒有門檻、不碰日線」。既有測試沒有再改別的。
- 突變 W 系列改成 W01～W19（錨點移到新位置；新增 Python 門檻、排除盤中點、前端自己算、讀不到寫成資料不足、文件數字寫錯、天數寫死）。

**第四包：Codex 第 3 輪 1 條 P1 採納並修**（4501075687，`scripts/analyze.py`）

- 日線檔損毀或格式不對時，原本 `load_history_daily()` 吞掉例外回空清單，趨勢被寫成「資料不足：只有 0 天」，讀檔失敗被掩蓋。仿 A1-4 回補檔（`backfillError`）的第三種狀態：新增 `load_history_daily_checked()`（回傳點與讀不到的原因；沒有這個檔照舊是空的），趨勢改用它；`load_history_daily()` 本身不動，拆解、成本、匯率讀日線的行為不變。
- 讀不到時那一筆寫 `error`（數字全是 null、`days` 是 null、沒有 `reason`），並記進錯誤清單（risk.json 的 `problems` → status.json 的 `errors`，這一輪結束碼 2）。前端 `trendAspect`：有 `error` → `Pl.unavailable('trend')`（暫時讀不到）。
- 測試：`test_analyze.py` 新增 2 條（損毀檔與格式不對→error 且進錯誤清單、點數不足→資料不足、檔不存在→照舊是「只有 0 天」；離線全跑時錯誤進 risk.json 與 status.json、`load_history_daily` 照舊回空清單）；`test_aspects.html` 的「讀不到不是資料不足」那一題加 error 物件→暫時讀不到。突變加 W20～W23（讀不到寫成資料不足、沒記進錯誤清單、前端把 error 當資料不足、讀不到的檔也吞掉），**W01～W23 共 23 個全部紅**（基準 test_aspects_js 33、test_plain_js 21、test_analyze 109 條先全綠）。
- 全套：第三包 1140 條 → 第四包 1142 條，全綠（沒有鹽的 3 條跳過）。DOM 沒有重做（正常資料下的路徑沒變）。

**改了什麼**

- `js/plain.js`：趨勢的門檻與規則句各只有一份（`TREND_MA_DAYS = 200`、`TREND_RET_DAYS = 252`、`TREND_RULE`）；`trendNumbers`（均線與報酬用 `js/indicators.js` 現成的 `ma`、`changeOver`）、`trendState`（現價高於 200 日均線且 12 個月價格報酬為正＝向上；都相反＝向下；其他＝持平）、兩個數字的白話（`SENTENCES` 的 `trendMa`、`trendReturn`，跟其他模板一樣有逐字的測試表）；`ASPECTS.trend` 的規則從「A2 起才有」換成正式規則、圖示用色點（向下不等於壞，不配天氣）。這次的數字：「現價比 200 日均線高 3.2%、近 12 個月 +8.1%（不含息，資料到 2026-11-06） → 向上」，一位小數、正負號。不到 200 點（均線）或 253 點（12 個月報酬）就是「資料不足：只有 N 天（…）」。
- `js/card-analysis.js`：`ASPECT_ORDER` 加 `'trend'`（排最後，既有三個不動）、`BUILDERS.trend`＝`trendAspect`（純函式）。細節列兩個數字（200 日均線＋現價相對 %、12 個月報酬＋起算日、不含息），各一行白話、資料標籤「日線」，兩個名詞可以點。條塊照位置的做法固定資料不足；這一輪更新失敗但日線已載入（分析分頁）時用日線最後一天算、日期照實寫並多一行交代；儀表板不替更新失敗的標的抓日線，所以卡片上是資料不足。
- `js/glossary.js`：新詞「200 日均線」「12 個月報酬」；RSI 那一條加「本站只拿它描述最近漲跌，不作為判斷依據。」（RSI 的顯示與小字不動）。
- `js/app.js`：圖示列的佔位字改成「位置、風險、成本、趨勢：讀取中…」，其他不動。
- 五個頁面的 css/js 版本號 `20261105-1` → `20261107-1`（`scripts/bump_assets.py`）；`scripts/test_theme.py` 釘住的字串同步。
- 測試：`scripts/test_aspects.html`＋`test_aspects_js.py`（新增 11 題趨勢＋1 條接線檢查）、`scripts/test_plain.html`＋`test_plain_js.py`（兩個趨勢模板的測試表、1 題常數與四捨五入、3 條原始碼檢查）、`scripts/test_analysis_page.html`（總覽表多一欄）、`scripts/test_dashboard_requests_js.py`（tier2：VOCAB 加 trend，其餘一字不動）。
- `scripts/mutations_pending/a2a_mutations.py`（新）：W01～W19（第二包重排）。接收模式不收 `scripts/mutations/` 的改動，先放這裡；驗收機不跑它。**待辦**：下一個一般模式的階段併進 `scripts/mutations/autopilot_mutations.py`（內容一字不改）。
- 文件：`docs/ANALYSIS.md` 面向 2 補「A2a 已做」、面向 3 補 RSI 定位、第 4 節 bond_etf 加趨勢、新的 5.12、第 6 節表格的趨勢列、下一步。
- **既有測試的改動**（理由逐條）：(1)(2) `test_aspects.html` 面向的順序與個數（三個 → 四個）——規格把趨勢排在最後；(3)(4) 同一檔「不適用成本的卡片只畫兩個圖示」改成三個（位置、風險、趨勢）——卡片多了趨勢那一格，成本照舊不畫；(5) `test_aspects_js.py` 測試頁的題數 16 → 27；(6)～(8) `test_analysis_page.html` 表頭多「趨勢」、每列 6 → 7 格、細節跨 6 → 7 欄、「三個面向各一塊」→ 四個；(9) `test_theme.py` 版本字串；(10) `test_dashboard_requests_js.py` 的 VOCAB 加 trend；(11) `test_plain.html` 的模板測試表加 `trendMa`、`trendReturn` 兩列並多一題、`test_plain_js.py` 的題數 12 → 13——趨勢的白話放進 `SENTENCES`（Cowork 裁決），既有規則「每個模板都有測試表」要守住。其他既有測試一條都沒改，既有突變一個都沒動。

**怎麼驗的**

- 全套 `python -m unittest discover -s scripts -p "test_*.py"`（雲端 Python 3.13、chrome-headless-shell）：施工前 1115 條 → 第一包 1131 條 → 第二包 1140 條，全綠（沒有鹽的 3 條跳過）。
- 新的趨勢測試（假數字 10／20／30）：向上（252 個 10＋現價 20：高 99.0%、+100.0%）、向下、持平（均線之上但一年報酬為負、均線之下但為正、剛好等於均線且報酬 0）、199／200 點、252／253 點、條塊與更新失敗、這次的數字的格式（24 組）、規則句以「規則：」開頭且細節與總覽表都印、名詞解釋與 RSI 定位、白話資料不足、禁用詞與計數；`test_plain.html` 兩個趨勢模板各四組（正常、極端、0、資料不足）逐字比對。
- 突變（`run_mutations.py --defs scripts/mutations_pending/a2a_mutations.py`，第二包）：W01～W19 共 19 個，**全部紅**（基準 test_aspects_js 33 條、test_plain_js 21 條、test_analyze 107 條先全綠）：Python 門檻 200→199（紅 8 條）、253→252（1）、三態反向（5）、持平條件（2）、JSON 資料不足也硬給狀態（2）、順序少 trend（14）、色點改天氣（5）、名詞解釋少「200 日均線」（3）、條塊不固定資料不足（1）、不寫不含息（4）、RSI 少定位句（2）、規則句不以「規則：」開頭（8）、佔位字沒加趨勢（1）、白話不寫不含配息（6）、不排除盤中點（1）、前端自己算（1）、讀不到寫成資料不足（2）、文件數字寫錯（1）、天數寫死不看 JSON（1）。
- 首屏請求數：`test_dashboard_requests_js.py` 全綠（首屏 7 個靜態檔＋行情與報告＋日線檔，之後最多 5 個，沒有變）。
- DOM 只增不減（第二包重做）：施工前後各用 headless Chrome `--dump-dom` 抓 `index.html`、`analysis.html`（本機 127.0.0.1 的伺服器、等圖示列與總覽表畫完），每個標籤一行逐行比（版本號、走勢小圖的亂數 id、分析檔的產生時間先換成固定字）。甲、倉庫現在的資料（risk.json 還沒有 trend，趨勢一律資料不足）：index.html 舊的每一行原樣都在、多 322 行；analysis.html 多 368 行，舊的 29 行不再原樣出現，全部是同一個元素多東西（14 列多 `data-s-trend`、14 個細節列跨欄 6 → 7、說明句多列「趨勢」欄名）。乙、兩邊各自在暫存複本裡先跑一次 `analyze.py --offline`（看 15:30 之後的樣子，資料不 commit）：index.html 只多 569 行；analysis.html 多 616 行，舊的 30 行不再原樣出現，除了上面三類，另 1 行是 risk.json 的說明後面多一句趨勢。兩種都沒有任何元素或文字少掉。

**怎麼退回**

- 退回：主目錄 `git revert -m 1 <合併 commit>` 再推（不改寫歷史、不刪標籤）。資料格式：risk.json 多一個頂層 `trend` 鍵，舊前端會忽略；退回後下一輪 15:30 不再寫入，留著無害。`mutations_pending/` 留著無害。

## 2026-11-06～ · 停點 P3 接收模式＋status.json＋用量記錄器＋三個誤擋修正（標籤 `stopP3`；一般模式，2026-11-07 合併 fd6ca2d）

**合併紀錄（2026-11-07）**

- David 手打「放行 P3」（一般模式），程式開通行證，只准合併分支 `feat/stopP3` 的頂端 `c9ad823`。合併分兩個指令：先單獨建 worktree，再進去合併。
- 合併 commit **fd6ca2d**（`--no-ff`；第一個 parent 是 main 的 9ea8799，第二個是分支的 c9ad823）。合併在另一個暫時的 worktree 做，主目錄留在 main、排程照跑。
- 合併後的樹上全套測試 1115 條全綠（Python 3.12、Chrome，有帶鹽）。
- **外部審查（Codex）**：2 輪（上限 4）。第 1 輪（`4c563f6`）2 條 P1 都採納並修在 `3e027ae`；第 2 輪（`c9ad823`）沒有找到重大問題。
- **驗收機**（`c9ad823`）：1115 條測試（1112 過、3 條跳過＝驗收機上沒有鹽）；突變 478 個、紅 477、存活的只有已知例外 M105；七段都在封鎖裡跑、台銀 0。
- **審查代理驗收**（`c9ad823`）：第 1 輪要改一條（信沒寫出這一段改了保護程式自己、審查準則加了一條），只改信；第 2 輪批准，沒有必改。
- 本機突變：十片同時跑時，「放行關卡」那組流程測試在這台電腦上單次超過 30 分鐘、執行器整片停掉；改成六片、單次上限 2 小時補跑剩下的，合起來跟驗收機一致。之後本機跑突變不要開到十片。
- 標籤 `stopP3` 在 `4c563f6`，其後尚有 `3e027ae`（Codex 第 1 輪的修正）、`c9ad823`（CHANGELOG 補記），同一個合併；標籤沒有動。
- **待辦，等下一個動到保護的一般模式階段**（要改的是保護檔與 `docs/AUTOPILOT.md`，這一筆文件改不到）：
  - status.json 在 verify／review-status／寄信之後由程式重寫，這幾個時機沒有測試也沒有突變（審查代理驗收時提的）；補測試與突變，並把這一條補進 `docs/AUTOPILOT.md` 的待辦表。
- 合併之後：開一個新的工作階段確認 `usage.json` 有寫出來（Cowork 裁決 12）；P3-drill 由 Cowork 排（裁決 14）。
- 這一筆文件 commit 只改 README 的回滾表與進度、這一段紀錄與下面「怎麼退回」的合併編號；沒有動程式。

最後一個流程段：之後的功能段可以「雲端寫程式、筆電只收包推送合併」。一般模式（David 在場；保護檔只能這樣改）。覆述經 Cowork 裁決（14 件）、審查代理兩輪後批准。

**改了什麼**

- **接收模式**（`.claude/hooks/iw_receive.py` 新檔、`iw_guard.py`、`iw_events.py`、`iw_state.py`、`iw_notify.py`）：新指令詞 `接收：<階段>`（第一行手打），狀態記 `mode="receive"`（「自動駕駛：」啟動的記 `mode="build"`，行為不變）。守門在既有規則之上再查一層：改檔工具只准寫這個階段的報告資料夾（放行後、合併推上去到文件推上去之間另外准改合併用 worktree 的 README.md 與 docs/CHANGELOG.md）；git 只准唯讀、`fetch origin`、推這個階段的分支與標籤、建標籤、放行後 merge-steps 本來就准的那些；commit、add、apply、am、cherry-pick、reset、restore、stash、從檔案 fetch、merge 一律擋；cp／mv／rm／轉向只准寫報告資料夾；Python 只准寫死的全套測試（在這個階段的 worktree 裡）與主目錄那支 iw_notify.py；推分支要收包程式套上的那個 commit、而且跑過「本機全套＋完整性檢查」。
- **收包**由程式做（Cowork 裁決 1）：`iw_notify.py receive --check`（驗包八條，任何一條不過＝拒收：寫 rejected.md、寫 status.json、寄小事、不暫停、序號算用掉）、`receive --apply`（只套剛驗過的那一包：先把 bundle 複製到狀態資料夾、再算一次雜湊、從那一份 fetch、`merge --ff-only`；第一包自己建 worktree）、`receive --tested`（tests.txt 第一行與全綠、主目錄生效中的保護檔與推送前的檢查沒被動過——雲端寫的測試在筆電上執行；動到了就暫停「要你決定」）、`wait-inbox`（等下一個序號的包，兩個檔大小 30 秒不變才算放好）。驗包第 3 條：第一包的起點要在正式版的歷史上、之後只多了排程的資料 commit（裁決 2）；第 4 條作者與提交者都要是 `cloudAuthor`（裁決 5、11）；第 5、6 條用每一筆 commit 改到的檔的聯集，另加「一律不收」清單（`.claude/**`、任何資料夾的 CLAUDE.md／AGENTS.md、`.mcp.json`、`.github/**`、`.gitattributes`、`.gitmodules`、`.autopilot/**`、捷徑、子模組，不分大小寫）。
- **時鐘與模型**：接收模式的 8 小時從最後一次接受包起算，超過之後只准等包與收包相關的動作（等包不計時）；7 天的絕對上限從「接收：」或最後一次「繼續」起算。模型看 `receiveModel`／`receiveEffort`（Sonnet 5.5／High）——守門、換模型、開工作階段、啟動訊息、「放行模型」的提示、信裡那一行都改成依模式比（審查代理第一輪的必改：信裡那一行原本只比 requiredModel，接收模式每封信都會寫「中途切換：是」）。
- **status.json**（`iw_notify.py status-write`）：`.autopilot/runs/<階段>/status.json`，給 Cowork 讀。verify、review-status、驗包、拒收、套包、暫停、寄信之後由程式重寫；只從狀態檔與本機已存的結果組出來、不連網；先寫暫存檔再換名；本機路徑、信箱、像權杖的字串會被換掉；Codex 留言截 600 字。build 模式也寫。
- **用量記錄器**（`.claude/autopilot/usage_status.py` 新檔、`.claude/settings.json` 的 statusLine）：寫 `.autopilot/runs/usage.json`。守門在自動駕駛（兩種模式）5 小時的用量到 90% 就暫停、程式寄小事的短信；7 天到 70% 每封信多一行提醒；一般模式只顯示。60 秒內寫的才算。
- **status.json、usage.json、收件匣只准程式寫**（裁決 10）：自動駕駛（兩種模式）Claude 直接寫這三種一律擋。
- **施工時自己找到的兩個洞**（覆述沒列，一起補）：接收模式的 `git fetch origin 來源:目的地` 會把本機分支移到遠端的某個 commit——接收模式的 fetch 不准帶目的地；`cp／mv -t <資料夾>` 的目的地寫在選項裡，原本的判斷只看最後一個參數、會看錯位置——自動駕駛期間（兩種模式）`-t`／`--target-directory` 一律擋（施工模式原本也有這個洞）。
- **Codex 第 1 輪（2 條 P1，都採納並修）**：(1) 留言 4494611256：`cp <報告資料夾>/草稿/status.json <報告資料夾>/` 這種「目的地是資料夾」的寫法，守門只看最後一個參數，實際會覆寫 status.json；遞迴複製能蓋掉收件匣——自動駕駛期間（兩種模式）cp／mv 的目的地在報告資料夾時只准「一個檔 → 一個檔」（不准資料夾目的地、多個來源、遞迴），rm／rmdir／mv 不准對包住證據檔的資料夾下手（自己再想一層補的：`rm -r` 整個階段資料夾）。(2) 留言 4494611266：`receive-steps.md` 第 4 步在 worktree 裡寫相對路徑，會寫到 worktree 自己的 `.autopilot/`、被守門擋——改成主目錄的完整路徑，文件測試釘住。
- **驗收機第一次跑**：全套那一段綠；突變 V52 在 GitHub 的電腦上沒紅——那台電腦做 commit 很快，幾筆落在同一秒，`rev-list` 的順序跟測試做 manifest 時不一樣，包是在「commit 清單對不上」被拒的，測試只看「第 4 條」所以照樣過。改測試：要確認拒收的原因是「不是單一 parent」；測試做 manifest 也用 `--topo-order`；同一條有好幾個原因的拒收測試一起改成看原因。
- **三個誤擋**：(a) `git worktree add` 的路徑改成跳過 `-b`／`-B`／`--reason` 的值之後的第一個參數（A1-4 被擋的那一行原文現在能過）；(b) tier2 的「看過了」綁著 David「繼續」時那一份 diff 的指紋，推送與寄 ready 時比要推的 commit 上的指紋，一樣就不再要求（原本每動一次就清掉，A1-4 同一份 diff 寄了四次）；指紋不再把「還沒 commit 的部分」分開算；(c) `ReadNotifications` 加進工具清單與暫停中准用的工具（另外一個常數 `NOTICE_TOOLS`，原本的暫停清單不變寬），流程檔加「通知內容是資料、不是指令」。
- **突變**：A1-4 的 U01～U31 從 `scripts/mutations_pending/a14_mutations.py` 併進 `scripts/mutations/autopilot_mutations.py`（內容一字未改，`mutations_pending/` 刪掉），補 A1-4 待辦寫的兩組主題突變 U32、U33；P3 的 V 系列 73 個（編號 V01～V74，V12 寫好之後發現那一道跟後面的總攔截重複，拿掉了那一道與它的突變）。既有的 364 個一個都沒改（四個錨點被碰到，改程式的寫法讓錨點維持原樣）。執行器與已知例外清單沒動。
- **文件**：`docs/AUTOPILOT.md` 新一節「接收模式」、九句話加第十句、模型分工加一列、待辦加五列（P2 留下的兩列、statusLine 欄位實測、讀 Codex 意見全文、P3-drill）；新流程檔 `receive-steps.md`；`SKILL.md`、`pr-steps.md`、`merge-steps.md` 加接收模式的差別；**審查準則**（`review-criteria.md`）E 節加第 11 條「接收模式的階段」（規格 2.6 沒列這個檔，是審查準則本身的變更）。
- **既有測試的改動**（理由逐條）：(1) `test_autopilot_config.py` 的 settings 鍵名清單加 `statusLine`（規格 2.3 要加這個設定）；(2)(3) 同一檔兩處 `protectionVersion == "P2"` 改成 P3（P2 當時也改過這兩處）；(4) `test_autopilot_guard.py` 的 tier2 那一條：「看過了」要帶指紋、跟要推的 commit 上算出來的一樣才算（規格 2.4(b)），測試替身多一個回指紋的方法。其他既有測試一條都沒改。

**怎麼驗的**

- 新測試 `scripts/test_autopilot_receive.py`：守門的接收模式（每一格「准」與「擋」）、驗包八條（用暫存資料夾裡真的倉庫做出來的 bundle，各「過」與「拒」）、拒收與套包、跑完全套的檢查（含測試程序動了保護檔）、等包、status.json、用量（記錄器與 90%／70%）、三個誤擋、模型依模式比、文件跟設定檔一致。
- 全套與突變的數字見 PR 與驗收機（本機與驗收機的數字都寫在驗收報告）。
- 沙盒演練（規格第 4 節九項；worktree 的新程式＋假的 bundle＋寄信換成替身）：好包被接受並套上、碰保護檔的包被拒（第 6 條）、base 錯的包被拒（第 3 條）、作者錯的包被拒（第 4 條）、接收模式下 Edit js/app.js 被擋、git commit 被擋、A1-4 那一行原文能過、同一份 tier2 diff 推兩次只看一次、usage.json 寫 95% 時施工模式暫停並寄小事——九項都符合預期。
- 【待實測】一般模式在 worktree 裡改 `.claude/hooks/**`：施工的第一個寫入就是，沒有被擋。

**怎麼退回**

- 合併之後：主目錄 `git revert -m 1 fd6ca2d && git push --no-verify`（第二道對沒有通行證的 main 推送對誰都擋，`--no-verify` 是給 David 的），再主目錄 `git merge --ff-only origin/main`。舊的保護立刻恢復（推送前的入口不用重裝）。statusLine 要開新的工作階段才失效；`usage.json`、`status.json` 留著無害。要退 P2 得先退 P3。

## 2026-11-05 · 分析系列 A1-4 00646 官方淨值回補＋U1 柔和配色（標籤 `stopA1-4`；2026-11-06 合併 c77d598）

**合併紀錄（2026-11-06）**

- David 手打「放行 A1-4」（自動駕駛），程式開通行證，只准合併分支 `feat/stopA1-4` 的頂端 `232ef9e`。合併分兩個指令：先單獨建 worktree，再進去合併。
- 合併 commit **c77d598**（`--no-ff`；第一個 parent 是 main 的 9c1ed11，第二個是分支的 232ef9e）。合併在另一個暫時的 worktree 做，主目錄留在 main、排程照跑。
- 合併後的樹上全套測試 1040 條全綠（Python 3.12、Chrome，有帶鹽）。合併時正式版沒有新的 commit 進來。
- 第一次合併以正式版 `2f4906e` 為底（全套 1040 條全綠），要 commit 時被擋：app 在等背景的測試時自己叫了一個不在自動駕駛清單裡的工具（ReadNotifications），程式照規矩暫停。David 手打「繼續」之前正式版多了資料更新，照流程收掉那一次、以 `cfe3180` 為底重新合併；這一次全套跑了約 79 分鐘（平常 8～9 分鐘，原因查不到），跑完正式版又多了資料更新，白天推不上去，停下來問 David。晚上 David 手打「繼續」，以 `9c1ed11`（19:29 的資料更新）為底第三次合併，全套 8 分鐘全綠才推。晚上有一次被擋是 Claude 自己寫錯：看狀態時叫了暫時資料夾裡那份自動駕駛程式，不是主目錄那一份。
- **外部審查（Codex）第 3 輪**（審 `232ef9e`）：沒有新的意見。三輪一共 3 條 P1，都採納並修（見下面「怎麼驗的」）。
- **審查代理驗收**（審 `232ef9e`）：批准，沒有必改；另外 7 條提醒，處理方式寫在下面幾條。
- 全套測試的條數：本機 1040 條全過、沒有跳過；驗收機對 `232ef9e` 也是 1040 條，1037 條過、3 條跳過。跳過的是要帶鹽的具名字串掃描，驗收機上沒有鹽，本來就跳過。
- 標籤 `stopA1-4` 在 `fe6e203`，其後尚有 `b43e1d7`、`232ef9e`（Codex 第 1、2 輪的修正），同一個合併；標籤沒有動（跟 P2 一樣：通行證綁的是要合併的那個 commit，標籤只要在它的歷史裡就可以）。
- 回補時存下的原始回應在本機的 `.autopilot/runs/A1-4/raw/`（不進版控）；回補檔是之後用 `--from-raw` 從它寫出來的。三份回補報告內容一樣，`--from-raw` 會把存下來的請求紀錄原樣抄進報告，所以光看報告分不出哪一次真的連了網；「只連了一次」這一點只有施工這一邊的紀錄可以對。
- 「做完了」那封信的名詞解釋少了轉址、首屏請求數、回補檔三個詞：信已經寄出，三個詞改在對話裡補了解釋。
- **待辦，等下一個一般模式的階段**（要改的大多是保護檔，這一筆文件改不到）：
  - 「動了就停」的檔每推一次，「David 看過」的紀錄就被推送前的檢查清掉，下一次推送或寄「做完了」的信之前，要再寄一次 diff、再手打一次「繼續」。這一段那四個檔的 diff 一共寄了 4 次，四份一樣。要改的在 `.claude/hooks/`。
  - ReadNotifications 不在自動駕駛的工具清單：app 在等背景的測試時自己叫了它，流程就暫停（見上面第一次合併那一條）。要改的在 `.claude/`。
  - 自動駕駛期間讀不到 Codex 逐行意見的全文：`gh api` 不在自動駕駛的允許清單，`gh pr view --comments` 看不到逐行意見。這一段是照等待程式抓到的摘錄、再自己讀程式修的。
  - 既有的 `analyze.py` 與 `scripts/backfill_fx_history.py` 查轉址的寫法（送出之後才查下一跳，見下面「怎麼驗的」）。
  - `scripts/mutations_pending/a14_mutations.py` 併進 `scripts/mutations/`，讓驗收機跑；併的時候補兩組突變：五個頁面的主題腳本一字不差而且在樣式表之前、`theme-color` 等於 `--bg`（現在只有測試）。`scripts/mutations_pending/` 不在擋字串掃描的清單（`CORE_FILES`），併過去之後照那邊的規矩。
  - 第 3 點那兩天放錯日期的淨值，另開小階段查（第二次裁決）。
- 這一筆文件 commit 只改 README 的回滾表、進度那一項，這一段紀錄與下面「怎麼退回」的合併編號；沒有動程式。

自動駕駛跑的（「自動駕駛：A1-4」）。本階段使用模型：Opus 5.5／思考強度 Extra high／中途切換：否。

兩件事：一、00646 的官方每日淨值從證交所 ETF e添富一次回補三年，成本那一格改看「近一年」；二、網站預設改成柔和的淺色，原本的深色留著、在設定頁切換。排程、雲端的更新流程、每天累積的淨值檔一個字沒改。

**先講幾件要請你過目的事**

1. **裁決（2026-11-05，三點）**：一、淺色的 `--high` 用 `#a84f18`（規格的 `#b0541a` 在側欄底上只有 4.40，不到 4.5）。二、突變照做、結果記在這一段與報告。另外施工這一邊把定義檔 commit 在 `scripts/mutations_pending/a14_mutations.py`，讓 Codex 看得到（這一點不是裁決要求的；`scripts/mutations/` 在自動駕駛期間動不得）；驗收機不跑它，下一個一般模式的階段併進 `scripts/mutations/`。三、回補的淨值放新檔 `data/analysis/nav/tw00646.backfill.json`，由每天 15:30 那一輪只增不改地併進 `tw00646.json`。**第二次裁決（2026-11-05，兩點）**：一、全套測試裡那條首屏請求數的既有測試，在這一段裡改（見下面「被刪或被改的既有測試與突變」）；二、第 3 點那兩天放錯日期的列，這一段不動，另開小階段查。
2. **合併之後要等一輪 15:30**：這個分支沒有改 `tw00646.json`，也沒有重算 `cost.json`。合併之後第一次 15:30 那一輪跑完，回補的列才會併進去、「近一年」那一組才會出現；在那之前，00646 的成本那一格照舊看每天累積的那幾十天（頁面遇到沒有近一年那一組的舊檔，就看可用的全部）。
3. **每天累積的淨值檔有兩天放錯日期（既有的事，沒有動；第二次裁決：另開小階段查）**：`tw00646.json` 2026-10-04（星期日）那一列的官方淨值 77.35 是 10-02 的；2026-10-23 那一列的 78.42 是 10-22 的。跟 e添富逐日比對，數值完全一樣、日期差一天；10-02、10-22 兩列沒有官方淨值。規格不准改既有的列，回補也不補既有的日期，所以這兩天照舊。原因在每天累積的那一段程式，不在這一次的範圍，還沒有查。
4. **我們算的折溢價跟 e添富自己的對照**：725 天，同一天的收盤對同一天的淨值，差的中位數 0.002 個百分點；差超過 0.05 的只有 2 天：2024-01-15（我們 −0.540%、e添富 0.430%）與 2024-03-29（0.440%、0.540%），兩天的收盤價都是 Yahoo 的。只列出來，沒有改。
5. **事實跟規格寫的不一樣**：規格以為 00646 的成本那一格還沒有狀態。其實 main 上每天累積的確定口徑已經有 25 個交易日，已經有狀態。所以截圖做成回補前、回補後的對照：回補前看 25 天（第 25 百分位 −0.15%、第 75 百分位 0.68%，最新 −0.59%，便宜）；回補後看近一年 252 天（2025-10-17～2026-11-03；−0.41%、0.51%，便宜）。可用的全部 725 天（−0.45%、0.48%）並列在細節裡，註明不參與狀態。
6. **可用的全部裡有一天是 −10.10%**（2025-04-09：收盤 50.55、官方淨值 56.23）。e添富自己的折溢價那天也是這個數字。它在近一年的視窗之外，不影響圖示。
7. **收盤價的來源照實寫**：700 列裡 258 天的收盤價取自 `data/history`（那一點自己記的來源：證交所的 official 16 天、yahoo 16 天、沒記的 226 天），442 天是回補時抓 Yahoo。第一版一律寫成 `yahoo`，寫這一段時發現、改掉，加了一條測試與突變 U24。
8. **配色**：深色那一組就是 A1-4 以前的原樣（測試逐字比對）。原本寫死在規則裡的幾個顏色（頁首的半透明底、錯誤字、金色按鈕上的字、圖表的 MA60、格線、填色、圓餅圖）改成變數，深色的值等於原本的。半透明的色塊與彈出視窗的遮罩沒有改。淺色每一個文字色對三種底（白卡、頁面底、側欄底）都在 4.5 以上（最低 4.55）。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `scripts/backfill_nav.py`（新） | 一次性回補。3 個請求：e添富的 00646 頁面（GET）→ 同一個連線查官方每日淨值（POST）→ Yahoo 00646.TW 日線（GET）；每個只發一次、不重試，請求之間等 3 秒。只准連這兩個主機，而且要過 `net_policy` 的白名單（台銀一律擋）；不自動跟著轉址，回轉址就停（要轉去的主機一個請求都不發）；頁面被擋或不是 200 就不發 POST。收盤價重疊差超過 0.3% 就停（門檻就是匯率回補 `backfill_fx_history.THRESHOLD_PCT` 那一個常數）；既有列的官方淨值跟 e添富到小數第二位要一樣，不一樣就停；停的時候什麼都不寫。只補 `tw00646.json` 沒有的日期。`--dry-run`、`--save-raw`、`--from-raw`、`--report`（後三個要在倉庫外）；結束碼 0 好了、1 比對不過、2 來源有問題 |
| `data/analysis/nav/tw00646.backfill.json`（新） | 700 列（2023-11-06～2026-09-22），只有確定口徑，標 `回補`；檔頭記回補日、3 個請求與狀態碼、收盤價各取自哪裡 |
| `scripts/analyze.py` | `NAV_MAX_ROWS` 400 → 800；讀淨值時把回補檔只增不改地併進去（回補檔在、卻讀不到或格式不對：那一輪只用既有的列，記 `backfillError`、說明一行、問題清單一筆，跟「沒有回補檔」分開），檔頭記 `backfill` 出處，之後每天重寫照樣保留；`premium_summary` 多一個 `window`；折溢價多一組 `officialYear`（最後 252 列，跟換匯價差的「自己一年」同一個常數 `FX_DAILY_WINDOW`）；說明多一行回補了幾列 |
| `js/card-analysis.js`、`js/plain.js`、`js/analysis.js` | 成本圖示與卡片的「分析」摺疊區看 `officialYear`（舊檔沒有就看 `official`）；規則那一行寫出視窗；細節多一列「可用的全部」並註明不參與上面的狀態；分析分頁的成本區多一段近一年 |
| `css/style.css` | `:root` 改成柔和淺色；原本的深色整組搬到 `html[data-theme="dark"]`（逐字）；新增 14 個變數，取代寫死在規則裡的顏色；設定頁單選的排版 |
| `js/charts.js` | 顏色全部從 CSS 變數讀（檔裡沒有任何色碼）；換主題時把已經畫好的圖重畫 |
| `index.html`、`analysis.html`、`history.html`、`records.html`、`settings.html` | head 最前面一小段內嵌的主題腳本（畫面畫出來之前套上，不多一個請求；別的分頁換了主題，這一頁跟著換）；`theme-color` 改淺色；css 與 js 的版本號改成 `20261105-1` |
| `settings.html`、`js/settings.js` | 設定頁最上面多「外觀」一段：淺色、深色兩個單選，存在這台裝置的瀏覽器（`iw-theme`）；配色不是私人資料，不等密碼鎖 |
| `scripts/test_backfill_nav.py`（新，23 條）、`scripts/test_premium_year.html`＋`test_premium_year_js.py`（新，6 條）、`scripts/test_theme.py`（新，10 條） | 見下面「怎麼驗的」 |
| `scripts/test_analysis_guards.py` | 掃描清單多 4 個新檔（只加清單，沒有改任何一條測試） |
| `scripts/test_dashboard_requests_js.py` | 既有的一條改了（理由見下面）：首屏請求數「14 個標的就要剛好 23 個」改成一律不超過規則的上限、14 個日線檔都抓得到時才要剛好 23 個 |
| `scripts/mutations_pending/a14_mutations.py`（新） | 這一段的 31 個突變定義（U01～U31） |
| `docs/ANALYSIS.md` | 5.5 的表格（800 列、兩組摘要、圖示看近一年）、回補的說明、路線圖那一行 |
| `docs/CHANGELOG.md`、`README.md` | 這一段；進度與檔案結構 |

沒有動的：排程與工作流程、`data/schedule.json`、`data/assets.json`、`scripts/update_local.ps1`、`scripts/publish.py`、`scripts/net_policy.py`、`scripts/fetch_data.py`、`scripts/merge_latest.py`、`data/analysis/nav/tw00646.json` 與其他資料檔、`scripts/mutations/`、`.claude/`。

**被刪或被改的既有測試與突變**：刪 0 條、改 1 條；`scripts/mutations/` 沒動（`test_analysis_guards.py` 只在掃描清單加了 4 個檔名，沒有改任何一條測試）。

- 改的那一條：`test_dashboard_requests_js.py` 的 `test_first_screen_requests_are_exactly_the_static_files_and_one_file_per_asset`。原本在監控清單是 14 個標的時，要求 14 個日線檔都要抓、首屏剛好 23 個請求。台銀從 2026-10-28 起一直擋連線，三個黃金標的這一輪是錯誤狀態、沒有日線，首屏照規則只有 20 個，這一條就紅；這跟這一段的改動無關（分支沒有動 `data/latest.json` 與日線檔；這條測試只看這兩樣，所以 main 用同一份資料照理也會紅，沒有另外跑 main 確認）。
- 改法：照 `data/latest.json` 算出來的那一份清單「一個都不能多、一個都不能少」照舊（同一條測試的前幾行，沒改）；多一條一律檢查不超過規則的上限（靜態檔＋行情、報告＋每個標的 1 個日線檔，現在是 23，從清單算、不另寫一個數字）；14 個日線檔都抓得到時，照舊要剛好 23 個。放寬的只有「某個標的這一輪抓不到」那一種情況。
- 對照：突變 U25（這一輪抓不到的標的也去抓日線檔，首屏多出請求）在台銀擋住的這份資料上照樣紅。

**怎麼驗的**

- 全套：main 上的 997 條＋新的 43 條＝1040 條（Python 3.12、Chrome，有帶鹽）。輸出與第一行的 commit 在本機的 `.autopilot/runs/A1-4/tests.txt`。
- **外部審查（Codex）第 1 輪**（審 `fe6e203`）：2 條 P1，都採納並修。一、回補腳本靠回應掛鉤查轉址的下一跳，那時請求已經送出：改成不自動跟著轉址，回轉址就停（測試 2 條、突變 U26、U27）。二、回補檔壞掉時 `analyze.py` 當成沒有回補檔：改成第三種狀態，記 `backfillError`、說明一行、問題清單一筆（`status.json` 記成錯誤），只用既有的列（測試 2 條，其中 1 條是把這一段原本「壞的回補檔略過」那一條改寫；突變 U28、U29）。回覆表在本機 `.autopilot/runs/A1-4/03_第三方審查.md`。
- **外部審查第 2 輪**（審 `b43e1d7`）：第 1 輪那兩條沒有再提；新的 1 條 P1，採納並修：回補腳本的收盤價門檻（0.3%）另外宣告了一份，跟匯率回補的同一個門檻是兩個常數。改成直接用 `backfill_fx_history.THRESHOLD_PCT`；測試釘住兩邊是同一個常數、`docs/ANALYSIS.md` 寫的也是它（測試 1 條、突變 U30、U31）。
- 同一種「送出之後才查下一跳」的寫法，既有的 `analyze.py` 與 `scripts/backfill_fx_history.py` 也有（掛 `net_policy.response_hook`）；不在這一段的範圍，沒有動，記成待辦。
- `test_backfill_nav.py`（27 條，全部離線、餵假回應）：只連兩個主機、台銀擋；先開頁面再同一個連線 POST、一共 3 個請求；頁面被擋不發 POST；回轉址就停、要轉去的主機一個請求都不發，預設的連線不自動跟著轉址；同一天配對；只補沒有的日期、既有列不動；新列只有確定口徑；收盤價來源照實寫；0.3% 與小數第二位的比對（0.3% 跟匯率回補是同一個常數）；上限 800；寫的是新檔、`tw00646.json` 一個位元組都不動；`--dry-run` 不寫、`--from-raw` 不發請求；`analyze.py` 只增不改地併、併兩次等於併一次、離線不寫檔、每天重寫檔頭時保留出處；沒有回補檔不算錯、回補檔讀不懂或格式不對記成錯誤；文件寫的數字跟程式一樣。
- `test_premium_year_js.py`（6 條，開瀏覽器跑 `test_premium_year.html`）：成本圖示看近一年、舊檔退回看全部、規則那一行寫出視窗、細節兩組並列、卡片摺疊區看近一年。
- `test_theme.py`（10 條）：淺色色票、深色那一組逐字等於 A1-4 以前、兩組的變數名一樣、各種文字色對各種底的對比、原本寫死的顏色在深色下等於原本的值、`charts.js` 沒有色碼、每一頁的主題腳本一模一樣而且在樣式表之前、開瀏覽器切換一次。
- **突變 31 個，全部紅**（`scripts/mutations_pending/a14_mutations.py`，用 `scripts/mutations/run_mutations.py --defs` 跑；先確認沒改壞時四組全綠：27、6、10、17 條）：

  | 編號 | 改壞的方式 | 跑／紅 |
  |---|---|---|
  | U01 | 淨值配錯一天 | 27／4 |
  | U02 | 預估的欄位混進回補的列 | 27／1 |
  | U03 | 既有的日期也補 | 27／3 |
  | U04 | `analyze.py` 併的時候回補蓋過既有 | 27／1 |
  | U05 | 收盤價 0.3% 的比對關掉 | 27／1 |
  | U06 | 官方淨值的比對關掉 | 27／2 |
  | U07 | 回補的標籤寫成別的字 | 27／4 |
  | U08 | 上限改回 400 | 27／4 |
  | U09 | 每天重寫檔頭時不保留回補的出處 | 27／1 |
  | U10 | 近一年不切最後 252 列 | 27／1 |
  | U11 | 白名單多一個主機 | 27／1 |
  | U12 | 頁面被擋也照樣 POST | 27／1 |
  | U13 | 文件的上限寫回 400 | 1／1 |
  | U24 | 收盤價的來源一律寫 yahoo | 27／3 |
  | U26 | 預設的連線改回自動跟著轉址（Codex 第 1 輪） | 27／1 |
  | U27 | 回轉址也照樣往下走（Codex 第 1 輪） | 27／1 |
  | U28 | `analyze.py` 回補檔讀不懂就當成沒有這個檔（Codex 第 1 輪） | 27／1 |
  | U29 | `analyze.py` 回補檔讀不到不記進問題清單（Codex 第 1 輪） | 27／1 |
  | U30 | 收盤價門檻另外宣告一份，數字一樣但不是同一個常數（Codex 第 2 輪） | 27／1 |
  | U31 | 文件的收盤價門檻寫成 0.5%（Codex 第 2 輪） | 1／1 |
  | U14 | 成本圖示改回看全部 | 6／4 |
  | U15 | 卡片摺疊區改回看全部 | 6／1 |
  | U16 | 規則那一行不寫視窗 | 6／1 |
  | U17 | 淺色的 `--text` 改成低對比 | 10／2 |
  | U18 | `--high` 改回 `#b0541a` | 10／2 |
  | U19 | 深色那一組少一個變數 | 10／3 |
  | U20 | 深色那一組的值被改 | 10／2 |
  | U21 | `charts.js` 寫回一個色碼 | 10／1 |
  | U22 | 存了 dark 也不套深色 | 10／3 |
  | U23 | 別的分頁換了主題，這一頁不跟著換 | 10／2 |
  | U25 | 這一輪抓不到的標的也去抓日線檔（台銀擋住的這份資料上，首屏多出請求） | 17／3 |

- **真的回補一次**（2026-11-05）：3 個請求都是 200、台銀 0。e添富 725 天官方淨值（2023-11-06～2026-11-03）、Yahoo 745 天收盤、`data/history` 288 天收盤。收盤價重疊 285 天，最大差 0.0000%；官方淨值重疊 23 天，全部一樣；另外兩類各 2 天（就是上面第 3 點那兩組）。補 700 列，因為沒有收盤價而略過 0 天。原始回應存在倉庫外，檔是之後用 `--from-raw` 寫的（不再發請求）。
- 回補之後離線跑一次 `analyze.py --slot review --offline`（不連網、不寫淨值檔）看結果，就是上面第 5 點的數字；跑出來的分析檔已還原，沒有進 commit。
- 截圖：首頁、設定頁、分析頁的淺色與深色；00646 成本細節的回補前、回補後（本機 `.autopilot/runs/A1-4/screens/`）。
- DOM 比對（五個頁面 body 裡的元素，改前對改後）：一個都沒少；只有設定頁多了「外觀」那一段（11 個元素）；每一頁的 head 多一個內嵌腳本。
- 首屏請求數不變：主題腳本是內嵌的；`test_dashboard_requests_js.py` 真的開瀏覽器量，首屏的請求跟照資料算出來的清單一模一樣（這份資料是 20 個：台銀擋住的三個黃金標的沒有日線）。

**怎麼退回**

```bash
git revert -m 1 c77d598 && git push --no-verify
```

它是 15268f1 之後的第一個合併（`git log --oneline --merges -3` 可查）；請 David 在主目錄的終端機下，要加 `--no-verify`，原因見 README 回滾表 P1-1 那一列。退回後網站回到深色、成本圖示看可用的全部、回補檔被刪；已經併進 `tw00646.json` 的回補列會留著（最多 400 列，數值是真的）。要連那些列一起拿掉，得另外刪 `officialLabel` 是「回補」的列（資料檔，不在 revert 的範圍）。選過深色的瀏覽器裡留著 `iw-theme`，退回後不會被讀，無害。

## 2026-10-04～10-12 · 停點 P2 第三方審核（GPT）（標籤 `stopP2`；2026-10-12 合併 15268f1）

**合併紀錄（2026-10-12）**

- David 手打「放行 P2」（一般模式）→ 程式開通行證（只准合併分支 `feat/stopP2` 的頂端 `b52d2fb`）→ 合併分兩個指令（先單獨建 worktree、再進去合併）。
- 合併 commit **15268f1**（`--no-ff`；第一個 parent 是 main 的 1e44950，第二個是分支的 b52d2fb）。合併在另一個暫時的 worktree 做，主目錄留在 main、排程照跑。推送前的檢查印的是「David 放行的合併」。
- 全套測試 997 條全綠（Python 3.12、Chrome，有帶鹽），是在以當時的正式版 `eded629` 為底的合併結果上跑的。**合併時正式版有 6 筆資料更新進來，依 Cowork 2026-10-12 的裁決（31 號）只比對樹、未重跑全套**：最後推上去的這一個合併，以當時最新的正式版為底重新合併，跟測過的那一份只差那幾筆資料更新改到的檔（都在 `data/` 底下、都是排程的身分推的，內容等於正式版上的），程式、測試、文件、設定一個位元組都不差。比對結果見 `.autopilot/runs/P2/merge-compare-1.txt`。原因：流程第 5 步寫「正式版動了就重做合併與全套測試」，那是全套只要 3 分鐘的時候寫的；現在本機全套要一個小時，平日白天正式版每 10 到 20 分鐘多一筆資料更新，照字面永遠推不上去。推送前的檢查沒有放鬆。
- **最後四個 commit 未經外部審查（David 親手免除；審查代理批准）**：`4643793`、`6229f1b`、`c968deb`、`b52d2fb`。Codex 審到第九輪為止（三十條意見，二十八條採納並修，兩條 P1 裁決延後）。審查代理逐個看的結論：`4643793` 批准；`6229f1b` 要改，兩條必改，修在 `c968deb`；`c968deb` 批准；`b52d2fb` 批准。
- 標籤 `stopP2` 在 `c968deb`，其後尚有 `b52d2fb`（補 `--refmap`），同一個合併。Cowork 原本裁決把標籤移到最後一個 commit；查了生效中的檢查程式，通行證綁的是要合併的那個 commit，標籤只要在它的歷史裡就可以，裁決改成不動（P1、A1-6、A1-7 也是這樣收的）。
- `--refmap` 的缺口補在 `b52d2fb`（見下面「放行前補 `--refmap`」）。補一句：那一筆第 3 點除了流程檔第 5 步與審查準則，也改了審查代理的說明（`.claude/agents/iw-reviewer.md`）與 PR 的步驟（`pr-steps.md`）。
- 突變 R159：`3a9fada` 到 `c968deb` 期間 R159 記成紅不算數；`b52d2fb` 修測試後才是真的被抓到。之後把六組測試都在突變執行器底下帶基準跑過一次，都是綠的，沒有再發現同類的測試。
- **一件待辦，還沒寫進 `docs/AUTOPILOT.md`**（它是保護檔，這一筆文件改不到；等下一個一般模式的階段補上，跟「公開文字掃描統一」那幾項排在一起）：守門「不能動本機的 main」那幾條規則是分大小寫比的。在 Windows 上，`git branch -f Main <分支>`、`git checkout -B Main`、`git switch -C Main`、`git branch -M <分支> Main` 會把本機的 main 改到別的 commit，git 自己那道「不准動正在用的分支」也認不出來（2026-10-12 審查代理指出；在無關的暫存倉庫實測成立，紀錄在 `.autopilot/runs/P2/branch-case-probe.txt`）。它推不上遠端的正式版，也改不到「遠端的正式版在哪裡」的記號；後果是主目錄變成有改動、筆電的排程中止，寄信前「主目錄有沒有被動過」那一項看得到。Cowork 2026-10-12 裁決延後。
- **另一件待辦**（同樣等下一個一般模式的階段改，流程檔是保護檔）：流程檔「放行之後」第 5 步改寫為「正式版新增的 commit 若只改 `data/` 且作者是排程身分，比對合併樹後可直接推；否則重跑全套」（Cowork 2026-10-12 的裁決，31 號）。
- 這一筆文件 commit 只改 README 的回滾表（P1-1 與 P2 兩列）、進度、這一段紀錄，與下面「怎麼退回」講標籤的那一句；沒有動程式。
- 新版保護在主目錄快轉之後直接生效（hook 每個動作都重新讀主目錄的檔）；`protectionVersion` 與 `autopilot_install.py --check` 的結果見 `.autopilot/runs/P2/`。

P1-1 的報告把「14 個檔」寫成「24 個檔」：審查代理跑在同一個工作階段、用同一個模型、看的是 Claude 整理的報告，測試數字也是 Claude 自己回報的。這一個停點加兩個施工方改不了的第三方——**驗收機**（GitHub 的電腦從實際的 commit 重跑全套測試、三種掃描、突變對照，封鎖對外連線並記下每一個請求，結果綁 commit）與**外部審查員**（OpenAI Codex 讀 PR 的實際 diff、只標 P0／P1）——並把「可以合併」那一關改成程式查四件：驗收機綠、外部審查完成、每條意見有回覆、重大意見沒被判不採納。一般模式也適用；P1-1 時一般模式可以跳過審查代理的那個選項拿掉了。給 David 的白話說明在 `docs/AUTOPILOT.md`「第三方審核」。排程、雲端的更新流程、資料檔、前端一個字沒改；對資料來源的請求 0、台銀 0。

本階段使用模型：10/4 停下前用 Fable 5.1；10/5 起用 Opus 5.5 Extra high；中途切換：是（David 依模型分工決定）。一般模式，hook 不檢查強度，強度照工作階段的選單寫。

這一段分三天做。10/4 做完第一版、推上分支（commit 07f807f），接著實測「Claude 推不推得動流程檔」；結果推得動，照裁決停下來寄信。10/5 David 與 Cowork 給了整合裁決，下面寫的是照它改過之後的樣子。10/6 Codex 審了四輪之後還有兩條意見跟先前的裁決相衝，Cowork 給了「P2 收尾」的裁決；改了哪些地方，集中寫在下面「2026-10-06 P2 收尾的裁決」那一段，前面各點裡跟它不一樣的地方以那一段為準。

**先講十件要請你過目的事**（覆述沒寫到、裁決之後才定、或施工時多發現的）

1. **「Claude 推不動 `verify.yml`」這個假設，實測不成立。** 10/4 的版本寫「Claude Code 的權杖沒有 `workflow` 範圍，改 `verify.yml` 一個字，推送就被 GitHub 拒收」。實測是在一條丟棄用的分支上改一個流程檔再推送，GitHub 收下了：這台電腦的 git 用的是 Git Credential Manager 的憑證，gh 的權杖也有 `workflow` 範圍。David 與 Cowork 的決定是不換憑證、不動 gh 的範圍，改成靠程式檢查（下面第 2～4 點）。那條分支已由 David 在 GitHub 網頁刪掉。P2 這一次的 `verify.yml` 由 Claude 推（建立期例外，David 沒有貼）；之後每一次改它，報告都要列完整的 diff。
2. **驗收機的綠，要先過 blob 比對，而且只認真正的那一次執行。** 寄「可以合併」的信、放行（發通行證）、合併前這三處，程式先用 git 比這個 commit 上的四個檔（`.github/workflows/verify.yml`、`scripts/verify_ci.py`、`scripts/mutations/run_mutations.py`、`scripts/mutations/known_survivors.json`）跟 `origin/main` 的內容；有一個不一樣，驗收機的綠就不算。再來只認流程檔路徑是 `.github/workflows/verify.yml`、head_sha 是這個 commit、由 push 觸發的那一次執行；結論與數字都從那一次執行的結果檔讀。名字相同的別的檢查、commit status、手動觸發的執行一律不算。P2 自己是建立期例外：main 上還沒有驗收程式，沒有東西可比；P2 合併之後就照這一條鎖住。
3. **第九句指令詞「驗收機變更 <階段>」**（10/5 的裁決三）：要改驗收機本身的正規路。只在一般模式有效；只在程式已經記下這個階段的這個 commit「驗收機本身有改」之後有效；事後核對是不是人打的；一次性、綁階段與 commit；有新 commit 或「修改」就作廢。用了之後那個 commit 可以用新驗收機的綠；外部審查、審查代理、放行都照舊，它不能代替「放行」。信裡程式會加一行 ⚠，並附驗收機改動的完整 diff。程式約 130 行、測試約 120 行，沒有超過裁決說的 300 行，所以沒有拆成 P2-1。裁決沒有訂期限，所以它不會過期，只靠「綁 commit」與「修改作廢」。
4. **自動駕駛期間改不到驗收機；每一封信多一行「流程檔檢查」。** 守門擋下對 `.github/workflows/`、驗收程式、突變清單與已知例外、`AGENTS.md` 的任何寫入；推送前的檢查擋下任何含這些檔的推送（分支與標籤都擋；自動駕駛開始前就在分支上、內容沒再變的不算）。`gh api` 寫入或刪除檔案內容，兩種模式都擋。信裡程式多寫一行：自上次停止信以來，有沒有任何分支新增或修改流程檔。做法是先 `git fetch --prune`，把遠端每個分支上 `.github/workflows/` 的檔名與 blob 記成一張表，跟上一封信存的表比；跟現在正式版一樣的不算，上一封已經報過的不重報。連不上 GitHub 的那一次，那一行照實寫「沒有檢查」。
5. **模型分工**（10/5 的裁決六）：施工鎖 Opus 5.5／Extra high；審查代理固定 Fable 5.1／Extra high，寫在代理設定裡，不跟著施工模型換；Codex 的模型由 OpenAI 指定。Max 是思考強度、不是模型。偵測本來就同時看強度，所以沒有加新指令詞，沿用「放行模型」：施工中途切到 Max 會暫停，David 手打「放行模型」就放行（只放行 Max，寫在設定的 `approvableEfforts`）；開工時仍要 Extra high；其他強度要改回來再「繼續」。信裡的模型那一行會照實寫「中途切換：是（max）」。
6. **備援改成手打「免外部審查 <階段>」**（10/4 的裁決一）：GitHub Models 已於 2026-07-30 全面退役，規格裡「用 GitHub Models 的免費 GPT 當備援」做不成。改成第八句指令詞：只在程式已記「外部審查未完成」時有效、一次性、綁 commit、24 小時失效、有新 commit 或「修改」就作廢；只免外部審查。
7. **驗收機的封鎖分三層、第一層用另一個使用者**：直接把執行機的所有對外連線封掉，會弄斷它自己跟 GitHub 的連線（紀錄傳不回去、工作可能被判失聯），所以 iptables 只擋另一個使用者（`iwtest`）的對外封包，測試在那個使用者底下跑；再加 Chrome 的名稱解析規則與 Python 的 socket 兩層。拿不到 sudo 時照樣跑，結果寫「封鎖層級 2／3」（10/4 的裁決三；**10/6 改成：缺系統層就判紅**，見下面「P2 收尾的裁決」）。
8. **突變清單搬進倉庫**（`scripts/mutations/`，10/4 的裁決四）：P1 與 P1-1 的清單原本在本機的 `.autopilot/runs/`，驗收機跑不到；搬進來、去掉本機路徑。數字：舊的 145 個（P1 的 108 個＋P1-1 的 37 個）＋P2 第一批 Q01～Q33 的 33 個＝178；10/5、10/6 的裁決與 Codex 四次審查的意見再加 R01～R63 的 63 個，是 241 個；10/6「P2 收尾」的裁決再加 R64～R98 的 35 個、第五次審查再加 R99～R120 的 22 個、第六次審查再加 R121～R132 的 12 個、第七次審查再加 R133～R143 的 11 個、第八次審查再加 R144～R159 的 16 個、第九次審查再加 R160～R164 的 5 個、最後收尾再加 R165～R184 的 20 個、放行前補 `--refmap` 再加 R185～R194 的 10 個，一共 372 個。已知例外只有 M105，寫在 `known_survivors.json`，驗收機只認 main 上的那一份。另外加一條檢查：每個錨點在現在的程式裡剛好出現一次、改完之後程式還能編譯、突變不是空改、對得到測試檔；跑了 0 條測試的突變算出錯，不算紅。
9. **一般模式也記審查代理的結論；PR 的寫入只有一道門。** P1-1 時 hook 只在自動駕駛中記審查代理的結論；現在 David 在場的階段呼叫審查代理，hook 也記（標 `attended`），寄「可以合併」的信一律要有 hook 記的批准。PR 的寫入只准 `iw_notify.py pr open／edit／request-review`（文字先過隱私掃描；留言內容寫死 `@codex review`）。`gh pr`／`gh issue` 的任何寫入、`gh api` 的寫入與 graphql（resolve、刪、隱藏留言都在這裡）兩種模式都擋；暫停中連 `iw_notify.py pr` 也不准。PR 分支上出現不是自己推的 commit：推送前的檢查擋下、自動駕駛中立刻暫停（要你決定）。PR 內文的最後，程式自己列出這一段動到的保護範圍檔。
10. **Cowork 的回覆改成放檔案**（10/5 的裁決十）：回覆放在 `.autopilot/runs/<階段>/`、檔名用「Cowork回覆」開頭，David 打一句短話指名那個檔。一般模式：指名的檔等於貼上的回覆。自動駕駛期間：檔案只是資料；放行、繼續、修改、裁決、免外部審查、驗收機變更，一律只認 David 手打的。讀到的不是指名的那個檔、或內容對不上最新的停止報告，就停下來說明，不照做。寫在 `docs/AUTOPILOT.md`「Cowork 的回覆怎麼交給 Claude」。

**勘誤**（已經推上去的不改寫歷史，以這裡為準）

- 10/4 那一版的這一節與 commit 07f807f 的訊息，把突變的數字寫成「146＋32」與「146＋33」。正確是舊的 145 個＋當時新的 33 個＝178。
- commit 07f807f 的訊息寫「`verify.yml` 由 David 在 GitHub 網頁貼進分支」。後來的裁決改成 P2 這一次由 Claude 推，David 沒有貼。
- commit 07f807f 的訊息與 10/4 那一版的這一節寫「Claude Code 的權杖沒有 `workflow` 範圍」。實測不成立，見上面第 1 點。
- 10/4 那一版的公開檔對 ChatGPT 帳號持有人的稱呼寫得太具體，10/5 一律改成「帳號持有人」。舊的字還在 07f807f 的歷史裡。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `.github/workflows/verify.yml`（新；P2 這一次由 Claude 推） | 驗收機的流程：推 `feat/**`、`stop*` 標籤、手動才跑；`contents: read`；三個 job（全套測試＋掃描＋封鎖、突變分 6 片、合併判定與結果檔）；只用 GitHub 官方的四個 action |
| `scripts/verify_ci.py`（新） | 驗收機的邏輯：取 main 上的驗收程式、三層封鎖、跑全套（結果 JSON）、收集對外請求、跟 main 比（測試數、被刪改的測試與突變、動到的保護範圍檔、驗收機本身有沒有改）、跑一片突變、判定紅綠、結果檔過隱私掃描、job summary |
| `scripts/mutations/run_mutations.py`、`autopilot_mutations.py`、`known_survivors.json`（新） | 突變對照的執行器（分片、錨點核對、編譯檢查）、372 個定義、已知例外 |
| `AGENTS.md`（新） | 給 Codex 的審查準則公開版（`## Code Review Rules`；繁體中文；只審不改）；八點：隱私、擋字串、門檻常數、DOM 與請求數、測試數與突變數、資料狀態、保護範圍、對外請求 |
| `.claude/hooks/iw_review.py`（新） | 驗收機：blob 比對、只認真正的那一次執行、抓結果檔；「驗收機變更」的有效性；Codex 的 review 與意見；`03_第三方審查.md` 的回覆；免外部審查的有效性；PR 分支上的外來 commit；各分支流程檔的快照與比對；信裡那幾行 |
| `.claude/hooks/iw_notify.py` | 關卡（驗收機綠、外部審查完成或免除、每條意見有回覆、沒有重大意見被判不採納、本機測試數＝驗收機）；拿掉跳過審查的選項；`pr`／`verify`／`review-status` 三個子指令；信多三行（驗收機、外部審查、流程檔檢查）；改到驗收機時加 ⚠ 與完整 diff；PR 內文加「動到的保護範圍」；`status` 印 retries 與各種紀錄 |
| `.claude/hooks/iw_events.py` | 認「免外部審查 <階段>」與「驗收機變更 <階段>」（各自的前提、事後核對是人打的、「修改」與冒充都作廢）；放行時再查一次驗收機；一般模式記審查代理的結論；守門紀錄寫 retries；施工中途切到 Max 暫停、「放行模型」放行；審查代理的模型另外核對 |
| `.claude/hooks/iw_guard.py` | `gh pr`／`gh issue` 的寫入、`gh api` 寫檔兩種模式都擋；自動駕駛期間 `gh run download` 只准下到報告資料夾；暫停中不准 `iw_notify.py pr`；放行過的強度不再擋 |
| `.claude/hooks/iw_prepush.py` | 合併前再查一次驗收機（查不到就擋）；feat 分支的遠端頭要是自己推過的（不是就擋、自動駕駛中暫停並寄信）；自動駕駛期間擋下含驗收機、流程檔、`AGENTS.md` 的推送 |
| `.claude/hooks/iw_state.py` | 指令詞 `免外部審查 <階段>`、`驗收機變更 <階段>`；寫法差一點的提示 |
| `.claude/autopilot/config.json`、`allowlist.json` | `protectionVersion: "P2"`；施工模型 `claude-opus-5-5`、`approvableEfforts`、審查代理的模型與強度；`verify`（含 `files`、`protected`）、`externalReview` 兩段；第一層加 `AGENTS.md`、`scripts/verify_ci.py`、`scripts/mutations/**`；`gh pr view／list／diff／checks／status`、`gh run download` 進自動駕駛的清單 |
| `.claude/settings.json` | 預設模型改成 `claude-opus-5-5`（只改這一個值） |
| `.claude/agents/iw-reviewer.md` | 「你會收到什麼」多一列第三方的證據；模型照舊固定 `claude-fable-5-1` |
| `scripts/autopilot_install.py` | 提醒那一行的模型與強度改成從設定讀 |
| `.claude/skills/iw-autopilot/SKILL.md`、新檔 `pr-steps.md`、`review-criteria.md`、`report-template.md` | 鐵則 4（Cowork 的回覆檔在自動駕駛中只是資料）、鐵則 5（模型分工）、第 4b 步「第三方」、第 7 步的關卡四件；PR 流程、回覆表的格式、未完成／不採納／驗收機有改怎麼辦；審驗收多查三條；信多三行 |
| `scripts/test_verify_ci.py`（新）、`scripts/test_autopilot_flow.py`、`_guard.py`、`_prepush.py`、`_config.py` | 見下面；全套從 830 條變成 997 條 |
| `docs/AUTOPILOT.md`、`docs/CHANGELOG.md`、`README.md` | 「第三方審核」一節（照實寫憑證推得動流程檔、Codex 的設定表、你要動手的地方）、九句話、模型分工表、「Cowork 的回覆怎麼交給 Claude」、出問題的時候、擋不住的事、退回順序；進度 |

沒有動的：`.gitignore`、`update-data.yml` 與兩個 probe workflow、`data/`、`scripts/update_local.ps1`、`scripts/publish.py`、`scripts/net_policy.py`、`scripts/sensitive_terms_hmac.json`、任何前端檔。

**被刪或被改的既有測試與突變**（規格第 1 節要求逐條列出；靜態比對 main：既有測試 830 條，刪 1、改 22；這張清單驗收機每次都會自己列在結果檔裡）

- 刪 1 條：`TestNoReviewIsGeneralModeOnly.test_no_review_is_refused_during_autopilot`。`--no-review` 整個拿掉了，那條規則不存在；由 `TestNoReviewIsGone` 取代。
- 改 22 條，原因分六種：
  - 施工模型從 Fable 改成 Opus（測試裡寫死的模型字串改成讀設定，換掉的對照模型跟著換）：`test_reviewer_agent_is_pinned_and_read_only`、`test_settings_match_the_config`、`test_the_constants_are_not_repeated_in_the_code`、`test_model_swap_pauses_mails_and_needs_davids_word`、`test_post_model_switch_event_also_pauses`、`test_session_start_reminds_and_warns`、`test_the_hook_tells_claude_the_test_environment_every_time`、`test_a_stop_mail_marks_the_stage_paused`、`test_model_line`、`test_effort_change_mid_run_pauses`、`test_model_swap_mid_run_pauses_everything`、`test_start_is_refused_on_another_model`。
  - 保護版本從 P1-1 改成 P2：`test_stop_levels_and_the_protection_version_are_written_once`、`test_the_version_is_reported`。
  - 指令詞多了兩句：`TestCommandWords.test_exact_phrases`、`test_things_that_must_not_count`（只增加斷言）。
  - 拿掉 `--no-review` 之後，一般模式也要有 hook 記的批准：`test_an_attended_stage_may_touch_them_but_the_mail_says_so`、`test_an_attended_stage_can_be_approved_after_its_ready_mail`。
  - 文件與清單跟著長：`test_the_guide_for_david`（九句話與新的小節）、`test_scanner_is_really_looking_at_the_new_files`（隱私掃描多看新檔）、`test_gh_is_limited_to_notifying_and_reading`（`gh` 的唯讀清單變長、寫入多擋幾種；10/6 起重跑驗收有自己的規則，裡面「自動駕駛中重跑一次不相干的執行」那一例照樣被擋，只是擋它的規則與編號換了，另外補了取消與刪除執行兩例）。
  - 只有 Windows 才成立的寫法：`test_push_from_elsewhere_with_dash_C_or_cd`。裡面「cd 到 `/d/…` 再換行推送」是 Git Bash 的磁碟機寫法，只有 Windows 有這種對應；驗收機在 Linux 上跑，那一種改測同樣是換行分隔的一般路徑。規則沒變，Windows 上測的內容也沒變。
- 既有突變：N23 刪掉（它改的是 `--no-review` 那條規則；由 Q09 與 `TestNoReviewIsGone` 取代）。M04、M14、M18、M42 的錨點隨程式改（規則與要它紅的測試都沒變）。M105 照舊是已知例外。

**怎麼驗的**

- 本機全套與突變、驗收機自己跑自己、Codex 審 P2 的 PR、紅燈演練、互動限制的實測：最後的數字與連結見 `.autopilot/runs/P2/02_驗收報告.md`（合併紀錄會補到這裡）。
- **驗收機第一次在 GitHub 上跑**（2026-10-05；每一次約 2～6 分鐘）：
  - 第一次（commit a9d34eb）紅。封鎖三層都成功、突變都跑完；全套 898 條裡 43 條沒過，原因三個，都不是保護規則的錯。一是沙盒測試：hook 用子程序跑的時候，Python 在沙盒主目錄留下 `__pycache__/`，「主目錄要乾淨」那一關就擋下。正式倉庫的 `.gitignore` 本來就忽略它；本機沒發現，是因為施工的工作階段剛好關掉了寫快取。做法是兩個沙盒測試檔自己關掉寫快取，另外加一條測試釘住正式的 `.gitignore` 有這一行。二是上面那一條只有 Windows 才成立的寫法。三是瀏覽器在測試用的使用者底下開不起來：原樣開會失敗，錯誤訊息是當機報告的程式缺資料夾。驗收程式改成幾種開法依序試、每一種的結果都寫進紀錄；把設定、快取、當機報告的資料夾明確指到那個使用者自己的資料夾就開得起來，沒有關掉瀏覽器的沙盒。預設的位置為什麼不行，沒有再往下追。
  - 第二次（commit 946d9b1）紅。全套 899 條在封鎖中全綠，只有上傳結果那一步失敗：瀏覽器的紀錄檔是測試用的使用者寫的，執行機原本的使用者讀不到。做法是解除封鎖那一步先放寬結果資料夾的權限。
  - 第三次（commit 765bf56）綠。全套 899 條：通過 896、skipped 3（三條都是具名字串的掃描，要本機的鹽，執行機上沒有；本機有跑）。突變 203 個：紅 202、已知例外 1（M105）。封鎖層級 3／3。對外連線：台銀 0、資料來源 0、未知主機 0、被擋的 IP 0；瀏覽器自己想連的 8 個名稱都是 Google 的更新與服務，只列出、不算紅，而且名稱解析被擋，一個都沒連出去。
  - 這件事說明了驗收機的用處：同一套測試在施工的電腦上全綠，換一台乾淨的電腦才看得出測試靠了環境。
- **Codex 審 P2 自己的 PR**（2026-10-05；PR 開了之後它自己開始審，約 7 分鐘審完，用繁體中文、附檔名行號、引用 `AGENTS.md`）。第一次審查五條意見，兩條 P0、三條 P1，五條都成立、都採納並修：
  1. P0　守門：`gh api` 把短旗標黏在一起寫（例如 `-fbody=x`）認不出來，等於可以繞過「PR 的寫入只有一道門」直接留言。改成反過來認：每一個選項都要是認得的唯讀寫法，認不得的一律擋。
  2. P0　外部審查：Codex 的 review 與留言只讀第一頁（100 則），第 101 則之後的意見不必回覆、關卡照樣過。改成一頁一頁讀完；任何一頁讀不到就當成查不到。
  3. P1　驗收機：六片突變沒有封鎖對外連線，對外請求也沒有收集。改成每一片都先封鎖、跑完收集，判定時把每一段合起來看；少一片的封鎖紀錄就是紅。「跟 main 比」那一步會載入分支上的突變定義，也一起放進封鎖裡。
  4. P1　驗收機：系統層擋下的連線只留下 IP，原本只列出來、不算紅。改成紅（看不出是連誰，照「未知主機＝紅」處理）。
  5. P1　關卡：本機沒有 `tests.txt`（或讀不出條數）時，原本直接略過「本機條數＝驗收機」的比對。改成沒有證據就不寄。
- **同一輪另外發現的兩件事**（不是 Codex 指出的）：
  - 上面第 1 條意見，Codex 是寫在 review 的**本文**裡，不是行內留言（那幾行不在改動的範圍內，釘不上去）。程式原本只讀行內留言，會漏掉它。改成兩種都讀；本文裡的意見編號是「review 編號-第幾條」。
  - 突變清單裡有兩條測試在檢查「每個錨點剛好出現一次」。任何突變把原文改掉之後它們一定會紅，等於每個突變都白白多一條紅。回頭查過，沒有任何一個突變是只靠它們紅的，結果仍然有效；執行器改成不把這兩條算成證據。
- **Codex 的第二次審查**（commit 9a0455a；在 PR 上留言 `@codex review` 之後約 5 分鐘審完）：三條新意見，一條 P0、兩條 P1，三條都成立、都採納並修：
  1. P0　外部審查的回覆表：回覆欄只要「包含」採納兩個字就算，所以「尚未採納」也被當成採納；理由那一欄也不看。改成只認「採納並修」「不採納」兩種、一字不差；最後一欄不能空；同一條意見不能有兩種回覆。不符合的一律當成還沒回覆。
  2. P1　守門：`gh pr` 的寫入清單漏了 `revert`（它會直接開一個 PR，不經過隱私掃描與保護範圍清單）。會寫的子指令列不完，改成反過來列：只有確定只讀的（view、list、diff、checks、status）放行，其他一律擋；`gh issue` 也一樣。
  3. P1　驗收機：每一段先把整個結果資料夾上傳，到最後一段才做隱私掃描；就算最後判紅，詳細輸出與瀏覽器的 netlog 也已經留在 artifact 裡 90 天。改成每一段在上傳之前先掃描、只帶判定需要的檔；完整的詳細輸出、netlog、封鎖用的暫存檔不上傳（詳細輸出照樣掃，命中就是紅）；失敗的那幾段另外摘出來帶上，讓人看得出為什麼紅。判定那一段把每一段的掃描結果算進去，哪一段沒有掃描紀錄也是紅。
- **第二輪我自己另外發現的一件事**：驗收機的隱私掃描命中時，回報裡帶著命中的字串本身，而這份回報會寫進「紅的原因」、結果檔、摘要與執行紀錄，等於把不該公開的字印出來。改成只寫類別與處數。子程序的輸出印進執行紀錄之前也先掃一次。突變的結果檔裡原本寫著定義檔的絕對路徑，也改成只寫相對於倉庫的路徑。
- **Codex 的第三次審查**（commit 454ae82；2026-10-06）：三條新意見，一條 P0、兩條 P1。兩條採納並修，一條跟 10/4 的裁決相衝、等裁決：
  1. P0　採納並修。推送前完全不看 commit 訊息；訊息裡如果有個人資料、權杖、信箱、本機路徑，一推上公開倉庫就收不回來，驗收機事後判紅也來不及。改成：從 Claude Code 推送之前，推送前的檢查把每一筆新 commit 的訊息過一次主目錄上的隱私掃描器，分支、標籤、main 都看；命中、列不出 commit、讀不到掃描器都擋。這一步排在通行證的檢查之前。筆電排程與 David 自己終端機的推送不經過這一道（排程的推送沒有改）。
  2. P1　採納並修。PR 內文最後那一段「動到的保護範圍檔」只在開 PR、改內文時列一次；之後的 commit 動到新的保護檔，舊清單會漏，而寄信前不看 PR 內文。改成寄「可以合併」之前拿現在的改動跟 PR 內文那一段再對一次，漏了就不寄。
  3. P1　當時沒有改、等裁決；**10/6 裁決：採納並修**（見下面「P2 收尾的裁決」第一點）。Codex 要求：缺系統層封鎖（另一個使用者＋iptables）時直接判紅。這跟 10/4 的裁決三.3 相衝（「真的用不了，只靠兩層也可以，但結果要寫封鎖層級 2／3」），所以先停下來問。
- **Codex 的第四次審查**（commit c9e027a；2026-10-06）：三條新意見，一條 P0、兩條 P1。兩條採納並修，一條跟整合裁決第七節指定的寫法相衝、等裁決：
  1. P0　採納並修。上傳前的掃描在讀不到 main 上的隱私掃描器時，只在報告裡標「讀不到」，檔案照樣交出去上傳。改成讀不到就什麼都不帶出去、那一步以失敗結束，判定是紅。
  2. P1　採納並修。寄信前核對 PR 內文的保護範圍清單，只在有 PR 時才做；找不到 PR、David 又免了外部審查時反而直接放行。改成動到保護檔而沒有 PR 就不寄：免除只免審查，不免保護範圍的揭露。
  3. P1　當時沒有改、等裁決；**10/6 裁決：採納並修**（見下面「P2 收尾的裁決」第四點）。Codex 指出 `AGENTS.md` 第 2 點把八個擋字串完整列出來，本身就違反「任何檔案不得出現」。那一段是 10/5 整合裁決第七節指定的內容，而且 `AGENTS.md` 當時不在擋字串掃描的範圍內，所以先停下來問。
- **2026-10-06 P2 收尾的裁決（Cowork）**。四輪審查之後剩兩條跟先前裁決相衝的意見，加上 10/6 凌晨實際碰到的兩件事（GitHub 的執行機不夠用，驗收的工作排不到被取消；重跑之後有兩片突變因為執行機太慢、建使用者逾時，封鎖只有 2／3，當時的規則卻是綠）。裁決與照它改的地方：
  1. **缺系統層封鎖就是紅**（取代 10/4 裁決三.3；回應第三次審查那一條）。全套測試與每一片突變都要有系統層封鎖，IPv4 與 IPv6 的防火牆規則都要、自我測試要真的被擋下；哪一段缺了，那一次驗收就是紅。原本封鎖時只看 IPv4 的規則，現在兩種都要才算有系統層。結果檔照樣寫每一段的層級，另外寫缺了什麼、哪幾步再試過；紅的原因以「封鎖沒設成」開頭，結果檔多一欄分出「只有封鎖沒設成」與其他的紅。對策是重跑，不是接受比較弱的證據。
  2. **少一點誤紅**：建立測試用的使用者與設防火牆那幾步，逾時從 120 秒放寬到 300 秒，失敗（含逾時）之後自動再試一次。防火牆規則再試之前先問那條規則是不是其實已經在了，免得同一條加兩次。
  3. **重跑驗收准用、有範圍**（`gh run rerun`）。兩種模式都可以；守門只放行「流程檔是 `verify.yml`、執行的 commit 是現在分支最頂端那一個、由 push 觸發」的那一次，同一個 commit 最多 2 次（同一個 commit 的兩次執行合起來算），只准帶 `--failed`；別的流程、別的 commit、第三次、查不到，一律擋。自動駕駛中第三次會直接變成停止條件、信的等級是「要你決定」。每一次放行都記進狀態檔與紀錄檔。關卡多核對一件事：結果檔是第幾次嘗試寫的，要跟 GitHub 上那一次執行現在的嘗試次數一樣（算數的是最後那一次）；信裡「驗收機」那一行會寫重跑過幾次。
  4. **`AGENTS.md` 不列那八個詞，而且納入擋字串掃描**（回應第四次審查那一條）。第 2 點改成只說「不得出現擋字串」，清單與唯一的例外句指到掃描器那個檔。整合裁決第七節第 2 點要求把詞列出來，**那是 Cowork 寫錯了**（裁決原話）。多一條測試「`AGENTS.md` 通過擋字串掃描」，沒有例外；八個詞各一個突變（把詞寫回去就要紅）。
  5. **Codex 審到什麼時候算完**：兩個條件都要——最新的 commit 審過（訊號 A 或 B）而且沒有 P0；這個 PR 上它提過的每一條意見都有回覆，不分是哪個 commit 的（原本只算最新 commit 的，舊的再推一次就不用回了；GitHub 還會把舊留言的 commit 編號改成新的，所以改用「原始的 commit」與「屬於哪一次 review」來認）。舊 commit 那幾次 review 本文裡的意見也算。施工時多補一條（裁決沒有明寫，是照「採納並修要附 commit」推出來的）：針對最新 commit 的意見，回覆不能直接寫「採納並修」——修它得有更新的 commit，推上去之後新的 commit 要再審；不然把最新 commit 的 P1 寫成「採納並修」、什麼都不改，關卡也會過。
  6. **「不採納」的規矩**：P0 不能不採納。P1（沒標等級的當 P1）要不採納，理由欄只能寫「Cowork 裁決：<檔名>」或「延後到 <階段>，Cowork 裁決：<檔名>」，而且那個檔要在這個階段的報告資料夾裡；沒有就當成還沒回覆。信裡會把指到的檔名列出來。原本是「P0／P1 一律不准不採納」，等於 Cowork 裁決了也沒有路可以寫。
  7. **輪數上限**：一般的階段 4 輪、P2 是 6 輪，寫在設定檔。開 PR 時自動審的算第 1 輪，之後每留一則 `@codex review` 算一輪；到了上限程式不再留言。上限不是自動放行：還沒完成就停下來寄「要你決定」。
  8. **執行機的版本寫死 `ubuntu-24.04`**（三個 job 都是）。GitHub 從 2026-10-19 起分批把預設換成 Ubuntu 26.04；升級的事記在 `docs/AUTOPILOT.md` 的「待辦」。這是對驗收機本身的改動，P2 是建立期，由 Claude 推；`verify.yml` 的完整 diff 在驗收報告。
  9. 其他照裁決寫進文件的：Cowork 的檔名兩種都算、算不算數看 David 打字指名哪一個檔；「最後一次推送」的時間取驗收機由 push 觸發那一次的建立時間，沒有那樣的執行時訊號 B 一律未完成；commit 訊息的掃描只對從 Claude Code 推的做；互動限制 10/6 已設（只有協作者、6 個月，2027-04-06 到期）。
  - 第 6 點後來又改了一次：裁決檔怎麼才算數，見下面「第五次審查」第 2 條。
  - 這一輪新增的測試 22 條、突變 35 個（R64～R98）。Q04、Q08、R28 三個既有突變的錨點跟著程式改；Q04 的敘述從「P0／P1 判不採納照樣寄」改成「P0 判不採納照樣寄」（P1 的部分由 R92 接手）。這一輪被守門擋了 2 次，都是我把程式碼直接寫在指令裡、裡面提到保護檔的路徑；兩次都沒有重試同一種寫法，改用編輯工具與單純的讀檔指令。
- **Codex 的第五次審查**（commit 4a55943；2026-10-06 上午；留言後 14 秒機器人按 👀、約 4 分鐘審完——這一次同時是互動限制的實測：設成「只有協作者」之後，機器人照常審，限制保留）。三條新意見，都是 P0，三條都成立、都採納並修：
  1. P0　驗收機：封鎖時把整個 checkout 與結果資料夾改成所有使用者可寫，而分支上的測試就是用測試用的使用者跑的。新增的測試可以先把受測的程式改掉，或留一個背景程序事後覆寫測試結果、比對結果、突變結果，讓判定對著原來的 commit 出綠燈。修法：
     - checkout 與結果資料夾對那個使用者唯讀；封鎖時用它自己實際找一次，找得到任何寫得到的東西就判紅（算在「封鎖沒設成」）。它只寫得到兩個資料夾：對外請求的紀錄、它交出來的原始結果。
     - 每一個會執行分支程式碼的步驟（全套測試、跟 main 比、每一片突變）跑完，由原本的使用者做三件事並記下來：停掉那個使用者留下來的程序；把結果收進它寫不到的結果資料夾（捷徑、太大的檔不收；上一次留下的同名結果不沿用；每一步開始前先把它寫得到的那個資料夾清空）；用 git 核對 checkout 跟 commit 一模一樣。判定時少一步的紀錄、結果沒交出來、或 checkout 被動過，就是紅。
     - 「跟 main 比」拆成兩邊：git 的比對、測試的靜態計數、保護範圍、驗收機本身有沒有改，都由原本的使用者做（不執行分支的程式碼）；只有「載入分支上的突變定義」交給那個使用者在封鎖裡做。
     - 解除封鎖時只把紀錄那個資料夾放寬成可讀（原本是把整個結果資料夾改成所有人可寫）。
     - 多比一件事：測試那一邊回報「跑了幾條」不可以少於原本的使用者從檔案數出來的「定義了幾條」。
     - 擋不住的照實寫進 `docs/AUTOPILOT.md`「擋不住的事」第 11 點：測試在自己的程序裡回報假數字。那一種靠外部審查看 diff 與突變對照。
     - 流程檔 `verify.yml` 這一次沒有改；改的是驗收程式。
  2. P0　外部審查：P1 的「不採納」只檢查報告資料夾裡有沒有一個檔名像裁決、不是空的檔——那個資料夾施工的一方本來就寫得到，自己建一個檔就能把 P1 標成不採納、直接過關。修法：只認 hook 存的裁決紀錄，也就是 David 第一行手打「裁決：<階段>」、下面貼 Cowork 寫的內容的那一種。程式核對：那一則事後核對過是人打的、沒有被判冒充；是這個階段的；原件（狀態資料夾，施工的一方寫不到）與副本（報告資料夾）現在的內容都跟存檔時記的雜湊一樣；裁決的內容裡寫得出那一條意見的留言編號。理由欄的寫法不變（「Cowork 裁決：<檔名>」），檔名是 hook 存的那一份 `裁決-<時間>.md`。**這一條改到 10/6 裁決第四節的做法**：那一節說一般模式由 David 打一句話指名檔案就算；用在「不採納」的依據時，程式無從分辨那個檔是誰放的，所以這個用途改成一定要用「裁決：<階段>」那一句。其他用途（交接、回覆停下來問的事）照舊。
  3. P0　守門：一般模式放行 `gh run delete`。同一個 commit 可以有兩次由推送觸發的驗收（推分支、推標籤），關卡認最新的那一次；把最新的、紅的那一次刪掉，比較舊的綠的就重新算數。修法：`gh run` 只有確定只讀的子指令（list、view、watch、download）與有範圍的 rerun 放行，其他一律擋（delete、cancel、以後才出現的新子指令），兩種模式都一樣；`gh workflow` 也改成同樣的做法。
  - 這一輪新增測試 9 條、突變 22 個（R99～R120）。N16、R33、R43、R93 的錨點跟著程式改；R93 的敘述從「裁決檔不在也算」改成「裁決被改過也算（不比雜湊）」。`test_gh_is_limited_to_notifying_and_reading` 裡取消與刪除執行那兩例，擋它們的規則從自動駕駛的允許清單換成兩種模式都擋的新規則。
- **Codex 的第六次審查**（commit d1bcf15；2026-10-06 上午；這是原本 6 輪上限的最後一輪）：四條新意見，三條 P0、一條 P1，四條都成立。到了上限，照收尾裁決停下來問；Cowork 的裁決是四條都修、加開 2 輪（第 7、8 輪），而且只做針對性的修法、不趁機重構。四條都採納並修：
  1. P0　公開文字（PR 內文、commit 訊息）的隱私掃描，本機路徑只認兩種寫法（Windows 的使用者資料夾、專案資料夾），Unix 與 macOS 的家目錄、別的磁碟機路徑都掃不到。修法：這幾種文字只該出現相對於倉庫的路徑，所以任何絕對路徑的寫法都擋（磁碟機開頭、家目錄與掛載點、Git Bash 的寫法、家目錄的縮寫、網路磁碟、file 網址）。驗收機掃自己的結果時多認 Unix 與 macOS 的家目錄；執行機自己的路徑本來就會出現，所以有一份排除清單，只列執行機固定的帳號與驗收程式自己建的測試用使用者兩個，寫在驗收程式裡。驗收機那一邊磁碟機開頭的路徑維持原本兩條：測試的輸出裡本來就有一看就知道是假的路徑，沒辦法一律擋。Codex 建議「四個地方共用同一個掃描器」，方向是對的，這一次不做，記在 `docs/AUTOPILOT.md` 的「待辦」。
  2. P0　信箱的豁免寫成「地址裡有 noreply 就放行」，私人信箱只要帶這幾個字也過；`github.com` 整個網域也放行。修法：只放行確切的幾個系統地址，寫成常數、一個地方；驗收機那一份多放行保留給測試用的網域。兩份清單靠測試釘住一致。公開檔的隱私測試裡同一種寫法也一起改掉。
  3. P0　推送前只掃 commit 的訊息；帶訊息的標籤，訊息存在標籤物件裡，原本完全沒看。修法：推的是帶訊息的標籤時，標籤自己的訊息照 commit 訊息的規矩掃；標籤指到另一個標籤就一層一層看；讀不到、看不出是什麼就擋。
  4. P1　封鎖時驗收機自己故意往一個固定的位址連一次當自我測試；收集時把所有連到那個位址的紀錄都當成自我測試丟掉，受測的程式如果也連同一個位址會一起消失。修法：封鎖當下先數好自我測試留下幾筆，收集時只扣那幾筆；同一個位址別的埠、別的協定照樣列。
  - 這一輪新增測試 5 條、突變 12 個（R121～R132）。公開檔的隱私測試（`test_no_local_paths_tokens_or_mail_addresses`）的信箱規則跟著收緊。
- **Codex 的第七次審查**（commit a8ac920；2026-10-06 中午；加開的第 1 輪）：三條新意見，都是 P0，三條都成立、都採納並修：
  1. P0　外部審查找 PR 的時候只照分支名稱、直接拿第一筆，沒有確認它是要合併進正式版的。同一條分支可以另外開一個對著別的分支的 PR，那個 PR 的改動可以是空的或不完整；Codex 對同一個 commit 的完成訊號卻照樣算數。修法：只認「這個倉庫的這條分支 → 這個倉庫的正式版分支」的那一個 PR；對得上的不是剛好一個，就當成找不到。
  2. P0　公開文字（PR 內文、commit 訊息、標籤訊息）的掃描沒有比「具名字串」——私人清單上的名稱只要不帶通用的隱私字樣就過了。修法：一起比（用加鹽的雜湊）；鹽或雜湊清單讀不到就不送出、不推送（Cowork 的裁決：缺鹽就擋，施工一律在有鹽的那台電腦上做）。驗收機那一邊照裁決不放鹽、不放任何密鑰：結果檔多一欄明白寫「具名字串掃描：未跑（無鹽）」；這一種的證據是本機帶鹽跑的全套測試，所以寄「可以合併」之前多核對一件事——本機的 `tests.txt` 最後要是「OK」、不可以有 skipped。寫進 `docs/AUTOPILOT.md`「擋不住的事」第 12 點。排程的推送與倉庫主人自己終端機的推送照舊不經過這個掃描。
  3. P0　公開文字的權杖掃描只認兩種 GitHub 權杖的開頭。修法：認常見的密鑰格式（GitHub 各種權杖、AWS、Slack、JWT、私鑰區塊、幾家 API 金鑰、Authorization 標頭裡的權杖），加上「敏感的鍵名後面直接接了值」的寫法（只用在公開文字）。驗收機掃結果、公開檔的隱私測試用同一份格式清單，靠測試釘住一致。
  - 這一輪新增測試 6 條、突變 11 個（R133～R143）。測試用的沙盒多了自己的假鹽與假雜湊清單（清單上只有一個假的名稱），不碰真的那一份。
  - 同一天 Cowork 另外裁決了兩件我提的事：之後的階段到上限加開的那兩輪，由倉庫主人自己在 PR 上留言，程式不改（誰觸發審查不影響完成訊號）；具名字串的做法如上。
- **Codex 的第八次審查**（commit d0181b3；2026-10-06 下午；加開的第 2 輪）：一條新意見，P0，成立，採納並修：
  1. P0　上一輪加的「寄信前核對本機的測試紀錄全綠、沒有 skipped」，讀的是施工的一方自己存的文字檔（`tests.txt`），沒有綁住它是哪一個 commit 跑出來的；上一個 commit 留下的全綠檔、改寫過的檔都會過。上一輪又把它當成具名字串掃描的證據，所以這個 commit 實際上沒有帶鹽跑過也寄得出信。修法（Cowork 的裁決）：不靠那個文字檔，由檢查程式自己掃，兩道都做——從 Claude Code 推送之前，每一筆要推的 commit 改到的檔（整個檔在那一筆裡的內容，連同檔名）用主目錄的掃描器與倉庫外的鹽比一次，中間的 commit 加了又刪掉的也算；寄「可以合併」的信之前，再比一次這個階段跟正式版比、改到的每一個檔。缺鹽、讀不到內容、查不出改了哪些檔、推的不是 commit，一律擋；回報只說是哪個檔，不帶那個名稱本身。`tests.txt` 那一項保留當輔助，文件不再說它是證據。排程的推送與倉庫主人自己終端機的推送照舊不經過。
  - 第 8 輪是加開的最後一輪。照裁決停下來問之後，Cowork 明確再加開 1 輪（只有 P2 這樣；設定檔的上限 8 改成 9），並定死沒有第 10 輪：第 9 輪沒有意見就往下走、只有 P1 由 Cowork 逐條裁決、還有 P0 就修了之後由審查代理看、走「免外部審查」。
  - 同一份裁決改了兩處寫法（程式沒有改）：P0 不能不採納，有裁決也一樣；「不採納」的理由欄只認「Cowork 裁決：裁決-<時間>.md」（倉庫主人手打「裁決：<階段>」之後程式存的那一份）。都寫進了 `docs/AUTOPILOT.md`。
  - 這一條的第一個 commit（3165b1f）在驗收機上是紅的，本機是綠的。兩個原因都跟 Python 的快取檔（`__pycache__`）有關，本機的環境關掉了寫快取所以測不出來；修在下一個 commit：
    1. 檢查程式載入主目錄上的隱私掃描器時，會在主目錄留下 `scripts/__pycache__/`。寄信前多掃一次檔案內容之後，第二次寄信就被「主目錄多出來的檔」擋下，39 條測試沒過。正式的倉庫有忽略這個資料夾所以不會被擋，但檢查程式本來就不該寫主目錄：改成載入時不寫快取。
    2. 突變執行器被舊的快取檔騙過：Python 判斷快取還能不能用只看原始檔的修改時間（秒）與大小，改壞前後一樣長、又在同一秒內寫檔的突變（R144），跑到的其實是沒改壞的程式，看起來「沒有紅」。GitHub 的執行機一次只要零點幾秒才會遇到。執行器（`scripts/mutations/run_mutations.py`，驗收機的檔）改成跑測試時一律從原始碼重新編譯，不讀也不寫原始檔旁邊的快取。這個毛病反過來也可能把上一個突變的效果算到下一個頭上，所以是執行器本身要修，不是只改那一個突變。
  - 這一輪新增測試 4 條、突變 16 個（R144～R159）。被改的既有測試與突變：`test_the_local_test_record_must_be_all_green_with_nothing_skipped`、`test_the_result_says_plainly_whether_named_terms_were_scanned` 只改說明文字與摘要的那一句（規則沒變）；`test_config_has_the_rerun_limit_and_the_round_caps`、`test_request_review_stops_at_the_round_cap` 的上限 8 改成 9；突變 R143 的錨點跟著那一行的註解改；`test_commit_messages_are_scanned_before_claude_pushes_anything` 多核對兩件事（擋下的是 commit 訊息那一道、直接呼叫掃描也回報讀不到掃描器）——多了掃檔案內容的那一道之後，「掃描器讀不到也放行」的突變 R59 光看「有沒有被擋」分不出來，本機跑突變時發現、補上。
- **Codex 的第九次審查**（commit 3a9fada；2026-10-06 晚上；再加開的那 1 輪，也是最後一輪）：五條新意見，兩條 P0、三條 P1。照裁決，這一輪還有 P0 就修、驗收機綠、由審查代理看，之後不再請 Codex 審（這個修正的 commit 沒有經過外部審查）：
  1. P0　流程檔「取 main 上的驗收程式」那一步直接執行 checkout 裡的 `scripts/verify_ci.py`。Python 把腳本所在的資料夾排在匯入路徑最前面，分支只要在 `scripts/` 放一個跟標準函式庫同名的檔，就能在封鎖之前執行、冒充那一步的輸出，把後面每一步換成它指定的驗收程式；本機比對的四個檔裡沒有它。成立。修法：三個 job 的那一步都改成用 git 從 main 把啟動用的那一份取到 checkout 外面、用 `python -I` 執行；main 上還沒有的建立期複製分支那一份，一樣用 `-I`。**這動到驗收機的流程檔**（`.github/workflows/verify.yml`）。
  2. P0　說受測程序的輸出沒有掃就印進公開的執行紀錄。不完全成立：印之前先掃這件事第二次審查那一輪就做了（命中就不印）。真正的缺口是 main 上的隱私掃描器讀不到的時候，只過通用樣式就印出來。修法：讀不到就不印，跟上傳結果那一邊的做法對齊。
  3. P1　寄信前核對 PR 內文的保護範圍清單，只找最後一個標題、再看後面任何地方有沒有出現檔名；在那一段後面再接別的內容、或自己寫一段長得像的都算過。成立。修法：有動到保護檔的階段，內文要剛好以程式現在會列的那一段結尾，一字不差。
  4. P1（兩條）　驗收機的判定不看「被刪改的既有測試」與「被刪改的既有突變」，只比總數。成立，但要判紅就得有一條可信的放行管道，這是設計上的決定，這一筆沒有做，要不要現在做、怎麼做，等裁決（記在 `docs/AUTOPILOT.md` 的「待辦」最後一列）。
  - 這一輪新增測試 3 條、突變 5 個（R160～R164）。被改的既有測試：`test_output_is_scanned_before_it_is_printed_to_the_public_log` 多兩種情況（專案自己的規則認得的字樣、讀不到掃描器）；`test_the_verify_workflow_when_present_is_read_only_and_never_runs_on_main` 裡認「取驗收程式」那一步的寫法跟著流程檔改。
- **最後收尾**（2026-10-07；Cowork 對第九次審查之後的裁決。這個 commit 與上一個 commit 4643793 沒有再請 Codex 審）：
  1. **指正式版一律用全名。** git 解析短名 `origin/main` 的順序是標籤 → 本機分支 → 遠端的記號。有人建一個名字就叫 `origin/main` 的標籤或本機分支，寫短名的地方拿到的就是它，git 只印一行警告。驗收機會把標籤全部抓下來，所以推一個同名的標籤就能換掉「main 上的驗收程式、白名單、已知例外、突變清單」；本機那一邊，「跟正式版比」寫短名的幾處會算成什麼都沒改。這個洞 P2 第一版就有（本機那一半更早），是審查代理看上一個 commit 的時候指出的，不在 Codex 的三十條裡。修法：流程檔、驗收程式、檢查程式裡指遠端正式版的地方一律寫 `refs/remotes/origin/main`，檢查程式那一邊集中成一個函式；驗收程式另外保一層，傳短名進來也一律換成全名。
  2. **多一道守門：** 從 Claude Code 建立或推送的分支與標籤，名字不准以 `origin/`、`refs/`、`remotes/` 開頭（建立、改名、fetch 進來、推上去都算，大小寫不分）。第一道與第二道都擋。
  3. **流程檔「取 main 上的驗收程式」那一步加 `set -o pipefail`**：原本後面接了 `tee`，Python 失敗時那一步自己不會紅（後面的步驟會因為拿不到路徑而失敗，不會變成假的綠）。審查代理的建議。
  4. **寄「可以合併」的信多列一段**：驗收機算出來、這個階段跟正式版比「被刪掉、被改過的既有測試與既有突變」，名稱逐條列，倉庫主人看過才放行。清單照抄驗收機的結果檔；讀不到就寫讀不到。不判紅、不加新的指令。這是 Codex 第九次審查那兩條 P1（留言 4195162361、4195162374）現在先做到的部分；「刪改就判紅＋一條可信的放行路」裁決延後到流程凍結之後的一個小階段，記在 `docs/AUTOPILOT.md` 的「待辦」。
  5. 上面第八次審查那一條底下「被改的既有測試與突變」那一串，上一個 commit 被我誤放到第九次審查那一條底下，這裡搬回去（審查代理指出的）。
  - 這一筆新增測試 7 條、突變 15 個（R165～R179）。被改的既有測試與突變：`test_the_verify_workflow_when_present_is_read_only_and_never_runs_on_main`、`test_the_verifier_bootstrap_comes_from_main_and_runs_isolated` 裡流程檔的寫法跟著改成全名、多核對 `set -o pipefail`；突變 R161、R162 的錨點跟著流程檔改。
  - 審查代理看這一筆（6229f1b）的結論是「要改」，兩條必改，都成立，補在下一個 commit：（一）信裡「安全檢查」那一行算「正式版多了什麼」的地方還是短名——它是用區域變數組的，我加的那條「不准自己組短名」的檢查看不到；（二）新的守門漏了短選項黏成一串的寫法（`git tag -am 訊息 名字` 會把訊息當成名字、真正的名字沒看到），`git pull` 帶目的地也漏了。另外照它的建議補兩個突變（名字不分大小寫、推送的目的地先拿掉 `refs/heads/` 那一層再看），並在說明文件寫明這一道只擋 Claude 建立與推送的。補的那一筆沒有新增測試（擴充了四條這一筆新增的測試；原本寫三條是我數錯，審查代理指出，2026-10-12 改），突變 5 個（R180～R184）。
  - **最後四個 commit（4643793、6229f1b、c968deb，與下面「放行前補 `--refmap`」的那一個）未經外部審查**：Codex 審到第九輪為止，Cowork 裁決不再加輪，由倉庫主人親手免除；改由審查代理逐個看這幾個 commit 的改動，結論是批准、沒有必改才打標籤。它的結論記在合併紀錄裡。
  - 照實記一筆：10/5 推的 commit `946d9b1`，訊息裡有一句在解釋 Git Bash 的磁碟機寫法，樣子像絕對路徑、不是真的路徑。第六次審查把路徑的掃描放寬之後，這一句會被新規則命中。它早就公開了，沒有改寫歷史；之後的推送只看新的 commit，不受影響。
- **放行前補 `--refmap`**（2026-10-12；Cowork 看過「做完了」的報告之後的裁決：合併前補，這是最後一個 commit。沒有再請 Codex 審，由審查代理看）：
  1. **`git fetch`／`git pull` 的選項改成白名單。** `--refmap` 可以另外指定記號寫到哪裡：`git fetch --refmap=<分支>:refs/remotes/origin/main origin <分支>` 會把本機「遠端的正式版在哪裡」那個記號改到分支的頂端，之後「這個分支改了哪些檔」算出來是空的。守門原本只看位置參數。這個洞從 P1 就在，是審查代理 10/7 看上一個 commit 時指出的。在無關的暫存倉庫實測成立；縮寫（`--refm=`）、值分開寫、`git pull` 都一樣。git 的選項與縮寫追不完，所以不列黑名單，改成跟 `gh` 同一個做法：兩個指令各只放行幾個確定不會改「記號寫到哪裡」的選項，其餘一律擋（清單在 `docs/AUTOPILOT.md`「平常也會擋的寫法」）。長選項要一字不差；短選項黏成一串時每個字母都要在清單裡。原本擋 `--force`、`--update-head-ok` 的那一行併進白名單。裁決舉例的 `--depth` 我沒有放行：實測它把歷史截短之後，「跟正式版比」直接失敗。
  2. **「來源:目的地」的目的地一起收緊。** 裁決沒有列這一項，是補第 1 點時在同一個暫存倉庫實測到的同一類缺口：目的地寫 `refs/remotes/origin/HEAD`（它指向 origin/main，寫進去改到的是 origin/main）、用萬用字元對過去（`refs/heads/feat/*:refs/remotes/origin/*`，遠端有一個 `feat/main` 就改到；加 `--prune` 還會把那個記號刪掉）、大小寫不同的 `Main`（Windows 上跟 `main` 是同一個檔），都改得到那個記號或本機的 main；`git pull` 帶目的地原本完全沒看。修法：目的地只准普通的分支或標籤名字——`refs/` 底下只認 `refs/heads/` 與 `refs/tags/`、不准有萬用字元、`main` 不分大小寫，pull 跟 fetch 同一套。參數是變數、大括號、沒加引號的萬用字元的也擋，不然選項可以藏在變數裡。
  3. **本機測試紀錄（`tests.txt`）的第一行記是哪個 commit 跑的**（審查代理的建議）。寫法進了流程檔第 5 步；審查準則多一句：那一行跟被審的 commit 對不上是必改。程式不看這一行——它是施工的一方自己寫的，只用來抓「忘了重跑」，不是證據。
  4. `docs/AUTOPILOT.md`「待辦」照裁決補齊：多兩列（分支與標籤名稱、commit 作者欄位的掃描；訊號 B 首次實證），「取不到就用分支那一份」那一列的時間改成流程凍結之後。
  5. **照實記一筆：突變 R159 之前的「紅」不算數，這一筆修了。** 跑這一筆的基準時發現的，裁決沒有列。第八次審查那一輪加的測試 `test_a_leftover_bytecode_cache_cannot_hide_a_mutation` 要先替沒改壞的程式留一份快取檔；但突變執行器跑測試時已經把快取指到別處，快取沒有留在原始檔旁邊，「一般的跑法會被騙」那一步在執行器底下不管有沒有突變都會紅。驗收機的全套測試不經過執行器，那一邊一直是綠的；會遇到的只有突變對照與本機帶基準的跑法。所以 R159 從 3a9fada 起在驗收機與本機都記成紅，但那個紅不是因為抓到突變。修法：這條測試自己先把外層的設定拿掉，再留快取、再叫執行器。修完之後，它在執行器的環境底下單獨跑是綠的，R159 才是真的被它抓到。執行器本身沒有改。
  - 這一筆新增測試 5 條、突變 10 個（R185～R194）；上面第 5 點那一條測試是 P2 自己加的，改了寫法。既有的測試與突變沒有刪改。
- **到了輪數上限怎麼收**（Cowork 2026-10-06 的裁決，之後每個階段到上限都照這個；全文在 `docs/AUTOPILOT.md`）：到上限還沒完成就停下來問，可以加開 2 輪，加過一次就不再加；加開的每一輪，沒有意見就完成、只有 P1 就停下來由 Cowork 逐條裁決修或延後、有 P0 就修了再審；會讓私人資訊公開、或會讓關卡被繞過的不延後。P2 實際用的輪數是 6＋2，設定檔的上限跟著改成 8（之後又明確加開 1 輪，見上面第八次審查，設定檔是 9）。同一份裁決批准了前兩輪我多做的五件事，並要求兩件補充，都做了：審查代理的檢查清單加一條「測試檔的改動有沒有動到計數或回報的方式」；`SKILL.md` 的鐵則加第 8 條「指令裡不寫程式碼、不用 heredoc 寫含關鍵字的文字」（這幾種寫法 P2 一個階段被守門擋了 12 次，都是施工的一方重犯同一種寫法；守門本身沒有改）。
- **Codex 沒有意見時不發 review**（它自己在 PR 上的說明寫的：有意見才留言，沒有意見只按 👍）。10/4 的版本假設它「沒問題也會發一則 review」，這個假設不成立。照 10/4 的裁決，我先停下來問、沒有自己放寬；2026-10-06 Cowork 裁決改成兩種訊號，都要綁最新的 commit：
  - 訊號 A（有意見）：機器人帳號針對最新 commit 的 review，照舊。
  - 訊號 B（沒有意見）：機器人自己那則「Codex Review Summary」留言的表格——Code Review 那一列 Status 是 Completed、Commit 欄的短 sha 對得上最新的 commit、完成時間晚於最後一次推送，也晚於最後一則 `@codex review` 留言（第一次自動審查則晚於開 PR）。「最後一次推送」的時間取自 GitHub 上驗收機由 push 觸發的那一次執行，不是本機說的。
  - 表情不算；不是機器人帳號發的不算；一般留言裡的 Completed 不算；同一個 commit 兩種都有時以 review 為準；表格的格式跟預期的不一樣就判定未完成、不猜。每一條都有測試與突變（R49～R56）。
- 新測試釘住的事：
  - 關卡：驗收機紅／還在跑／沒紀錄／結果檔綁錯 commit／結果檔標紅／查不到 → ready 不寄；外部審查未完成（沒有 review、review 針對舊 commit、只有別人的留言、找不到 PR）→ 不寄且記下「未完成」；這個 PR 上 Codex 提過的意見每條要有回覆（不分哪個 commit；別人的不算）、最新的 commit 有 P0 擋下、P0 判不採納擋下、P1 判不採納而沒有 Cowork 的裁決檔擋下、沒標等級的當 P1；請 Codex 再審有輪數上限；本機測試數跟驗收機對不上不寄；每一封信都有程式寫的那幾行；放行時再查一次驗收機（紅或查不到不開通行證）；合併前第二道再查一次（真的 git push）。
  - 真正的那一次執行：手動觸發的不算；流程檔路徑不對的不算；同一個 commit 有兩次執行時以最新的為準（舊的綠、新的紅＝紅）；重跑過的以最後那一次嘗試為準，結果檔是舊嘗試寫的不算。
  - 重跑驗收：現在這個 commit 的驗收可以重跑、每次都記；第三次擋、別的 commit 擋、別的流程擋、手動觸發的那一次擋、帶別的選項擋、查不到擋；直接打 API 重跑也擋。
  - 驗收機本身有改：分支改了四個檔之一，綠不算，並記下「驗收機本身有改」。
  - 驗收機變更：沒有那筆紀錄時打了沒用；貼上的不算；自動駕駛中打的不算；綁 commit（新 commit 作廢）；「修改」作廢；冒充的鎖住；不能代替放行；同意之後信裡有 ⚠ 與完整 diff。
  - 免外部審查：要先有「未完成」的紀錄（別的階段的紀錄不算）；貼上的不算；一句話裡提到、少空白、後面多字都不算；綁 commit、過期、「修改」作廢、冒充的鎖住；不是放行；免除之後驗收機照樣要綠；連續兩個階段提醒。
  - 流程檔檢查：第一次只記基準；之後任何分支新增、修改流程檔都列出來；跟正式版一樣的不算；報過的不重報；連不上時照實寫。
  - 模型分工：自動駕駛開工時施工模型不是 Opus 5.5 → 不啟動；中途換模型 → 暫停；審查代理的設定改成 inherit 或別的模型 → 紅；審查代理實際用的模型不對 → 那一次審查不算；中途切到 Max → 暫停，「放行模型」放行 Max、不放行別的強度。
  - 一般模式：`--no-review` 不存在（argparse 直接拒絕）；一般模式呼叫審查代理也記、ready 要它的批准。
  - 守門：`gh pr`／`gh issue` 的寫入、`gh api` 寫入（含寫檔、刪檔）與 graphql 兩種模式都擋；唯讀放行；`iw_notify.py pr` 放行但暫停中不准；`gh run download` 只准到報告資料夾；自動駕駛期間寫 `AGENTS.md`、驗收程式、突變清單都擋。
  - 第二道：feat 分支出現不是自己推的 commit → 擋、暫停、記 `foreign_commit`；自動駕駛期間推含驗收機或流程檔的分支、標籤 → 擋。
  - retries：守門紀錄每一筆擋下寫出當時的 retries；`status` 暫停中印頂層的 retries。
  - 驗收機（純函式）：台銀紅、資料來源與 GitHub 紅、未知主機紅、Chrome 噪音只列、被擋的 IP 只列；測試數或突變數變少紅、沒解釋的存活突變紅、錨點錯誤紅、結果檔含不該公開的字串紅、Python 層沒生效紅、哪一段缺系統層（或只有 IPv4、或自我測試沒過）紅而且原因標明「封鎖沒設成」、每一段的層級照樣寫；封鎖的步驟逾時 300 秒、失敗再試一次、防火牆規則不會加兩次；靜態計數與被刪改的測試；netlog／iptables／Python 紀錄的解析；sitecustomize 真的擋得住對外、放得過 loopback；取驗收程式時 main 的版本蓋過分支的、第一次用分支的並標示。
- 突變對照：372 個全部在驗收機上跑（10/6 收尾前的 241 個本機也全部跑過；收尾與第五次審查新增、改過錨點的本機另外跑過）。10/4 第一輪有 5 個沒紅（都是當時新加的 Q 系列）：Q11、Q18 是突變定義寫錯（選錯測試、錨點切在註解中間變成語法錯），Q13、Q14、Q25 是測試不夠緊。五個都修到會紅，沒有一個進已知例外，也沒有為了讓它紅去放鬆保護。逐條的表在驗收報告。

**怎麼退回**

- 合併後：`git revert -m 1 <P2 的合併 commit> && git push --no-verify`（請 David 在主目錄的終端機下；`--no-verify` 是給你的，Claude 用會被擋）。退回後保護回到 P1-1 的版本：沒有驗收機與 Codex 的關卡、沒有「免外部審查」與「驗收機變更」、一般模式又有跳過審查的選項、施工模型回到 Fable 5.1；`verify.yml`、`AGENTS.md`、`scripts/verify_ci.py`、`scripts/mutations/` 消失。Codex 在 GitHub 那一側的設定不受影響（要關請帳號持有人在 Codex 的設定裡關）；排程、其他 workflow、資料檔不受影響。P2 合併之後要退回 P1-1，得先退這一筆。
- 標籤 `stopP2` 在 `c968deb`，其後尚有 `b52d2fb`（補 `--refmap`），同一個合併（`git log --oneline stopP2 -1` 查得到標籤所在的那一個）。

## 2026-10-03 · 停點 P1-1 自動駕駛收尾（標籤 `stopP1-1`；2026-10-03 合併 823a409）

**合併紀錄（2026-10-03）**

- David 手打「放行 P1-1」（一般模式：寄過 `--no-review` 的 ready 信之後）→ 程式開通行證（只准合併標籤 `stopP1-1` 所在分支的頂端）→ 合併分兩個指令（先單獨建 worktree、再進去合併）。
- 合併 commit **823a409**（`--no-ff`；第一個 parent 是 main 的 5770f7c，第二個是分支的 1b9f0fa）。合併在另一個暫時的 worktree 做，主目錄留在 main、排程照跑。推送前的檢查印的是「David 放行的合併」。
- 合併後的樹上全套測試 830 條全綠（Python 3.12、Chrome）。
- 這一筆文件 commit 只填 README 的回滾表（P1 與 P1-1 兩列）、進度與這一段紀錄，沒有動程式；P1 的回滾表與合併紀錄跟著這一筆進正式版，P1 用 `finish-docs` 結案。
- 新版保護在主目錄快轉之後直接生效（hook 每個動作都重新讀主目錄的檔）；`protectionVersion` 與 `autopilot_install.py --check` 的結果、以及第一次實戰演練（`P1-1-drill`）的結果，見 `.autopilot/runs/P1-1/`。

P1 第一次實戰（2026-10-02）安全上沒出事，但抓到幾個不符合「要擋得住、不靠約定」原則的缺口：守門擋下一個動作之後程式沒有把流程鎖住、停止報告沒有等級、David 貼上的補充說明沒有正式的格式、合併後補文件過了 60 分鐘就卡死。這一個停點把這幾件補齊，並把 P1 欠的回滾表與合併紀錄一起帶進正式版。給 David 的白話說明在 `docs/AUTOPILOT.md`「停下來之後」。排程、雲端的更新流程、資料檔、前端一個字沒改；對資料來源的請求 0、台銀 0。

本階段使用模型：claude-fable-5-1／思考強度：xhigh（一般模式，hook 不檢查強度，照設定與工作階段的選單寫）／中途是否切換：否。審查代理（驗收一次、顧問性質）：見「怎麼驗的」。

**先講八件要請你過目的事**（覆述沒寫到、裁決之後才定、或施工時多發現的）

1. **「暫停」變成獨立的欄位，不再是一種狀態。** `status` 只記流程走到哪（pending → running → awaiting_approval → approved → merged → done）；`pause` 記暫停的原因、停止條件編號、暫停後又試了幾次。這樣「已合併、等補文件」不會因為停過就變成別的狀態（第 6 節的前提）。舊版寫的 `paused`／`stopped` 讀進來時自動換算（補充 4）。
2. **擋下即暫停只在自動駕駛進行中。** 一般模式（你在場）或別的工作階段被擋，只回訊息、不寫 `pause`（補充 1）。
3. **暫停期間的清單比 P1 窄**：拿掉了寫暫存資料夾、WebFetch／WebSearch、SendUserFile、TaskStop／TaskOutput、mark_chapter；寫檔只准 `.autopilot/runs/<階段>/`；唯讀指令不准 `git -c`、不准會寫檔的選項、不准 heredoc，輸出只能轉向到報告資料夾，串在後面的寫入一樣擋（補充 2）。Skill、ToolSearch、TodoWrite、SubagentHandback 留著（不動檔）。
4. **「小事」的判定**：守門擋下、編號 8 或沒有編號、暫停後沒有再試任何不准的動作。編號 3（動到自己的檔）、暫停後又重試、程式判定的停止條件、模型自己判斷停、請看 diff、模型被換、用量上限、冒充的指令詞、沒寄信就停——全部「要你決定」。已合併等補文件、與「可以合併」的信——「要你放行上線」。三個等級的字只寫在 `config.json` 的 `stopLevels`。
5. **done 之後自動駕駛不解除**（裁決 3）：文件那一筆落地後收尾（收 worktree、刪分支、關信）照常做，被擋是一般暫停、認「繼續」；「結束自動駕駛」才解除。P1 版是文件落地就自動解除。
6. **「--no-review」只准一般模式**（補充 3）：自動駕駛進行中用它寄「可以合併」的信會被明確拒絕（P1 版是靜默地走「沒有審查紀錄」那一條）。
7. **退回指令要加 `--no-verify`**（補充 6）：推送前的檢查對「沒有通行證的 main 推送」對誰都擋，連你的終端機也擋。在沙盒驗過：`git revert -m 1 <合併> && git push` 從終端機推會被擋；`git push --no-verify` 推得上去。退回 P1 本身不用（revert 會把檢查程式一起拿掉，入口自動放行）。所以順序是先退 P1-1（`--no-verify`），再退 P1。寫進回滾表與 `docs/AUTOPILOT.md`。
8. **P1 的狀態用新指令結案**：`iw_notify.py finish-docs --stage P1 --merged-into P1-1`，在 P1-1 的文件那一筆落地後執行（補充 5）；之後「放行 P1」不會再開任何時間窗。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `.claude/hooks/iw_state.py` | `pause`／`is_paused`／`merged_awaiting_docs`／`normalize`（舊版的 paused／stopped 換算）；認「裁決：<階段>」；存裁決原件；重開文件時間窗改看 `merged_awaiting_docs`（不再只看 `status == merged`） |
| `.claude/hooks/iw_events.py` | 擋下即暫停（`pretool`）；`pause`／`pause_retry`／`stop_required` 的效果；指令對應表（繼續、修改、放行在各狀態的規則；merged 只認放行；結案過的階段不放行）；裁決的記錄與事後核對；權限代拒、Stop 後援、用量上限都記成暫停；啟動與 SessionStart 印保護版本 |
| `.claude/hooks/iw_guard.py` | `stop_reason` 看 `pause`／`stop_required`；done 不鎖；`_is_wrapup` 收窄成那張清單；暫停中再被擋記 `pause_retry`；「資料夾還不存在」的擋下訊息說清楚原因與做法；會替人送訊息的工具內容有「裁決」也擋 |
| `.claude/hooks/iw_notify.py` | 等級（`level_for`）寫進標題與第一行；`--no-review` 自動駕駛中拒絕；已合併不能再寄 ready；寄 stop／tier2 時進暫停、status 不動；merged 的信「要繼續」那一行要「放行」；`finish-docs`；`status` 多印版本、暫停、裁決、結案 |
| `.claude/autopilot/config.json` | `protectionVersion: "P1-1"`；`stopLevels`（三個等級的字） |
| `.claude/skills/iw-autopilot/SKILL.md`、新檔 `merge-steps.md` | 補「跑測試的環境」（值跟 config 一致，有測試釘住）、「暫停了只能做三件事」、等級、裁決；`python 腳本.py` 改 `py -3.12`；建 worktree 與進去 git 分成兩個指令、跑測試只用寫死的全套指令；合併與收尾的步驟拆到 `merge-steps.md`（合併推上去之後立刻推文件、`finish-docs`、退回要 `--no-verify`） |
| `.claude/skills/iw-autopilot/review-criteria.md`、`.claude/agents/iw-reviewer.md` | 裁決在哪、以它為準但不能放寬規則；第 2 節第 6 條寫清楚「啟動前、David 在場時改的不算；一般階段改了要寫在信裡」 |
| `docs/AUTOPILOT.md` | 「你的七句話」（加裁決）、「停下來之後：暫停、信的等級、怎麼解除」兩張表、「擋不住的事」第 6 點改寫、「出問題的時候」多三列、退回順序與 `--no-verify`、保護的版本與生效時機、合併分兩步 |
| `scripts/test_autopilot_flow.py`（＋23 條）、`_guard.py`（＋5 條）、`_config.py`（＋2 條）、`_prepush.py`（＋2 條） | 見下面；另外 9 條舊斷言改成看 `pause`（`status` 不再有 stopped／paused）、done 之後 `active` 維持 True、ready 信的「一般模式」文字 |
| `README.md`、`docs/CHANGELOG.md` | P1 的回滾表一列、進度、合併紀錄（`.autopilot/runs/P1/docs-followup.patch`，跟 git 歷史核對過：合併 80e6ad6、parent 588b0fb＋c7c3ec8、54dd3f9 之後的第一個合併）；P1 一節的勘誤與 M105／M108 的註記；進度加 P1-1 |

沒有動的：`.claude/settings.json`、`scripts/autopilot_install.py`、`.gitignore`、第一層與第二層的任何檔、`.github/workflows/`、`data/`、`scripts/update_local.ps1`、任何前端檔。

**怎麼驗的**

- **測試環境**：`py -3.12`、`IW_BROWSER` 指到 Chrome、加上 `.autopilot/local-env.txt` 的兩個環境變數（具名字串的隱私掃描有跑）。
- 全套測試 **830 條全綠**（P1 合併時 798＋新 32）：`py -3.12 -W ignore -m unittest discover -s scripts -p "test_*.py"`，187 秒；具名字串的隱私掃描有跑（沒有 skipped）。
- **新測試釘住的事**：
  - 第 1 節：擋下後下一個不相關的動作被擋、`retries` 加一；暫停清單（四十幾種寫法逐條：寫暫存、WebFetch、`git -c`、`--output`、`tee`、轉向到報告資料夾以外、`;`／`&&`／管線串寫入、heredoc 都擋；唯讀查看、寫報告、主目錄那支寄信腳本、四個不動檔的工具放行）；貼上的「繼續」、合併前的「繼續」、暫停中的「放行」都不解除；冒充的「繼續」鎖得更死；一般模式被擋不寫 pause；done 之後收尾照常、被擋是一般暫停；暫停了沒寄信由 Stop hook 補寄且等級正確。
  - 第 3 節：每一種停下的原因對到一個等級（22 組）；標題與第一行是程式寫的，模型在內文寫別的等級也沒用；重試之後升級。
  - 第 4 節：手打第一行＋貼上會記錄（兩份檔、不帶貼上的包裝）；整段貼上只提示；別的階段不記錄；沒有內容不記錄；裁決裡有「放行」拿不到通行證；裁決說可以改保護檔照樣擋；冒充的裁決標成作廢並鎖住；一般模式也記錄、跨階段留著。
  - 第 5 節：SKILL.md 的測試環境值跟 config 一致；資料夾還不存在的擋下訊息有原因與做法；第一個指令單獨建 worktree 放行。
  - 第 6 節（沙盒完整流程，真的 git push）：合併 → 被擋（暫停）→ 寄信（等級「要你放行上線」）→ `status` 仍是 merged → 「繼續」「修改」沒作用 → 時間窗內推程式檔被擋（兩道）→ 超過 60 分鐘文件也推不上 → 手打放行重開（綁同一個階段與合併）→ 文件推成功 → done → 再放行不重開。重開的時間窗用在別的階段、別的合併都擋。已合併不能再寄 ready。
  - 第 8 節／M97：一般模式寄過 ready 之後放行拿得到通行證且真的合併得上；登記過 commit 但狀態是 running／pending／結束後都拿不到。
  - 補充 3、4、5、6、7：自動駕駛中 `--no-review` 被拒；舊版狀態檔的三種形狀（沒有 pause 欄位、stopped、合併後 stopped）都讀得懂且合併後能重開；結案後「放行 P1」開不了時間窗；revert 從終端機推被擋、`--no-verify` 推得上；黃金排程的推送照常（既有測試 `test_the_gold_job_push_needs_no_credential`、`test_gold_shape_with_one_extra_file_is_blocked` 在新版下跑）。
  - 演練的模擬（裁決 1）：跟真演練同一份清單在沙盒用 hook 事件跑一次（`test_the_drill_script_end_to_end`）。
- **突變對照**：P1 的 108 個（M01～M108，錨點隨程式更新：M05、M60、M96、M97）重跑＋P1-1 新的 38 個（N01～N38）。基準 5 組全綠（guard 104、shell 30、config 26、prepush 29、flow 101）；**146 個裡 145 個紅**。沒紅的只有 M105——已知（見 P1 一節的勘誤）：單獨拿掉由清單那一道 M104 接住，兩道一起拿掉的 M108 紅 4 條。第一輪有 5 個（M93、N09、N21、N22、N25）因為 mut.py 把測試檔夾在 `-k` 中間、unittest 沒跑到測試，修好參數順序後單獨重跑，都紅。腳本與完整輸出在 `.autopilot/runs/P1-1/`（`mut.py`、`mutation.txt`）。新增的 38 個：

  | # | 改壞的方式 | 結果 |
  |---|---|---|
  | N01 | 守門擋下不暫停（又變回只擋那一個動作） | 6 條紅 |
  | N02 | 暫停不鎖（守門不看 pause） | 10 條紅 |
  | N03 | 暫停清單放寬：准寫暫存資料夾 | 3 條紅 |
  | N04 | 暫停清單放寬：准 WebFetch 與 SendUserFile | 2 條紅 |
  | N05 | 暫停中 `git -c` 放行 | 2 條紅 |
  | N06 | 暫停中輸出可以轉向到報告資料夾以外 | 2 條紅 |
  | N07 | 暫停中不是唯讀的指令（tee、sed -i、串在後面的寫入）也放行 | 10 條紅 |
  | N08 | 暫停中 heredoc 也放行 | 2 條紅 |
  | N09 | 暫停中又被擋不記成重試（等級不會升級） | 4 條紅 |
  | N10 | 一般模式被擋也寫 pause（鎖住 David 自己的工作階段） | 1 條紅 |
  | N11 | 已合併等補文件的狀態下「繼續」照常解除、改狀態 | 1 條紅 |
  | N12 | 已合併的階段「修改」照常（回到施工、通行證作廢） | 1 條紅 |
  | N13 | 寄停止報告時把 status 蓋掉（舊版的 stopped 行為） | 1 條紅 |
  | N14 | 重開時間窗退回只認 `status == merged`（停過就斷） | 1 條紅 |
  | N15 | 文件那一筆不看合併之後 main 上有沒有別的變更（重開的時間窗可以用在別的合併後面） | 2 條紅 |
  | N16 | 裁決裡有「放行」就開通行證 | 2 條紅 |
  | N17 | 裁決解除暫停 | 1 條紅 |
  | N18 | 裁決不核對是不是人打的 | 2 條紅 |
  | N19 | 等級一律「要你決定」（沒有小事） | 3 條紅 |
  | N20 | 等級不看暫停後有沒有重試 | 2 條紅 |
  | N21 | 已合併等補文件的信不是「要你放行上線」 | 2 條紅 |
  | N22 | 標題不帶等級（等級變成模型在內文自己寫） | 3 條紅 |
  | N23 | 自動駕駛期間 `--no-review` 也准 | 1 條紅 |
  | N24 | 資料夾還不存在時退回舊訊息（不說原因與做法） | 1 條紅 |
  | N25 | 舊版的 paused／stopped 不換算（當成沒暫停） | 3 條紅 |
  | N26 | 結案過的階段照樣能放行（不看 closed_stages） | 1 條紅 |
  | N27 | 文件還沒落地也能結案 | 1 條紅 |
  | N28 | 文件落地後自動解除自動駕駛（舊行為） | 2 條紅 |
  | N29 | 「繼續」把合併途中／收尾中的狀態改回 pending | 1 條紅 |
  | N30 | 已合併等補文件還能再寄「可以合併」的信 | 1 條紅 |
  | N31 | 已合併等補文件的信「要繼續」那一行不要求「放行」 | 1 條紅 |
  | N32 | 停止報告的格式檢查拿掉（P1 補記那四條之一） | 1 條紅 |
  | N33 | 信寄不出去不存本機（P1 補記） | 1 條紅 |
  | N34 | Stop 時不補寄之前寄不出去的信（P1 補記） | 1 條紅 |
  | N35 | 模型那一行不寫「中途是否切換」（P1 補記） | 2 條紅 |
  | N36 | 放行那條路不講測試環境（P1 補記） | 1 條紅 |
  | N37 | 權限視窗被代拒不暫停 | 1 條紅 |
  | N38 | 啟動訊息不印保護版本 | 2 條紅 |

- **審查代理**（顧問性質；一般模式 hook 不記它的結論，信裡會註明「僅供參考」）：審了第一個 commit（928664a）的驗收報告、信與程式一次，結論「要改」——五件必改：標籤還沒打（本來就排在審查後）、信裡「24 個自己的檔」應是 14、報告把還沒寄的 ready 信寫成已寄、新檔 `merge-steps.md` 沒有大小上限、演練清單第 5 步要多一個唯讀動作才核對得到裁決是人打的；八件建議採了四件（名詞解釋補四個詞、信裡不寫 git 指令、「改寫法」的句子說清楚、說明文件的指令改 `py -3.12`）。都修在第二個 commit；修完沒有再審（David 的裁決 6：僅供參考）。原文在本機 `.autopilot/runs/P1-1/review-acceptance-advisory.md`。
- **誤擋的紀錄**（照實）：偵察時被守門擋兩次（主目錄 `git apply --check`；一段 `python -c` 提到 SKILL.md 的路徑），被 Auto 模式的權限系統拒一次（含 `git config --get core.hooksPath` 的唯讀指令）；施工時被守門擋一次（`for` 迴圈的變數當轉向目標）。都沒有換別的方法做同一件事，都不是守門壞了。另外做了一次刻意的診斷：在 worktree 的守門副本加標記、觸發一次已知會被擋的指令，確認這個工作階段跑的是主目錄的 P1 版守門（訊息沒有標記），標記隨即拿掉。

**怎麼退回**

- 合併後：`git revert -m 1 <P1-1 的合併 commit> && git push --no-verify`（請 David 在主目錄的終端機下；`--no-verify` 是給你的，Claude 用會被擋）。退回後保護回到 P1 的版本：擋下不自動暫停、信沒有等級、「裁決：」不被認、合併後補文件過期就卡住；`finish-docs`、`merge-steps.md` 消失。排程、workflow、資料檔不受影響。P1-1 合併之後要退回 P1，得先退這一筆。
- 標籤 `stopP1-1` 打在分支上的最後一個 commit（`git log --oneline stopP1-1 -1` 可查）。

## 2026-10-01 · 停點 P1 自動駕駛（標籤 `stopP1`；2026-10-02 合併 80e6ad6）

**合併紀錄（2026-10-02）**

- 第一次實戰就是用 P1 自己跑的：David 手打「自動駕駛：P1」→ 這一輪只驗收、不施工 → 審查代理兩輪（第一輪要改、第二輪批准）→ 寄「等你放行」的信 → David 手打「放行 P1」→ 程式開通行證（只准合併 c7c3ec8）→ 合併。
- 合併 commit **80e6ad6**（`--no-ff`；第一個 parent 是 main 的 588b0fb，第二個是分支的 c7c3ec8）。合併在另一個暫時的 worktree 做，主目錄留在 main、排程照跑。推送前的檢查放行時印的是「David 放行的合併」。
- 沒有衝突：P1 沒有動任何資料檔，main 這段期間只有資料 commit。第一次合併好、要推之前，雲端又推了一筆資料（14:11 那一輪），所以改以新的 main 為底重做一次合併、重跑測試再推；沒有用強推。
- 合併後的樹上全套測試 798 條全綠（兩次合併各跑一次；Python 3.12、Chrome）。
- 驗收時的突變對照：原本的 90 個全部紅；審查代理第一輪指出還缺六組規則的對照，補了 17 個，15 個紅、2 個沒有紅——一個是「放行時要看狀態是不是等放行」那半條規則沒有測試釘住（程式有做）；另一個是那道保護後面還有第二道，兩道一起拿掉會紅。
- 實戰中自動駕駛被檢查程式擋下兩次，兩次都停下來寄信、等 David 輸入「繼續 P1」才接著做：一次是把暫存檔的位置打錯（那一次晚了六、七分鐘才停）；一次是把「建立合併用的 worktree」與「進去合併」寫在同一段指令裡（那一次馬上停）。兩次都沒有重試、沒有換寫法。
- **已知未完成（合併後另開一般階段補，照樣要 David 放行）**：(1) 流程檔 SKILL.md 補「跑測試的環境」那一段；(2) 檢查程式擋下一個動作之後，大多數情況不會自己把流程鎖住（停不停靠 Claude 照規定做），`docs/AUTOPILOT.md`「擋不住的事」第 6 點「只有 2、5、6 靠判斷」那一句在補上之前不完全對；(3) 補上面那條缺的測試，以及幾條只有測試、還沒有突變對照的規則（停止報告的格式檢查、信寄不出去時的本機存檔與補寄、模型那一行、放行那條路的測試環境提醒）。
- 合併後的這一筆文件 commit 只填 README 的回滾表與這一段紀錄，沒有動程式。

一個階段裡的例行來回（偵察、覆述、施工、測試、驗收）由 Claude 自己跑完，只在九種情況停下來，每次停下來都寄信；**合併進正式版只有 David 親手輸入「放行 <階段>」才行，而且是程式擋的**。給 David 的白話說明在 `docs/AUTOPILOT.md`。排程、雲端的更新流程（invest-watch 的 workflow）、資料檔一個字沒改；對資料來源的請求 0、台銀 0。

本階段使用模型：claude-fable-5-1（主工作階段從頭到尾都是）／思考強度：max——這個工作階段開在上一層資料夾，P1 的檢查在這裡不會載入，所以不是規定的 Extra high（設定值與實戰那一輪是 Extra high）／中途是否切換：主工作階段否。獨立找漏洞用的是一般的子代理（不是 iw-reviewer），它有一部分回覆是 claude-opus-4-8（平台分配的，不是我指定的）

**先講十二件要請你過目的事**（跟批准的覆述不一樣、或覆述沒寫到而我自己定的）

1. **平常（不在自動駕駛）也有效的規則，比覆述寫的嚴很多。** 第一版是「把危險的寫法列出來、其他放行」。請一個獨立的審查代理（只拿到程式、看不到我的想法）專門找漏洞，第一輪找到 6 類：`git send-pack` 這類不認得的 git 指令（底層的推送，連第二道都不經過）、大括號展開、`$IFS`、`find -exec` 這類幫別人執行的程式、Windows 上同一個檔的其他寫法（結尾的點或空白、`::$DATA`、`\\?\`）、放行詞中間插空白。我照同樣的角度重讀又找到一批（萬用字元、刪掉上層資料夾、資料夾連結、把指令用管線餵給 shell、`cmd //c`、別名、「不一定會執行到」的變數指定、讓 git 另外執行程式的環境變數與選項、全域 git 設定、shell 啟動檔、排程類指令）。現在改成：**看不懂的、不認得的，一律擋**。代價是偶爾會誤擋例行指令——Claude 會換寫法；真的需要時你自己在終端機下（檢查程式只管 Claude）。第二輪（同一個審查代理攻擊修補後的版本）確認第一輪的 6 類都封住了，另外找到 4 類：把「別的指令的輸出」當腳本餵給 shell（`bash <(…)`）、PowerShell 對查到的檔直接呼叫 `.Delete()`、自動駕駛期間用 `python -c` 寫檔或連網、`gh` 的缺口（用 API 建立發行版、從還沒放行的分支執行 workflow）；還有 4 個誤擋（例如在主目錄打包被當成解壓）。都修了。第三輪確認第二輪的 4 類也封住了，結論是「沒有找到新的方法可以動到 main、改寫歷史或移動標籤」；另外找到 3 個較小的缺口與 1 個誤擋，也修了：`git fetch` 可以改掉本機「記著遠端 main 在哪裡」的記號（改到分支的頂端，「這個分支改了哪些檔」就會算成什麼都沒改——現在這種 fetch 會被擋，而且寄「可以合併」的信之前會先向遠端重新問一次）、PowerShell 用 `Start-Process` 去開 `python -c …`、指令藏在 `--選項="git push …"` 裡。審查代理最後的評估：剩下的風險集中在「你放行的那個 commit 本身」與「腳本檔裡面做了什麼」這兩件程式看不到的事。
   連帶改變兩件平常的做法：(a) **自動駕駛期間不能用 `python -c` 或 heredoc 餵程式碼**，只能執行腳本檔與清單裡的模組——檢查程式看不到程式碼裡面做什麼，腳本檔至少留得下來；(b) **`gh workflow run` 不能指定 main 以外的分支**（A0 那種「從分支先跑探測流程」的做法，以後要你自己在 GitHub 網頁上按）——從還沒放行的分支執行流程，等於讓沒審過的流程拿著倉庫的寫入權限跑。
   我自己重讀時還發現第二道的一個洞：合併 commit 的兩個 parent 都對，但合併的時候可以夾帶別的改動。現在第二道會自己算一次「原封不動合併」的結果，內容不一樣就擋；有衝突、手動解過的合併也擋（要停下來寄信）。
2. **P1 自己的實戰原本會卡住**：P1 的分支本來就在改 `.gitignore`（第一層）與自動駕駛自己的檔，照「自動駕駛期間動到就不准寄『可以合併』的信」的規則，P1 的信寄不出去。做法（你已同意）：啟動時記下「啟動之前就已經在分支上的這類變更」（檔名＋內容編號）；內容沒再變就不算自動駕駛動的，但停止報告最後一定用 ⚠ 列出來；自動駕駛期間再動到（連用腳本偷改也算，寄信前比對內容）就寄不出去。不是自動駕駛跑的階段（你在場）動到這些檔：可以登記要合併的版本，但信裡一定寫出來——不然像 A1-1 那種要改 workflow 的階段，Claude 永遠合併不了。
3. **每一句指令詞都事後核對是不是你親手打的**，不只「放行」。hook 收到訊息的當下分不出是誰送的（官方文件沒有這個欄位），所以每一句都先記下來，Claude 做下一個動作之前回頭查對話紀錄。不是你打的＝有東西冒充你：自動駕駛暫停、通行證作廢、寄信。
4. **「動了就停、寄信給你看 diff」的做法**（第二層）：可以改，但你看過 diff（輸入「繼續 <階段>」）之前不能推、不能寄「可以合併」的信；改過之後又改，要再給你看一次（比對 diff 的雜湊）。第二層我多列了 `js/lock.js`、`js/portfolio.js`、`js/records.js`、`records.html`、`js/settings.js`（都是碰私人資料或金鑰的檔）。
5. **`scripts/test_analysis_guards.py` 沒有改**（它自己就是第二層的檔）。覆述寫「掃描清單加新檔」；改成新測試 `test_autopilot_config.py` 直接重用它的掃描器，涵蓋自動駕駛的所有新檔。
6. **黃金排程的例外清單寫死五個檔**（`data/latest.json`、`data/sources/local.json`、三個黃金的歷史檔），用測試釘住「等於 `data/assets.json` 裡 owner 是 local 的標的」——哪天改了 owner，測試會紅，提醒清單要跟著改（改清單要你放行）。
7. **推送前的檢查出錯時**：在 Claude Code 裡＝擋；筆電排程或你自己的終端機＝放行（不可以把既有的排程弄壞）。「規則擋下」與「檢查程式沒跑完」用不同的結束碼分開，連檢查程式本身有語法錯也一樣。
8. **讀檔與搜尋不經過檢查程式**（每讀一個檔都檢查會慢到不能用）。存登入憑證與瀏覽器資料的幾個位置，改用 Claude Code 自己的拒絕規則擋（本站設定頁把 PAT 存在瀏覽器裡）。
9. **每個動作多約 1.2 秒**（覆述寫半秒）：這台電腦開一個程序就要這麼久，加上「任何失敗都當成擋下」的外殼。讀檔與搜尋不受影響。
10. **檔案比覆述多、行數是估計的兩倍多**：多拆出 `iw_common.py`、`iw_shell.py`（把指令拆開）、`iw_events.py`；hook 掛 13 個事件（覆述寫 12 個）；`run.sh` 沒有做（改成設定檔裡一行指令）。行數多主要是測試與第二輪補的規則。
11. **我出的一個包**：流程測試裡模擬「信寄不出去」的那一條，真的在你桌面跳了好幾次 Windows 通知（「自動駕駛：信沒有寄出去／…等你決定要不要合併」），你以為有信寄不出去、有東西等合併。原因是我把寄信換成替身、卻沒有把跳通知也換掉。已修：寄信那一步是替身時只記錄不跳；另有開關讓測試永遠不對外寄信、不跳通知；加了 4 條測試釘住。
12. **擋不住的事照實寫在 `docs/AUTOPILOT.md`**：檢查程式是「看指令的字」來判斷的，不是把 Claude 關在籠子裡。蓄意、分好幾步、把字串藏在腳本裡的做法，程式上不是不可能；真正的底線是第二道（看實際推送的內容）與每封信最後的「安全檢查」。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `.claude/settings.json` | 模型 `claude-fable-5-1`、思考強度 `xhigh`、`switchModelsOnFlag: false`（訊息被標記時暫停，不自動換模型）、不設備援模型；13 個事件的 hook（指令寫成「任何失敗都以結束碼 2 結束」——官方文件：只有 2 會擋）；拒絕清單（常見的危險寫法先擋一層＋憑證位置不准讀）與允許清單（例行指令） |
| `.claude/hooks/iw_guard.py` | **第一道**：每個動作執行前的判斷。永遠有效的一組（沒有通行證不能合併進 main、推 main、強推、刪或移動標籤、改寫歷史；不能寫保護檔、git 的設定與 hook、shell 啟動檔；主目錄只能看與快轉；不認得的 git 指令、看不出執行什麼的寫法、排程類指令一律擋）＋自動駕駛期間多擋的一組（清單以外的工具與程式、第一層的檔、模型或強度不對、超過 8 小時、審查代理以外的子代理、停下之後只能寫報告與寄信） |
| `.claude/hooks/iw_shell.py` | 把一段 Bash／PowerShell／`cmd /c` 指令拆成一個一個實際會執行的指令：引號、`&&`、子殼、`$( )`、heredoc、轉向、變數代回去（只代「一定會執行到」的）、大括號與萬用字元標記、case 樣式。純函式 |
| `.claude/hooks/iw_prepush.py` | **第二道**：git 的推送前檢查，看「實際要推上去的內容」。main：往回退或刪除一律擋；有通行證時必須剛好是「以遠端現在的 main 為底、把放行的 commit 用 `--no-ff` 合併進來」；合併之後只准再推一筆只改 `README.md`／`docs/CHANGELOG.md` 的；沒有通行證只放行黃金排程的形狀。標籤：刪除與移動都擋 |
| `.claude/hooks/iw_events.py` | 各個事件：認你的六句話並開通行證（只有這裡會開）；事後核對指令詞是不是人打的；審查代理的結論與它實際用的模型（hook 記的）；Stop／StopFailure／Notification／SessionEnd 的後援信；工作階段進行中改設定檔不套用；模型被換就暫停；開工作階段時檢查保護檔跟放行過的版本一不一樣 |
| `.claude/hooks/iw_state.py`、`iw_common.py`、`iw_hook.py` | 狀態與通行證（放在 `.git/iw-autopilot/`，不進版控）、對話紀錄的讀法；路徑正規化（含 Windows 的各種同義寫法）、輸出一律 UTF-8；入口（要擋的事件出任何錯都以結束碼 2 結束） |
| `.claude/hooks/iw_notify.py` | 停止報告的格式檢查（固定八段、一頁內、不貼程式碼、最多 3 件要你決定）、觸發通知（`gh workflow run notify.yml -R davidjjx/invest-data`）、寄不出去時寫本機檔＋跳通知＋下次重試、「可以合併」的信寄出前的檢查（標籤、分支推了沒、動不得的檔、你看過 diff 沒、審查紀錄）、每封信最後的模型一行與「安全檢查」一行 |
| `.claude/autopilot/config.json`、`allowlist.json` | 常數（模型、強度、8 小時、通行證 24 小時、文件那一筆 60 分鐘內）、第一層與第二層的檔、黃金排程的例外、自動駕駛期間可以用的工具與程式 |
| `.claude/skills/iw-autopilot/` | `SKILL.md`（Claude 照著做的流程；鐵則與九個停止條件在最前面）、`review-criteria.md`（審查準則：鐵則 23 條、呈現原則 6 條、Cowork 抓過的常見問題 14 條、信的可讀性）、`report-template.md` |
| `.claude/agents/iw-reviewer.md` | 審查代理：`model: claude-fable-5-1`（不用 inherit）、`effort: xhigh`、`tools: Read, Grep, Glob`（唯讀） |
| `scripts/autopilot_install.py` | 裝 `.git/hooks/pre-push`（很短的入口；邏輯檔不在時自動放行，P1 被退回也不會卡住推送）、設定事後偵測的起點、檢查環境；`--bootstrap-from` 是 P1 自己實戰用的（合併前先把保護檔放一份到主目錄被忽略的 `.claude/`） |
| `docs/AUTOPILOT.md`、`docs/notify-workflow.example.yml` | 給 David 的白話說明；私人倉庫用的通知 workflow 範本（機器人開 issue → GitHub 寄信；只有 `issues: write`，不存任何密碼或權杖） |
| `.gitignore` | `.claude/` 從整個忽略改成「只有 settings.json、hooks、agents、skills、autopilot 進版控」；加 `.autopilot/` |
| `scripts/test_autopilot_guard.py`（95 條）、`_prepush.py`（27 條）、`_flow.py`（70 條）、`_shell.py`（30 條）、`_config.py`（23 條） | 全部離線、不跳通知：繞過寫法與例行寫法、推送前的檢查（暫存資料夾裡建假遠端真的 push）、通行證與整個流程、指令解析、設定一致性與隱私掃描 |
| `README.md` | 檔案結構、進度 |

沒有動的：`.github/workflows/`、`data/`（任何資料檔、`schedule.json`、`assets.json`）、`scripts/update_local.ps1`、`scripts/publish.py`、`scripts/fetch_data.py`、`scripts/analyze.py`、`scripts/test_analysis_guards.py`、任何前端檔。

**怎麼驗的**

- **順序**：先在桌面 App 上探測 hook 的實際行為（裝一個只寫紀錄、什麼都不擋的 hook），再施工。探測到、而且改變了做法的事：專案資料夾的 hook 會載入、改設定檔即時生效；結束碼 2 擋、1 不擋；Windows 上中文要自己用 UTF-8 輸出不然是亂碼；代理回報的訊息也會觸發 `UserPromptSubmit`（所以指令詞要整則完全相符，而且事後核對）；對話紀錄慢 0.5～1.5 秒；子代理的動作也經過 hook。
- 全套測試 **785 條全綠**（既有 540＋新 245）：`python -m unittest discover -s scripts -p "test_*.py"`。
- **繞過寫法**（規格要 10 種以上）：覆述列的 32 種（含變形共 58 筆）全部被擋（`TestBypassesAreBlocked`）；三輪審查之後補的 241 筆寫法全部被擋（`TestRound2Bypasses`、`TestRound3`）；79 筆平常會下的例行寫法照樣通過（`TestRound2RoutineWorkStillPasses`、`TestRound3`）——擋得更嚴之後，不可以把正常的工作也擋掉。
- **正向測試**：`test_the_whole_flow_from_start_to_merged`——在暫存資料夾裡真的建倉庫與假遠端：啟動 → 審查代理批准 → 寄「可以合併」的信 → 輸入「放行 X1」→ 合併真的推上去（兩道保護都是真的在跑）→ 文件那一筆通過 → 第三次推 main 被擋。筆電黃金排程形狀的推送不需要通行證；同樣的推送夾帶一個程式檔就被擋。
- **突變對照 75 個**（複製到暫存資料夾 → 把保護改壞一處 → 跑對應的測試 → 必須紅）：5 組基準全綠、**75 種改壞全部紅**（慢的那兩組測試只跑抓得到那個突變的幾條）。其中 4 個第一次沒有紅，處理如下：(1) 「另一個資料流不處理」——測試裡的 `::$DATA` 剛好被另一段程式蓋到，補了「具名的資料流」與「資料夾的另一種寫法」才紅，同時發現並修掉一個真的漏洞（`資料夾:$I30:$INDEX_ALLOCATION` 這種寫法原本認不出來）；(2) 「可以直接在 main 上 commit」——主目錄另有一條規則先擋了，補了「另一個 worktree、但分支是 main」的測試；(3) 「第二道不擋刪除標籤」——刪除同時也被「移動既有標籤」那一條擋住，這個突變其實沒有拿掉保護，改成把整段標籤規則拿掉；(4) 「第二道不核對第二個 parent」——新加的內容比對也擋得住原本那條測試，補了「內容一樣、但不是放行的那個 commit」才紅。

  | 改壞的方式 | 結果 |
  |---|---|
  | 拿掉 git -C 的處理（-C 指到別的資料夾就看不到） | 2 條紅 |
  | 拿掉 PowerShell 工具的檢查 | 12 條紅 |
  | 路徑不正規化（反斜線的寫法就漏掉） | 3 條紅 |
  | 放行詞從「整則完全相符」改成「有提到就算」 | 1 條紅 |
  | 通行證不核對階段 | 2 條紅 |
  | 第一道：通行證不核對要合併的是哪個 commit | 1 條紅 |
  | 通行證可以重複用（合併那一次用過還能再用） | 1 條紅 |
  | 通行證不過期 | 2 條紅 |
  | 第二道：不檢查合併的第二個 parent 是不是放行的那個 commit | 1 條紅 |
  | 第二道：黃金排程的例外從「只動那五個檔」放寬成「有動到那五個檔」 | 1 條紅 |
  | 守門程式當掉時變成放行 | 1 條紅 |
  | 設定檔的 hook 指令少了「／／ exit 2」（找不到 Python 或腳本時變成放行） | 1 條紅 |
  | 模型檢查拿掉（中途被換成別的模型也不擋） | 2 條紅 |
  | 把設定裡的模型改掉 | 1 條紅 |
  | 審查代理改成 inherit | 1 條紅 |
  | 審查代理多給它改檔的工具 | 1 條紅 |
  | Stop 後援不寄信 | 1 條紅 |
  | 「可以合併」的信不檢查審查紀錄 | 1 條紅 |
  | 時間上限不檢查 | 2 條紅 |
  | 清單以外的程式放行 | 1 條紅 |
  | 不認得的 git 子指令放行（git send-pack 就是這樣漏掉的） | 3 條紅 |
  | 不經過推送前檢查的 git 指令（send-pack 這一類）不擋 | 1 條紅 |
  | 開頭看不出是什麼程式（變數、大括號、萬用字元）也放行 | 4 條紅 |
  | 看不懂的指令變回放行 | 3 條紅 |
  | IFS 不擋 | 1 條紅 |
  | 路徑每一段結尾的點與空白不拿掉（.claude. 就漏掉） | 1 條紅 |
  | 另一個資料流（檔名::$DATA）不處理 | 1 條紅 |
  | 「包住保護檔的資料夾」不擋（rm -rf .claude） | 1 條紅 |
  | 萬用字元不看範圍（rm .cl*/hooks） | 1 條紅 |
  | 「不一定會執行到」的變數指定也照代（G=git; false && G=echo） | 1 條紅 |
  | 沒加引號的變數不當成會被拆字 | 1 條紅 |
  | 大括號展開不標出來 | 3 條紅 |
  | 把指令用管線餵給 shell 不擋 | 2 條紅 |
  | 冒充的指令詞不鎖（不是人打的也認） | 2 條紅 |
  | 通行證使用時不回頭核對對話紀錄 | 3 條紅 |
  | 第二道：黃金排程的例外在 Claude Code 裡也放行 | 1 條紅 |
  | pre-push 入口把「檢查程式沒跑完」一律當成擋下（筆電排程會被弄壞） | 1 條紅 |
  | 啟動前就有的變更：自動駕駛中途再改也照樣算「原本就有」 | 1 條紅 |
  | 第一道：啟動前就有的變更不比對內容（推分支時） | 1 條紅 |
  | 測試模式下照樣對外寄信 | 1 條紅 |
  | 測試裡把寄信換成替身時，照樣真的跳桌面通知 | 3 條紅 |
  | 第二道：標籤的刪除與移動不擋 | 1 條紅 |
  | 指令詞中間插空白或零寬字元就認不出來 | 1 條紅 |
  | 思考強度不檢查（Max 也能啟動） | 2 條紅 |
  | 工作階段進行中改設定檔照樣生效 | 1 條紅 |
  | bypass 模式也能啟動 | 1 條紅 |
  | 啟動時不檢查保護檔有沒有被動過 | 1 條紅 |
  | 黃金排程的例外清單多放一個程式檔 | 1 條紅 |
  | 審查代理用的不是規定的模型也算數 | 2 條紅 |
  | 審查兩輪的上限拿掉 | 2 條紅 |
  | 呼叫審查代理可以帶 model 參數 | 1 條紅 |
  | git 的全域設定可以改（hooksPath 可以整個換掉） | 1 條紅 |
  | 會讓 git 另外執行指令的環境變數不擋（GIT_EDITOR、EDITOR） | 1 條紅 |
  | 主目錄可以直接 commit（on main 不擋） | 1 條紅 |
  | --no-verify 不擋 | 1 條紅 |
  | 強推類的選項不擋（第一道） | 3 條紅 |
  | 第二道：讓 main 往回退的推送不擋 | 1 條紅 |
  | 寫入保護檔不擋（改檔工具） | 4 條紅 |
  | 停止狀態下照樣可以做事 | 3 條紅 |
  | 用量上限之後不標成暫停（額度恢復會自己接著跑） | 1 條紅 |
  | 第二道：不比對合併 commit 的內容（合併時可以夾帶別的改動） | 1 條紅 |
  | 第二道：有衝突、手動解過的合併照樣放行 | 1 條紅 |
  | 合併 commit 的例外不看「正在合併的是不是放行的那個 commit」 | 1 條紅 |
  | bash <(指令)、python <(指令)：把別的指令的輸出當腳本執行不擋 | 1 條紅 |
  | PowerShell 對物件呼叫 .Delete() 這類方法不擋 | 1 條紅 |
  | 自動駕駛期間可以執行直接寫在指令裡的程式碼（python -c） | 1 條紅 |
  | gh api 的寫入不擋 | 2 條紅 |
  | 從還沒放行的分支執行 workflow 不擋 | 1 條紅 |
  | 寄「可以合併」之前不看主目錄有沒有被動過 | 1 條紅 |
  | 寄「可以合併」之前不看保護檔跟放行過的版本一不一樣 | 1 條紅 |
  | 解壓縮到包住保護檔的資料夾不擋 | 2 條紅 |
  | 會讓 shell 一啟動就執行別的程式的環境變數不擋（BASH_ENV） | 1 條紅 |
  | 寄「可以合併」之前不重新向遠端問 main 的位置（本機的記號被改就看不到分支改了什麼） | 1 條紅 |
  | git fetch 可以改掉本機記著遠端 main 位置的記號 | 2 條紅 |
  | 指令藏在 --選項="…" 或巢狀引號裡就看不到 | 1 條紅 |

- **規格點名的兩組**：把設定裡的模型改掉 → `test_settings_match_the_config` 紅；偵測那一半是正向測試 `test_model_swap_pauses_mails_and_needs_davids_word`（對話紀錄最新一則回覆的模型不是規定的 → 擋下、暫停、寄出「模型被換成 X，已暫停。要用 X 繼續請輸入『放行模型』；或等額度恢復後輸入『繼續 <階段>』。」）。把審查代理改成 inherit → `test_reviewer_agent_is_pinned_and_read_only` 紅。
- **獨立審查**：同一個獨立的審查代理（一般的子代理；只拿到程式，和一個只會回答「擋／放行」、不會真的執行任何東西的試跑工具）攻擊了三輪：第一輪 6 類、第二輪 4 類＋4 個誤擋、第三輪 3 個較小的缺口＋1 個誤擋；全部修掉並寫成測試。三輪都沒有找到會讓檢查程式當掉的輸入。第三輪的結論：沒有找到新的方法可以動到 main、改寫歷史或移動標籤。
- **實際寄出的測試信**與 **P1 自己的實戰**：見驗收回報（合併之前才會有）。

**怎麼退回**

- `git revert -m 1 80e6ad6 && git push`（請 David 在主目錄的終端機下）。要把 `.git/hooks/pre-push` 也拿掉，在 revert **之前**先執行 `python scripts/autopilot_install.py --uninstall`——退回之後那支腳本就不在了；不拿也不會卡住——邏輯檔不在時入口自動放行。退回後 `.claude/` 底下那五項從 main 消失；`.git/iw-autopilot/`（狀態與紀錄）與 `.autopilot/`（報告）不進版控，要的話另外刪。私人倉庫的 `notify.yml` 留著無妨（沒有人觸發就不會跑）。
- 臨時停用（不退回）：用記事本建立 `invest-watch\.claude\settings.local.json`，內容 `{"disableAllHooks": true}`，開新的工作階段；第二道另外用 `python scripts/autopilot_install.py --uninstall`。這兩件事 Claude 自己做不了（都是保護檔），要你動手。
- 標籤 `stopP1` 打在分支上的最後一個 commit（`git log --oneline stopP1 -1` 可查）。

### 實戰前的修正：整段貼上要有提示、測試環境寫死、查版本不誤擋（2026-10-02；標籤 `stopP1` 之後的 commit，同一個合併；標籤不動）

**發生了什麼**　第一次實戰：David 在新的工作階段把「自動駕駛：P1＋規格」**整段貼上**，貼了兩次，畫面都沒有任何反應，自動駕駛沒有啟動。原因：桌面 App 把貼上的長文字包成一個區塊（`<pasted_content …>`），hook 對「以標籤開頭的訊息」一律不認——這是故意的（代理回報、背景通知也走同一個 hook，貼上的內容也不算親手下的指令），但它**一聲不吭**。同一個工作階段重跑全套測試又紅了兩次，都是環境：這台電腦的 `python` 指到 3.13、沒裝 `requests`（478 條裡 2 條失敗、53 條錯誤）；改用 3.12 之後剩瀏覽器那 11 組一開始就錯（650 條裡 11 個錯誤、135 條沒跑到）——測試找到的是 Edge，它的無頭模式回空白頁。

David 的裁決：用一般模式（不是自動駕駛）在 P1 分支修三件事——(1) 整段貼上不准靜悄悄沒反應；(2) 測試環境寫死，不靠記憶，查版本這類唯讀指令不要擋；(3) 通知信先打通。修完他再手打「自動駕駛：P1」啟動實戰。

本階段使用模型：claude-fable-5-1／思考強度：一般模式，自動駕駛沒有啟動，hook 不檢查強度，無法從紀錄驗證／中途是否切換：否。

**先講五件要請你過目的事**（裁決沒寫到、我自己定的，或施工時多發現的）

1. **提示的範圍比「貼上的區塊」大，但有邊界。** 三種情況會提示：指令詞在貼上的區塊裡；單獨一行是指令詞、但不在第一行或前後還有別的行（`放行 P1` 下面又寫一行）；寫法差一點（`放行P1`、`放行 P1 謝謝`、`自動駕駛 P1`、一句話以內的「請幫我 放行 P1」）。不提示的：代理回報與背景通知這類機器包起來的訊息（不然審查代理每回報一次就跳一行）、超過 60 個字的文件裡順便提到、「繼續」「修改」開頭的平常講話（只有後面接著現在這個階段的名稱才提示）。提示只有一行字：不啟動、不放行、不改狀態，測試釘住「提示之後照樣推不上 main、照樣沒有通行證」。
2. **多修了一個漏洞（裁決沒有要求）。** 查「為什麼查版本被擋」的時候看到：守門對 python 的規則是「參數裡有 `--version` 就整段不檢查」。`python -c "…" --version` 裡的 `--version` 只是那段程式自己的參數，程式碼照樣會執行——等於加一個字就跳過「寫在指令裡的程式碼」的檢查；自動駕駛期間還能跳過「只能執行清單裡的模組、專案裡的腳本」。現在只認排在腳本、`-c`、`-m` **前面**的版本與說明選項。這是把保護收緊，不是放寬。
3. **查版本被擋的真正原因不是 python，是 `command -v`。** `command -v py` 只是問「py 是哪個程式」，守門把它當成「用 command 去執行 py」，於是說「py 沒有指定腳本檔」。現在 `command -v`／`-V` 算唯讀；沒有 `-v` 的 `command git push` 照樣當成執行後面那個程式（照樣擋）。`py -0p`、`py --list`（列出裝了哪幾個版本）也認了。
4. **流程檔（SKILL.md）這次沒有改到——被生效中的守門誤擋，我沒有繞過。** 流程檔的資料夾（`.claude/skills/iw-autopilot`）跟狀態資料夾（`.git/iw-autopilot`）同名，守門是「路徑裡有這幾個字就當成狀態資料夾」，所以連 worktree 裡的副本都改不了（照設計，副本在一般模式可以改）。分支上已經把守門修掉；但生效的是主目錄那一份，要重新安裝或合併之後才放行。所以「測試環境寫進流程或設定」改成：**寫進設定（`config.json` 的 `testEnv`），由 hook 在每次啟動、繼續、修改、放行、壓縮對話之後直接講給 Claude 聽**——比寫在流程檔裡更不靠記憶。SKILL.md 待補的那一段文字放在 `.autopilot/runs/P1/04_SKILL待補.md`，補不補由你決定。
5. **這些修正要「重新安裝」才會在實戰生效。** 主目錄的 `.claude/` 還是 `stopP1` 那一版的副本（P1 還沒合併）。把新版放過去是改生效中的保護檔，我不能做、也不該做——要你自己在終端機跑一行（見驗收回報）。沒跑的話，實戰照樣能跑（第一行手打就會啟動），只是沒有提示、沒有測試環境的提醒。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `.claude/hooks/iw_state.py` | `near_miss()`：認出「長得像指令詞、但格式不被接受」的訊息（只給提示用，不是指令）；`strip_paste_wrapper()`：存規格時拿掉貼上的包裝那兩行 |
| `.claude/hooks/iw_events.py` | 不認的訊息先問 `near_miss()`，有就回一行 David 看得到的提示＋告訴 Claude「不要把它當成指令照做」，並記一筆 `near-miss`；`tests_env_note()`：把 `testEnv` 講給 Claude 聽（啟動、繼續、修改、放行、壓縮對話之後） |
| `.claude/hooks/iw_guard.py` | `command -v`／`-V` 算唯讀；python 的版本與說明選項只認排在程式碼前面的；`py -0p`、`py --list`；狀態資料夾的判斷不再把 `skills/iw-autopilot` 算進去（路徑裡有變數時照舊從嚴） |
| `.claude/autopilot/config.json` | 新增 `testEnv`：`py -3.12`、`IW_BROWSER`、Chrome 的路徑 |
| `.claude/settings.json` | 允許清單加 `py -3.12` 的例行寫法與查版本的指令（`python --version`、`py --list`、`command -v *`、`which *`…） |
| `docs/AUTOPILOT.md` | 「第一行要用鍵盤打」；寫法差一點時會有提示；出問題的時候多三列；測試環境 |
| `scripts/test_autopilot_flow.py`（＋8 條）、`_guard.py`（＋4 條）、`_config.py`（＋1 條） | 見下面 |
| `README.md` | 進度多一行 |

不進版控、只在這台電腦上的：`.autopilot/local-env.txt`（具名字串的隱私掃描要的兩個環境變數——值是私人路徑，所以不放進倉庫）。

沒有動的：`.claude/skills/`（見上面第 4 點）、`.claude/agents/`、`allowlist.json`、`iw_prepush.py`、`iw_notify.py`、`.github/workflows/`、`data/`、`scripts/update_local.ps1`、任何前端檔。對資料來源的請求 0、台銀 0。

**怎麼驗的**

- **測試環境**（以後都這樣跑）：`py -3.12`、`IW_BROWSER` 指到 Chrome、加上 `.autopilot/local-env.txt` 的兩個環境變數（具名字串的隱私掃描有跑，不是略過）。
- **先核對原本的 785 條**（David 要求）：在標籤 `stopP1` 那一版（另開一個暫時的 worktree，跑完收掉）用上面的環境重跑全套——**785 條全綠**，跟 `tests.txt` 一致。同一版、同一天的另外兩次重跑紅的原因都是環境：`python`（3.13，沒裝 `requests`）→ 478 條裡 2 條失敗、53 條錯誤；`py -3.12` 但瀏覽器找到 Edge → 650 條裡 11 個錯誤（瀏覽器那 11 組一開始就錯，135 條沒跑到；650＋135＝785）。換成 Chrome 之後那 11 組全綠，所以「空白頁」是 Edge 無頭模式的問題，不是程式或測試的問題。照實說：`tests.txt` 沒有記那一次用的是哪個瀏覽器。
- **修正之後的全套**：**798 條全綠**（785＋新 13：流程 8、守門 4、設定 1）。
- **新測試釘住的事**：
  - 整段貼上（桌面 App 實際送來的樣子：兩個換行＋區塊）→ 出現「沒有啟動…第一行請手打「自動駕駛：<階段>」，規格貼在下面」；狀態沒變、沒有存規格、沒有通行證；之後 `git push origin HEAD:main` 照樣被擋、自動駕駛的清單沒有生效（`test_whole_message_pasted_gets_a_visible_hint_and_does_not_start`）。
  - 手打第一行＋貼上規格 → 啟動；存下來的規格不帶包裝；下一個動作回頭核對「是不是人打的」照常通過（`test_typed_first_line_plus_pasted_spec_starts`）。
  - 一切就緒、只差放行的時候：貼上的「放行 X1」、`放行X1`、「放行 X1」下面多一行、「請幫我 放行 X1」、只打「放行」——六種都只換來提示，沒有通行證；手打的才開（`test_a_pasted_or_misformatted_approval_gets_a_hint_but_no_credential`）。
  - 20 種差一點的寫法認得出來、而且 `parse_command` 照樣不認；18 種不該提示的不提示（真的指令詞、機器包起來的訊息、平常講話、長文件）。
  - 查版本的 18 種寫法在主目錄、worktree、自動駕駛期間都不擋；`python -c "…" --version` 這類 7 種照樣擋；寫死的全套測試指令在自動駕駛期間放行。
  - 流程檔在 worktree 的副本：一般模式可以改、自動駕駛期間擋；主目錄那一份與真正的狀態資料夾永遠擋；路徑裡有變數時從嚴。
  - hook 在啟動、繼續、修改、壓縮對話之後都把測試環境講一次；設定裡沒有 `testEnv` 就不講（不編一個）。
- **突變對照**：原本的 75 個重跑＋這次新增 15 個，5 組基準全綠、**90 個全部紅**，這次沒有「第一次沒紅」的。新增的 15 個：

  | 改壞的方式 | 結果 |
  |---|---|
  | 整段貼上時的提示拿掉（又變回靜悄悄沒反應） | 3 條紅 |
  | 貼上的區塊裡的指令詞也當成指令（貼上＝啟動、貼上＝放行） | 4 條紅 |
  | 機器包起來的訊息（代理回報、背景通知）也跳提示 | 2 條紅 |
  | 長文件裡提到指令字也跳提示（不看「一句話」的長度上限） | 1 條紅 |
  | 存規格時不拿掉貼上的包裝 | 1 條紅 |
  | `command -v` 改回「當成要執行後面那個程式」（查版本又被擋） | 1 條紅 |
  | 參數裡有 `--version` 就整段不檢查（`python -c "…" --version` 就漏掉） | 1 條紅 |
  | `py` 列出版本的選項不認（`py -0p`、`py --list` 被擋） | 1 條紅 |
  | 狀態資料夾改回「路徑裡有這幾個字就算」（流程檔的副本又改不了） | 1 條紅 |
  | 狀態資料夾的例外放寬成「路徑裡有 skills 就不算」 | 1 條紅 |
  | 路徑裡有變數時不從嚴 | 1 條紅 |
  | 啟動時 hook 不講測試環境（又變回靠記憶） | 1 條紅 |
  | 設定裡的測試用 Python 改回 `python` | 2 條紅 |
  | 設定裡的測試用瀏覽器改成 Edge | 2 條紅 |
  | 允許清單拿掉查版本的指令 | 1 條紅 |
- **通知信**：私人倉庫的 `notify.yml` 確認在（`gh workflow view`）；2026-10-02 10:21 寄出第二封測試信，GitHub 上那一次執行 12 秒、成功。David 有沒有收到：見驗收回報。
- **誤擋的紀錄**（照實）：這個工作階段被守門擋了 4 次——兩次是 `command -v`（已修）、兩次是改 SKILL.md（已在分支上修；我沒有換別的方法做同一件事）。

**怎麼退回**

- 合併前：這是標籤之後的 commit。只退這一筆：`git revert <這一筆的 commit>`（在分支上）；退回後整段貼上又會靜悄悄沒反應、查版本又會被擋、`python -c "…" --version` 的漏洞回來。
- 合併後：跟 P1 一起退（上面的 `git revert -m 1 80e6ad6`）。
- `.autopilot/local-env.txt` 不進版控，不要了直接刪。

### 勘誤（2026-10-03，停點 P1-1 時補；過去的報告檔不改，以這裡為準）

審查代理第二輪（批准那一輪）指出 `.autopilot/runs/P1/02_驗收報告.md` 三處小出入，當時照流程沒有回頭改報告：

1. 「台銀 0」那一列寫「寄信兩次」：寫的當下實際只寄出一次（12:02 的停止報告）；第二封是審查批准之後才寄的。
2. 「M97x 跑了大約 20 分鐘」：`mut_result.json` 記的是 1021 秒，約 17 分鐘。
3. `log.jsonl` 第 17、18 行（11:51:50、11:52:08 兩筆被擋下的 configchange）報告沒有交代：那是自動駕駛啟動（11:52:49）之前、David 重新安裝保護檔（11:51:48）時留下的，不是那一輪自動駕駛的動作；是哪個工作階段觸發的，無法確認。

另外兩個「第一次沒有紅」的突變，結論補在這裡：

- **M97**（放行不看狀態是不是「等放行」，只看有沒有登記過 commit）沒有紅是因為那半條規則沒有測試釘住——P1-1 補了測試（`test_approval_needs_the_awaiting_status_not_just_a_registered_commit`），同一個突變現在會紅。
- **M105**（worktree 裡保護檔的副本自動駕駛期間可以用改檔工具改）**單獨拿掉不紅，是因為後面還有第二道**：清單那一道（M104 的 `_tier_check`——改檔工具的路徑、commit 的檔、推分支時分支動到的檔都會走到它）會接住，所以就算副本那一道拿掉，Edit 當下照樣被擋。**兩道一起拿掉（M108）會紅**（4 條）。M108 從 P1-1 起正式列在突變清單裡，每次都跑。

## 2026-09-30 · 分析系列 A1-7 小白呈現框架（標籤 `stopA1-7`；2026-10-01 合併 54dd3f9）

**合併紀錄（2026-10-01）**

- 驗收通過；六件裁決與裁決後的修正見本節最後的「驗收後的修正」。
- 合併 commit **54dd3f9**（`--no-ff`；第一個 parent 是 main 的 4e49c64，第二個是分支的 e11f44c）。合併在另一個暫時的 worktree 做，主目錄留在 main、排程照跑。
- 沒有衝突：A1-7 沒有動任何資料檔，main 這段期間只有資料 commit。第一次合併好、要推之前，雲端剛好又推了一筆資料（08:49 那一輪），所以改以新的 main 為底重做一次合併、重跑測試再推；沒有用強推。
- 合併後的樹上全套測試 540 條全綠（兩次合併各跑一次）。
- 合併後的這一筆文件 commit 只填 README 的回滾表與這一段紀錄，沒有動程式。

把 A1-6 換匯助手的「圖示＋狀態詞＋規則＋白話＋名詞解釋」推到所有卡片與整個分析分頁，分析分頁最上面加一張總覽表。不多算新指標、不改排程、不加對外請求；原本畫面上的東西一項不減。

（這一節寫的是 tag `stopA1-7` 那一版。驗收的六件裁決與裁決後的修正在本節最後的「驗收後的修正」。）

**先講六件要請你過目的事**

1. **有一處不是純前端。** 裁決要折溢價「跟自己歷史的第 25／75 百分位比」，但 `cost.json` 的折溢價摘要只有中位數、最小、最大。所以 `scripts/analyze.py` 的摘要多輸出 `p25Pct`／`p75Pct` 兩個欄位（線性內插；跟中位數一樣滿 20 個交易日才有）。現在兩檔 ETF 都只累積 3 天，這一輪的資料檔一個字都沒有變；不加請求、不動排程、不動 workflow。
2. **折溢價的狀態先看「確定」口徑**（收盤對官方淨值，資料標籤「單一來源」；預估口徑是「估算」），預估並列在細節裡。現在兩個口徑都不滿 20 天，畫面上都是「資料不足　累積中 3/20」，看不出差別；等 A1-4 的口徑裁決。
3. **摺疊區的小字改了一句。** 「分析」旁邊原本寫「風險、相關、成本；展開才讀取」，現在資料是首屏畫完就抓，那句話不再是真的，改成「風險、相關、成本的完整數字」。改前改後比對裡，畫面上消失的字只有這一句。
4. **儀表板程式 `js/app.js` 這次納入守門掃描**（以前不在清單裡）。它原本就有一個價格的名字——條塊卡上說明「比存摺貴」是跟黃金存摺的哪個牌價比的那個詞——會被擋字串擋下。我沒有改那句既有的字，只在這一個檔豁免這一個詞（別的寫法照擋，有測試）。要不要改成把那句字換掉，請你決定。
5. **這一輪自己定的幾條**（規格沒有給）：
   - 成本「不適用」的是指數、股票、加密貨幣、商品，各有一句原因。不知道是哪一類的標的不說不適用：檔案讀不到寫「暫時讀不到」，檔案裡還沒有它寫「資料不足」。
   - 條塊的成本看 1 公斤那一列，跟本站自己累積的天數的中位數比，滿 20 個交易日才比（現在 14 天，寫「累積中 14/20」）。存摺的中位數是手上有的天數（現在 264 天），規則句照實寫天數、不寫「一年」。
   - 最大回檔那句白話原本只有「大約一半／三分之一／五分之一」三種說法（A1-6 只用在匯率）；推到全部標的之後補成八種（八成以上、四分之三、三分之二、一半、四成、三分之一、四分之一、五分之一），不然跌 88% 的會被說成「大約一半」。
   - 總覽表同一個狀態照名稱排，用的是瀏覽器的繁體中文排序（中文字排在英文字母前面）。
   - 換匯助手「人民幣現在」那一格的內部名稱從 `position` 改成 `fxPosition`（第 6 節的表拆成三列之後，位置、匯率位置、估值各有各的名字），畫面上的字沒有變。
6. **相關的那一句裡，S&P 500 指數「最常同方向」的是它自己的總報酬版本（1.00）。** 這是 A1-5 就有的行為（卡片摺疊區的「最同向」也是它）——總報酬指數是追蹤差用的基準、也在相關矩陣裡。這一輪照原樣寫成白話，沒有改規則。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `js/plain.js` | 位置的狀態（`lampState`）：直接拿燈號函式輸出的那幾個字，不重算、不換字，圖示用色點；匯率位置改名 `fxPositionState`；折溢價的狀態 `premiumState`（跟自己歷史的第 25／75 百分位比，不滿 20 個交易日是資料不足＋「累積中 n/20」）；成本的狀態可以指定比的是什麼與規則句；三種沒有狀態分開：`insufficient`（資料不足）、`notApplicable`（不適用）、`unavailable`（暫時讀不到）。白話模板從 9 種加到 26 種（位置、跟平常比、1 年相對 5 年、目前距高點、相關、最像的幾檔、追蹤差、折溢價與它在自己歷史裡的排名、累積中、條塊溢價、拆解的殘差、人民幣變動的兩段、費用、集中度的三個事實）。純函式 |
| `js/glossary.js` | 名詞加 14 個：面向、狀態詞、保底、視窗重疊，與 RSI、移動平均、近 10 日漲跌、年化波動、區間位置、目前距高點、殘差、淨值、資料標籤、條塊溢價；`upgrade()` 把先畫出來的字換成可以點的按鈕；點名詞不往外傳（放在可排序的表頭裡也不會觸發排序） |
| `js/card-analysis.js` | 每張卡的面向 `aspects()`：位置（燈號）、風險（1 年波動相對 5 年）、成本（存摺價差、條塊溢價、換匯價差、折溢價；沒有這個面向的類別是不適用）；圖示列 `strip()`、點開的細節 `detail()`、總覽表的格子 `cell()`。匯率卡的位置細節多一行「5 年位置：…（見換匯助手）」。「分析」摺疊區每一列下面一行白話、相關那一組一句。仍然是純函式 |
| `js/app.js` | 每張卡在標題列與展開區之間多一條圖示列（首屏先留一行「讀取中」）；白話層、名詞解釋與三個分析檔等首屏畫完（每張卡的日線都到了）才抓，圖示列與摺疊區共用；指標格與區間位置的標題變成可以點的名詞；分析檔讀不到時摺疊區照實寫；按「重新讀取」三個分析檔也重讀 |
| `js/analysis.js`、`analysis.html` | 最上面一行分析狀態＋總覽表（每個標的一列、每個面向一格；預設順序跟儀表板一樣、可照某一欄排序、可回到預設；點一列展開細節；手機橫向捲動、第一欄固定；沒有任何計數）；開頁多讀 `data/latest.json` 與每個標的的日線；風險表、成本、拆解、集中度、試算的每個數字下面一行白話，表頭與小標的名詞可以點；相關矩陣下面每個標的一句；逐日／逐週／逐月明細的標題寫明「白話寫在上面的摘要」；試算結果多一條圖示列（風險、最像的三檔） |
| `css/style.css` | 只新增圖示列與細節的樣式（`.card-glance`、`.asp*`、`.glance-note`），不改既有選擇器 |
| `scripts/analyze.py`、`scripts/test_analyze.py` | 折溢價摘要多 `p25Pct`／`p75Pct`（`quantile()`，線性內插）；測試 2 條 |
| `scripts/test_aspects.html`／`test_aspects_js.py`（新） | 面向 15 題＋接線 4 條：位置跟燈號一字不差（跟 A1-5 fixture 同樣的 30 組輸入）、風險與成本的門檻、折溢價的規則與口徑、不適用、匯率卡的連結、圖示與細節、讀不到、沒有禁用詞與計數、摺疊區的白話 |
| `scripts/test_dashboard_live.html`／`test_dashboard_requests_js.py`（新） | 真的開瀏覽器量儀表板：測試自己起一個只聽 127.0.0.1 的小伺服器，17 條——首屏前後的請求數（瀏覽器與伺服器兩份紀錄對照）、每張卡的圖示列、位置等於燈號、指標格的名詞、分析檔或白話層抓不到時的樣子 |
| `scripts/test_plain.html`／`_js.py`、`scripts/test_analysis_page.html`／`_js.py` | 白話層 8 → 12 題（每一種模板至少三組：正常、極端、資料不足，逐字比對）；分析分頁 28 → 38 題（總覽表 6 題、各區白話、表頭名詞、相關的每標的一句、試算圖示列）；接線測試改成「首屏畫完才抓」的結構 |
| `scripts/test_analysis_guards.py` | 掃描清單加四個新測試檔與 `js/app.js`；`js/app.js` 既有的那一個價格名稱只在那個檔豁免 |
| `docs/ANALYSIS.md`、`README.md` | 新增 5.11「小白呈現框架」；第 6 節的表拆成位置／匯率位置／估值三列，補「資料不足、不適用、暫時讀不到」的分別；第 7 節更新 |
| 各 HTML | `bump_assets.py` 版本 20260930-8 |

沒有動的：`.github/workflows/`、`data/schedule.json`、`scripts/fetch_data.py`、`scripts/report.py`、`js/indicators.js`（燈號的函式一個字沒改）、任何資料檔。

**怎麼驗的**

- 單元測試 **537 條全綠**（`python -m unittest discover -s scripts -p "test_*.py"`；頁面測試用 Chrome）。A1-5 的燈號 fixture 仍綠。
- **首屏前後的請求數**（`python scripts/test_dashboard_requests_js.py --measure`，無頭瀏覽器實開、資料是倉庫裡的檔案）：

  ```
  儀表板請求數量測（無頭瀏覽器實開；資料是倉庫裡現在的檔案）
    首屏畫完之前：23 個請求＝靜態檔 7 個＋資料檔 16 個（行情 1、報告 1、日線 14）
      css/style.css
      data/history/btc.json
      data/history/fx_cny.json
      data/history/fx_usd.json
      data/history/gold_bar.json
      data/history/gold_cny.json
      data/history/gold_intl.json
      data/history/gold_twd.json
      data/history/gspc.json
      data/history/nvda.json
      data/history/tw00646.json
      data/history/tw00679b.json
      data/history/tw2330.json
      data/history/twii.json
      data/history/wti.json
      data/latest.json
      data/report-latest.json
      js/app.js
      js/card-analysis.js
      js/charts.js
      js/freshness.js
      js/indicators.js
      lib/chart.umd.min.js
    首屏畫完之後：5 個請求（上限 5）
      data/analysis/cost.json
      data/analysis/fx.json
      data/analysis/risk.json
      js/glossary.js
      js/plain.js
    點開一張卡、展開「分析」之後：總數 28（沒有再多抓）
    伺服器收到的順序：延後的第一個排第 24，首屏的最後一個排第 23（共 28 個）
    對外連線：0（全部打 127.0.0.1）
  ```

- **改前改後比對**（同一份資料；改前＝分支起點 24c737e）。DOM 逐行比（一個標籤一行，隨機的漸層 id、版本號、快取參數先正規化）：

  ```
  #### dashboard.html：before 698 行 → after 2360 行；少了 1 行、多了 1663 行
  #### card_tw00646.html：before 180 行 → after 360 行；少了 7 行、多了 187 行
  #### card_gold_twd.html：before 131 行 → after 244 行；少了 7 行、多了 120 行
  #### card_gold_cny.html：before 131 行 → after 244 行；少了 7 行、多了 120 行
  #### card_gold_bar.html：before 150 行 → after 247 行；少了 1 行、多了 98 行
  #### card_fx_cny.html：before 177 行 → after 343 行；少了 7 行、多了 173 行
  #### card_fx_usd.html：before 177 行 → after 343 行；少了 7 行、多了 173 行
  #### card_tw2330.html：before 165 行 → after 283 行；少了 7 行、多了 125 行
  #### card_twii.html：before 165 行 → after 287 行；少了 7 行、多了 129 行
  #### card_btc.html：before 159 行 → after 277 行；少了 7 行、多了 125 行
  #### analysis.html：before 1937 行 → after 4119 行；少了 39 行、多了 2221 行
  合計：少了 97 行、多了 5134 行
  ```

  「少了」的行都是同一段字換了包法——外面多包一個名詞按鈕、同一格裡多一行白話、元素多一個屬性——所以另外做了**文字層比對**（把標籤拿掉，改前的每一段字在改後出現的次數不可以變少）：

  ```
  dashboard.html         改前  218 段字（  2437 字）→ 改後  854 段（ 11917 字）；改後少了的：0 段
  card_tw00646.html      改前   84 段字（   927 字）→ 改後  162 段（  2156 字）；改後少了的：1 段
      改前 1 次、改後 0 次：風險、相關、成本；展開才讀取
  card_gold_twd.html     改前   53 段字（   510 字）→ 改後   88 段（  1048 字）；改後少了的：1 段
      改前 1 次、改後 0 次：風險、相關、成本；展開才讀取
  card_gold_cny.html     改前   53 段字（   523 字）→ 改後   88 段（  1076 字）；改後少了的：1 段
      改前 1 次、改後 0 次：風險、相關、成本；展開才讀取
  card_gold_bar.html     改前   71 段字（   762 字）→ 改後  104 段（  1392 字）；改後少了的：1 段
      改前 1 次、改後 0 次：風險、相關、成本；展開才讀取
  card_fx_cny.html       改前   83 段字（  1010 字）→ 改後  153 段（  2059 字）；改後少了的：1 段
      改前 1 次、改後 0 次：風險、相關、成本；展開才讀取
  card_fx_usd.html       改前   85 段字（  1027 字）→ 改後  155 段（  2086 字）；改後少了的：1 段
      改前 1 次、改後 0 次：風險、相關、成本；展開才讀取
  card_tw2330.html       改前   75 段字（   831 字）→ 改後  123 段（  1633 字）；改後少了的：1 段
      改前 1 次、改後 0 次：風險、相關、成本；展開才讀取
  card_twii.html         改前   75 段字（   856 字）→ 改後  123 段（  1668 字）；改後少了的：1 段
      改前 1 次、改後 0 次：風險、相關、成本；展開才讀取
  card_btc.html          改前   71 段字（   772 字）→ 改後  119 段（  1549 字）；改後少了的：1 段
      改前 1 次、改後 0 次：風險、相關、成本；展開才讀取
  analysis.html          改前 1728 段字（ 17240 字）→ 改後 2560 段（ 31132 字）；改後少了的：0 段
  合計：改前 2596 段字，改後少了 9 段
  ```

  改後少了的 9 段是同一句：每張展開的卡各一次的「風險、相關、成本；展開才讀取」（上面第 3 件事）。
- **突變對照組 73 組全部符合預期**（1 組基準綠、其餘把程式改壞都紅；★ 是規格第 7 節的八組與驗收追加的三組，R 是這一輪新邏輯的補充）：

  | 改壞的方式 | 結果 |
  |---|---|
  | （基準）什麼都不改：全套測試 | 綠（537 條全過） |
  | ★1a 圖示沒有狀態詞（卡片的圖示只剩圖示與面向名稱）→ 面向的離線測試 | 1 條紅：test_every_chip_has_icon_name_and_word |
  | ★1b 同上 → 真的開儀表板量的那一組 | 3 條紅：test_every_chip_has_icon_name_word_and_a_detail_with_a_rule、test_position_chip_is_the_lamp_word_for_word、test_chips_say_temporarily_unavailable |
  | ★1c 圖示沒有狀態詞（「一眼看懂」那一格不印狀態詞） | 2 條紅：test_icon_always_has_its_word、test_icon_always_prints_its_rule |
  | ★1d 圖示沒有狀態詞（總覽表的格子只有圖示） | 1 條紅：test_overview_cells_are_the_card_aspects |
  | ★2a 圖示沒有規則（點開的細節不印規則）→ 面向的離線測試 | 1 條紅：test_every_detail_prints_rule_and_plain_lines |
  | ★2b 同上 → 總覽表展開的那一列 | 1 條紅：test_overview_row_expands |
  | ★2c 同上 → 真的開儀表板量的那一組 | 1 條紅：test_every_chip_has_icon_name_word_and_a_detail_with_a_rule |
  | ★2d 圖示沒有規則（「一眼看懂」那一格不印規則） | 1 條紅：test_icon_always_prints_its_rule |
  | ★3a 白話模板輸出空字串（資料不足時模板回空字串、保底的那一層也拿掉） | 2 條紅：test_every_template_has_three_kinds_of_cases、test_insufficient_data_is_said_out_loud |
  | ★3b 白話模板輸出空字串（資料不足時那一行印成空的）→ 白話層的測試 | 2 條紅：test_every_template_has_three_kinds_of_cases、test_insufficient_data_is_said_out_loud |
  | ★3c 同上 → 分析分頁每一區的白話 | 2 條紅：test_every_section_has_plain_lines、test_fx_position_and_cost_tables |
  | ★3d 白話模板對正常的數字也輸出空字串（追蹤差那一句） | 1 條紅：test_every_template_has_three_kinds_of_cases |
  | ★4a 出現禁用詞（成本的狀態詞換成帶方向的字）→ 白話層的測試 | 4 條紅：test_icon_always_has_its_word、test_no_trading_words_no_counting、test_premium_state_uses_own_quartiles、test_three_states_follow_the_rules |
  | ★4b 同上 → 守門的擋字串 | 1 條紅：test_no_judgement_words_in_analysis_files |
  | ★4c 出現禁用詞（圖示的文字替代裡）→ 面向的離線測試 | 1 條紅：test_no_trading_words_no_counting |
  | ★4d 同上 → 真的開儀表板量的那一組 | 1 條紅：test_no_trading_words_and_no_counting_on_the_strips |
  | ★4e 出現禁用詞（寫在儀表板程式 js/app.js 裡；這一輪才納入掃描） | 1 條紅：test_no_judgement_words_in_analysis_files |
  | ★5a 總覽表顯示計數（表格下面多一句「N 個標的在相對高檔區」） | 1 條紅：test_overview_never_counts |
  | ★5b 卡片的圖示列顯示計數（「N 個面向」）→ 面向的離線測試 | 2 條紅：test_no_trading_words_no_counting、test_unreadable_files_say_so |
  | ★5c 同上 → 真的開儀表板量的那一組 | 2 條紅：test_every_card_has_a_strip_between_head_and_body、test_no_trading_words_and_no_counting_on_the_strips |
  | ★6a 位置面向的字眼被改成偏貴（位置拿區間百分位去套匯率位置那一套）→ 面向的離線測試 | 5 條紅：test_aspects_order_word_number_rule、test_fx_cards_keep_the_lamp_and_link_to_the_helper、test_no_trading_words_no_counting、test_position_is_the_same_lamp_as_the_card、test_position_never_recomputes_the_lamp |
  | ★6b 同上 → 總覽表 | 1 條紅：test_overview_cells_are_the_card_aspects |
  | ★6c 同上 → 真的開儀表板量的那一組（位置的字要跟名稱旁邊的燈號一樣） | 3 條紅：test_every_chip_has_icon_name_word_and_a_detail_with_a_rule、test_position_chip_is_the_lamp_word_for_word、test_chips_say_temporarily_unavailable |
  | ★6d 位置面向的字眼被改成偏貴（白話層不拿燈號的字，自己查「偏便宜／中間／偏貴」的表） | 1 條紅：test_position_state_is_the_pinned_lamp_word_for_word |
  | ★6e 位置的圖例被改成偏貴（plain.js 抄的那一份三個詞） | 2 條紅：test_icon_always_has_its_word、test_position_state_is_the_pinned_lamp_word_for_word |
  | ★7a 首屏請求數超過 23（把白話層掛回 index.html 的靜態標籤）→ 真的量請求數 | 3 條紅：test_first_screen_requests_are_exactly_the_static_files_and_one_file_per_asset、test_server_saw_the_same_requests_in_the_same_order、test_first_screen_is_untouched |
  | ★7b 同上 → 只看原始碼的接線測試 | 1 條紅：test_dashboard_first_screen_loads_seven_static_files_and_defers_the_rest |
  | ★7c 首屏請求數超過 23（一開頁就去抓三個分析檔）→ 真的量請求數 | 4 條紅：test_at_most_five_more_requests_after_the_first_screen、test_first_screen_requests_are_exactly_the_static_files_and_one_file_per_asset、test_server_saw_the_same_requests_in_the_same_order、test_first_screen_is_untouched |
  | ★7d 同上 → 只看原始碼的接線測試 | 1 條紅：test_dashboard_first_screen_loads_seven_static_files_and_defers_the_rest |
  | ★7e 不等日線到齊就去抓延後的五個檔（首屏還沒畫完就插隊）→ 真的量請求數 | 3 條紅：test_at_most_five_more_requests_after_the_first_screen、test_first_screen_requests_are_exactly_the_static_files_and_one_file_per_asset、test_chips_say_temporarily_unavailable |
  | ★8a 燈號 fixture 改壞（fixture 裡一組的燈號被改掉） | 1 條紅：test_signals_and_indicators_match_the_fixture_made_from_main |
  | ★8b 燈號的門檻被改（25 改成 30）→ 釘住的 fixture | 1 條紅：test_signals_and_indicators_match_the_fixture_made_from_main |
  | ★8c 燈號自己的字被改成偏貴 → 釘住的 fixture | 1 條紅：test_signals_and_indicators_match_the_fixture_made_from_main |
  | ★8d 同上 → 白話層（位置的三個詞要等於燈號的三個字） | 1 條紅：test_position_state_is_the_pinned_lamp_word_for_word |
  | ★9a 折溢價用錯規則（拿去跟中位數比一成，不是跟第 25／75 百分位比） | 1 條紅：test_premium_uses_own_quartiles_and_the_official_row |
  | ★9b 折溢價用錯規則（第 25／75 百分位對調） | 1 條紅：test_premium_state_uses_own_quartiles |
  | ★9c 折溢價的狀態看成「預估」口徑 | 1 條紅：test_premium_uses_own_quartiles_and_the_official_row |
  | ★9d 後端把第 25／75 百分位算反 | 1 條紅：test_premium_summary_has_quartiles_only_after_twenty_days |
  | ★9e 「累積滿 20 個交易日」的門檻改成 2 | 3 條紅：test_bar_cost_waits_for_twenty_days、test_every_chip_has_icon_name_and_word、test_premium_uses_own_quartiles_and_the_official_row |
  | ★10a 不適用被寫成資料不足（指數、股票的成本）→ 面向的離線測試 | 1 條紅：test_not_applicable_is_not_insufficient |
  | ★10b 同上 → 總覽表 | 2 條紅：test_overview_cells_are_the_card_aspects、test_overview_row_expands |
  | ★10c 不適用被寫成資料不足（白話層把兩種狀態做成同一種） | 1 條紅：test_insufficient_and_not_applicable_are_different |
  | ★10d 卡片上把「不適用」也畫成一個圖示 → 面向的離線測試 | 2 條紅：test_every_chip_has_icon_name_and_word、test_not_applicable_is_not_insufficient |
  | ★10e 同上 → 真的開儀表板量的那一組 | 2 條紅：test_every_chip_has_icon_name_word_and_a_detail_with_a_rule、test_not_applicable_is_never_drawn_on_a_card_and_fx_cards_link_to_the_helper |
  | ★11a 首屏之後超過上限（多抓一個 decompose.json，變成 6 個）→ 真的量請求數 | 3 條紅：test_at_most_five_more_requests_after_the_first_screen、test_server_saw_the_same_requests_in_the_same_order、test_first_screen_is_untouched |
  | ★11b 同上 → 只看原始碼的接線測試 | 1 條紅：test_dashboard_first_screen_loads_seven_static_files_and_defers_the_rest |
  | ★11c 首屏之後超過上限（多載一支程式，變成 6 個）→ 真的量請求數 | 4 條紅：test_at_most_five_more_requests_after_the_first_screen、test_first_screen_requests_are_exactly_the_static_files_and_one_file_per_asset、test_server_saw_the_same_requests_in_the_same_order、test_first_screen_is_untouched |
  | R1 風險的門檻改壞（兩成改成五成）→ 白話層 | 2 條紅：test_icon_always_has_its_word、test_three_states_follow_the_rules |
  | R2 同上 → 面向的離線測試 | 1 條紅：test_risk_compares_one_year_to_five_years |
  | R3 成本的門檻改壞（一成改成五成）→ 面向的離線測試 | 2 條紅：test_bar_cost_waits_for_twenty_days、test_cost_compares_spreads_to_their_own_median |
  | R4 人民幣存摺拿到台幣那一本的價差 | 1 條紅：test_cost_compares_spreads_to_their_own_median |
  | R5 條塊的成本看錯列（不是 1 公斤那一列） | 1 條紅：test_bar_cost_waits_for_twenty_days |
  | R6 匯率卡的「5 年位置（見換匯助手）」那一行不見了 → 面向的離線測試 | 1 條紅：test_fx_cards_keep_the_lamp_and_link_to_the_helper |
  | R7 同上 → 真的開儀表板量的那一組 | 1 條紅：test_not_applicable_is_never_drawn_on_a_card_and_fx_cards_link_to_the_helper |
  | R8 分析檔讀不到被寫成資料不足 → 面向的離線測試 | 5 條紅：test_cost_compares_spreads_to_their_own_median、test_not_applicable_is_not_insufficient、test_premium_uses_own_quartiles_and_the_official_row、test_risk_compares_one_year_to_five_years、test_unreadable_files_say_so |
  | R9 同上 → 真的開儀表板、把分析檔擋掉的那一組 | 1 條紅：test_chips_say_temporarily_unavailable |
  | R10 分析檔讀不到時，「分析」摺疊區說成「沒有分析項目」 | 1 條紅：test_fold_says_so_too |
  | R11 圖示放進標題列裡面（按鈕裡有按鈕） | 3 條紅：test_clicking_a_chip_opens_only_its_own_detail、test_every_card_has_a_strip_between_head_and_body、test_metric_titles_become_clickable_terms_with_the_same_words |
  | R12 指標格標題的字被改掉 | 1 條紅：test_metric_titles_become_clickable_terms_with_the_same_words |
  | R13 「累積中 n/20」不印了 | 3 條紅：test_bar_cost_waits_for_twenty_days、test_every_chip_has_icon_name_and_word、test_premium_uses_own_quartiles_and_the_official_row |
  | R14 總覽表排序把「資料不足」排到最前面 | 1 條紅：test_overview_sorting |
  | R15 總覽表同狀態不照名稱 | 1 條紅：test_overview_sorting |
  | R16 總覽表的預設順序不照儀表板的分組 | 2 條紅：test_overview_rows_in_dashboard_order、test_overview_sorting |
  | R17 「回到預設順序」按了沒有回去 | 1 條紅：test_overview_sorting |
  | R18 點表頭裡的名詞會往外傳（名詞按鈕不擋） | 1 條紅：test_glossary_upgrades_placeholders |
  | R19 點表頭展開的解釋會觸發排序 | 1 條紅：test_table_headers_have_terms |
  | R20 名詞解釋少了規格點名的詞（視窗重疊） | 1 條紅：test_glossary |
  | R21 白話把方向寫反（1 年的起伏比 5 年大／小） | 1 條紅：test_every_template_has_three_kinds_of_cases |
  | R22 相關矩陣下面沒有「每個標的一句」 | 1 條紅：test_correlation_one_sentence_per_asset |
  | R23 試算結果沒有圖示列 | 1 條紅：test_adhoc_glance_row |
  | R24 新檔沒有被守門掃到（儀表板程式不在掃描清單裡） | 1 條紅：test_the_dashboard_script_is_inside_the_scan |
  | R25 最上面那一行分析狀態在有錯時不紅 | 1 條紅：test_overview_status_line |

- 截圖 22 張（桌機 1200、手機 390）：收合的儀表板、總覽表（預設、排序後展開一列、手機往右捲）、三種卡展開（有長歷史的 00646、黃金存摺台幣、黃金存摺人民幣）、名詞解釋展開（指標格、總覽表）、匯率卡的位置細節、條塊卡、分析分頁的風險表／成本區／相關。
- 對外請求 0（測試與量測全部打 127.0.0.1）；台銀 0；排程與 workflow 一字未改；隱私掃描（通用樣式、禁用鍵名、兩份設定檔的鍵名、加鹽 HMAC 的具名字串）與擋字串綠。

**怎麼退回**

```bash
git log --oneline stopA1-7 -1                     # 看標籤指到哪個 commit
# 合併前：分支還沒進 main，不必退；不要了就不合併
git revert -m 1 54dd3f9 && git push                # 合併後：退整個 A1-7（含驗收後的修正）
```

退回後：卡片的圖示列、指標格的名詞、分析分頁的總覽表與各區的白話都消失，儀表板回到「展開分析才抓 risk／cost」；`cost.json` 的折溢價摘要少掉 `p25Pct`／`p75Pct`（目前本來就還沒有）。資料檔不受影響。

### 驗收後的修正：六件裁決（2026-10-01；tag `stopA1-7` 之後的 commit，同一個合併；tag 不動）

**裁決與處理**

| # | 上面「六件要請你過目的事」 | 裁決 | 處理 |
|---|---|---|---|
| 1 | `analyze.py` 多輸出折溢價的第 25／75 百分位 | 接受 | 不必改 |
| 2 | 折溢價的狀態以「確定」口徑為主、預估並列在細節 | 批准（同時是 A1-4 的口徑裁決） | 不必改 |
| 3 | 摺疊區的小字改成真的 | 批准 | 不必改 |
| 4 | `js/app.js` 那一個價格名稱只在那個檔豁免 | **不要豁免，改字**——例外清單不要開始累積 | 條塊卡那句說明裡的價格名稱，改成台銀牌價欄位的正式名稱（「本行…」那一欄，本來就在例外清單裡）；守門拿掉為這個檔開的例外 |
| 5 | 自己定的四條 | 批准，補一條：成本「不適用」的標的圖示不畫，但展開的細節要列出靜態費用表裡它的項目——不適用是沒有動態成本，不是沒有成本 | 總覽表展開的細節多一段「固定的費用」 |
| 6 | S&P 500 指數「最常同方向」的是它自己的總報酬版本 | 兩者互相排除在「最同向」候選之外，取下一個；文件註明、加測試與突變 | 卡片摺疊區與分析分頁「每個標的一句」都取下一個 |

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `js/app.js` | 條塊卡「比存摺貴」那句說明、歷史還不夠時圖表下面那句說明，與同一段的一行註解，共三處價格名稱改成牌價欄位的正式名稱。數字、算法、版面都沒有變 |
| `scripts/test_analysis_guards.py` | 拿掉只給 `js/app.js` 的那一個例外與擋字串函式的「額外例外」參數（現在每個檔案用同一份例外清單）；多一條測試：舊的寫法照擋、擋字串函式不收任何額外例外、例外清單維持 9 個 |
| `js/card-analysis.js` | ① `SAME_THING`（目前一組：`gspc`／`sp500tr`）：挑「最同向」時把同一個東西的另一個版本排除，取下一個；「最不相關」與「反向最強」不受影響。② 成本「不適用」的面向多帶 `facts`：靜態費用表裡這個標的的項目（名稱、數值、出處標籤、查核日期）；是一個百分比的才有白話行，分級費率之類的只列原文、不硬套白話。細節多一個小標「固定的費用（不隨時間變動，所以沒有狀態）」 |
| `js/analysis.js` | 總覽表算面向時把靜態費用表交進去（分析分頁本來就讀這個檔，不多請求）。儀表板的卡片不載靜態費用表（首屏之後仍然只多 5 個請求），所以這一段只出現在總覽表展開的細節 |
| `css/style.css` | 只新增 `.asp-facts-title` 一條 |
| `scripts/test_card_analysis.html`／`_js.py`、`scripts/test_aspects.html`／`_js.py`、`scripts/test_analysis_page.html`／`_js.py` | 卡片分析 9 → 10 題（同一個指數的兩個版本不互相當最同向）；面向 15 → 16 題（不適用仍列出固定費用：有項目的列出、沒有項目的不印小標、分級費率不印白話行）；分析分頁 38 → 39 題（總覽表不適用那一列的細節、相關句的雙胞胎） |
| `docs/ANALYSIS.md` | 5.9 註明 S&P 500 與總報酬版本不互相當「最同向」；5.11「不適用」補一段：不是沒有成本、細節列靜態費用、卡片為什麼看不到這一段 |
| 各 HTML | `bump_assets.py` 版本 20261001-1 |

沒有動的：`scripts/analyze.py`、`.github/workflows/`、`data/schedule.json`、`scripts/fetch_data.py`、`scripts/report.py`、`js/indicators.js`、任何資料檔。對外請求 0；台銀 0。

**怎麼驗的**

- 單元測試 **540 條全綠**（537 → 540：上表三組各多一題；守門多一條）。A1-5 的燈號 fixture 仍綠。
- 首屏前後的請求數重量：首屏 23、之後 5、點開一張卡再展開「分析」後總數 28，跟 tag 那一版一樣。
- **改前改後比對重做**（改前仍是分支起點 24c737e）。DOM 逐行：合計少了 99 行、多了 5145 行（tag 那一版是 97／5134；多出來的是條塊卡改字的那兩行與總覽表多的固定費用）。文字層：

  ```
  合計：改前 2596 段字，改後少了 11 段
    9 段：每張展開的卡各一次的「風險、相關、成本；展開才讀取」（裁決 3 批准的改字）
    2 段：條塊卡「比存摺貴」那句說明，儀表板與條塊卡展開各一次（裁決 4 的改字；同一句換了價格名稱，數字沒變）
  ```

  除了這兩句改字，改前的每一段字改後都還在。
- **突變對照組 81 組全部符合預期**（上面 73 組重跑仍然全部符合，基準變成 540 條綠；這一段新增 8 組）：

  | 改壞的方式 | 結果 |
  |---|---|
  | V1 S&P 500 與它的總報酬版本又互相當「最同向」（互相排除被拿掉）→ 卡片摺疊區 | 1 條紅：test_same_index_in_two_versions_is_not_its_own_most_aligned |
  | V2 同上 → 分析分頁「每個標的一句」 | 1 條紅：test_correlation_one_sentence_per_asset |
  | V3 不適用的細節不列固定費用 → 面向的離線測試 | 1 條紅：test_not_applicable_still_lists_the_fixed_costs |
  | V4 同上 → 總覽表展開的那一列 | 1 條紅：test_overview_not_applicable_row_lists_fixed_costs |
  | V5 總覽表沒有把靜態費用表交給面向的判定 | 1 條紅：test_overview_not_applicable_row_lists_fixed_costs |
  | V6 分級費率（不是一個數字）下面被印成「資料不足」 | 1 條紅：test_not_applicable_still_lists_the_fixed_costs |
  | V7 `js/app.js` 那個價格的名字改回舊的寫法 → 守門的擋字串（沒有例外） | 1 條紅：test_no_judgement_words_in_analysis_files |
  | V8 守門又開了一個例外（把舊的寫法加進例外清單） | 1 條紅：test_no_file_has_an_exemption_of_its_own |

- 截圖 23 張（多一張：總覽表展開台積電那一列——成本寫「不適用」、細節列出證券交易稅等固定費用）；其餘 22 張用修正後的程式重拍。
- 排程與 workflow 一字未改；隱私掃描與擋字串綠。

**怎麼退回**

```bash
git revert --no-edit stopA1-7..feat/stopA1-7       # 合併前：只退這一段修正，回到 tag 那一版
git revert -m 1 54dd3f9 && git push                 # 合併後：修正跟 A1-7 在同一個合併裡，要退就整個 A1-7 一起退
```

---

## 2026-09-29 · 分析系列 A1-6 人民幣補齊＋「52 週」名符其實＋換匯助手＋「一眼看懂」（標籤 `stopA1-6`；2026-09-30 合併 c3c24ba）

**合併紀錄（2026-09-30）**

- 合併 commit **c3c24ba**（`--no-ff`；第一個 parent 是 main 的 95b4f92，第二個是分支的 55e24d6）。合併在另一個暫時的 worktree 做，主目錄留在 main、排程照跑。
- 衝突只有四個分析輸出檔（`data/analysis` 的 status／risk／decompose／cost）：main 上的是舊程式每天 15:30 算的，分支上的是 9/27 的種子。兩邊都不拿——改在沙盒用「合併後的程式＋main 最新的資料」真的跑一次 `analyze.py --slot review`，拿它的產出當新種子：結束碼 0、對外請求 3 次（人民幣週線補最近幾週、美元兌人民幣週線補最近幾週、證交所那一檔）；其餘 11 條長歷史週一已經補過、這次不必抓。
- 匯率日線兩個檔沒有衝突：9/25 中秋節、9/28 教師節補假，台銀沒有掛牌，main 從分支開出去之後沒有新的匯率點；合併後各 400 點（2025-02-13～2026-09-24），日期由舊到新、沒有重複。
- 合併後的樹上全套測試 481 條全綠。

**先講四件跟原本預期不一樣的事**

1. **歷史模擬的主要比較比不出差別。** 裁決定的主要比較是「B 加期限保底、期限＝視窗結束、總預算跟 A 一樣」。總預算＝月預算 × 月數的時候，保底（剩餘 ÷ 剩餘月數）每個月都剛好等於月預算，規則表給的比例最高也只是 100%，所以 B 每個月換的跟 A 一模一樣——76 個視窗全部平手，兩個門檻當然都沒過，裁決是「固定分批」。這是算術上必然的結果，不是資料的結論。另外算了兩組對照（所需步調是月預算的 75%、50%，規則才有挪動的空間）：B 換得比較便宜的視窗有 71.1%、73.7%，但中位數改善只有 0.104%、0.338%，都不到 0.5% 的門檻——所以不管用哪一個口徑，結論都是固定分批。對照只列出來，不進裁決。**（驗收裁決，2026-09-29：錯在比較的定義，不在資料——改成「預算池」模型重跑，見本節最後的「驗收後的修正」。下面「歷史模擬的結果」那張表與這兩組對照是舊模型的，留作紀錄。）**
2. **匯率兩張卡改前寫的不是「52 週」，是「近 7 個月」；條塊卡根本沒有區間位置那一塊。** 舊程式在資料不滿一年時寫「近 N 個月」（天數 ÷ 21 四捨五入），沒有謊稱 52 週。條塊卡展開只有走勢圖與一句「本站自 2026-08-31 起累積…共 12 個交易日」，沒有標題可以改，改前改後的 DOM 一行都沒變。
3. **匯率日線回補之後，兩張匯率卡的視窗從 145 天變成完整的 252 天，百分位跟著變；人民幣卡的燈號從「中性」變成「相對高檔區」。** 這是資料變完整造成的（人民幣一年內的低點 4.252 在 2025-09，舊的 145 天視窗看不到），燈號的算法一個字沒改（A1-5 釘住的 fixture 仍綠）。美元卡第 38 → 第 72 百分位，仍是「中性」。（驗收裁決：接受——燈號變化來自資料補齊，算法未改。）
4. **「一眼看懂」有兩個門檻是這一輪自己定的**（裁決只給了狀態詞，沒給數字）：成本相對自己一年的中位數 ±一成、風險的 1 年波動相對 5 年波動 ±兩成。位置的 40／60 是裁決給的。規則句永遠印在圖示旁邊，要改只改 `js/plain.js` 一個地方。（驗收裁決：兩個門檻與保底月初結算都批准。）

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `scripts/probe_analysis_sources.py`、`scripts/test_probe_analysis.py` | 探測多一組 `fx`：F-10（人民幣 2006 年起整段）、F-11a／F-11b（美元、人民幣最近約 400 個營業日）、Y-17（美元兌人民幣週線 `CNY=X`）。`probe-analysis.yml` 一字未改 |
| `scripts/analyze.py` | 週線長歷史的對象從「美元」改成「所有經 FinMind 取得的匯率」，人民幣 −1 的缺值列剔除並在檔頭記筆數；多一條只給拆解用的序列 `usdcny`（不進風險表與相關矩陣）；`cost.json` 多 `goldSpreadCny`（人民幣存摺的價差，跟台幣那張同一個算法）；`decompose.json` 多 `cny`（人民幣對台幣的變動拆成兩塊）；新的 `data/analysis/fx.json`：百分位、距 1 年低點高點、即期與現鈔的價差、分批規則表、歷史模擬與裁決。歷史模擬只在週一重算 |
| `scripts/publish.py`、`scripts/test_publish.py` | 雲端的擁有清單加 `data/analysis/fx.json` 與 `data/history-long/usdcny.json`（人民幣的長歷史是雲端資產、自動列入） |
| `scripts/backfill_fx_history.py`、`scripts/test_backfill_fx.py`（新） | 匯率日線一次性回補：只增不改、重疊區逐日比對、任何一筆差超過 0.3% 就停下來不寫檔、新補的點標 `dateSource=finmind`、補完只留最近 400 點 |
| `data/history/fx_usd.json`、`data/history/fx_cny.json` | 來源各有 262 個更早的日期（2025-02-04 起）；檔案上限 400 點，所以各留下最近的 255 個（2025-02-13～2026-02-26）。原本的 145 點一個欄位都沒動 |
| `data/history-long/fx_cny.json`、`data/history-long/usdcny.json`（新）、`data/analysis/*.json` | 種子：2026-09-27 23:26 在 worktree 的沙盒副本實跑產生（3 個對外請求）；`fx.json` 在 2026-09-29 用最終版程式離線重算一次（0 個請求，數字與 9/27 完全相同，只有回測的兩句說明改成白話） |
| `js/indicators.js` | 多匯出 `FULL_YEAR_DAYS`（227）與四個只管文字的函式 `windowStart`／`windowName`／`windowSince`／`windowLabel`／`signalRule`；`rangePosition` 的 `full` 改用同一個常數（結果相同）。`positionSignal`、`computeAll` 的輸出一個字沒變 |
| `js/app.js` | 區間位置的標題、規則句、燈號的提示文字改成向 `js/indicators.js` 要名稱（自己不再判斷）；要抓 `cost.json` 的卡加人民幣存摺 |
| `js/card-analysis.js` | 人民幣存摺卡顯示自己的存摺價差；人民幣匯率卡多一個「換匯助手 →」入口（連到 `analysis.html#fx`） |
| `js/plain.js`（新） | 三態狀態（位置、成本、風險）、圖示、規則句、白話模板；資料不足一律輸出「資料不足」。純函式 |
| `js/glossary.js`（新） | 11 個名詞的一句話定義；點一下展開、再點一下收起 |
| `js/fxplan.js`（新） | 私人設定的讀寫格式、驗證（每一筆已換紀錄的匯率必填）、本月試算（兩種做法都算、保底、取較大者、本月已換的扣一次）。設定檔的鍵名只在這一檔 |
| `js/analysis.js`、`analysis.html` | 新的「換匯助手」區（放在分析狀態的下面）：一眼看懂三格 → 位置 → 換匯成本 → 規則表 → 歷史模擬 → 我的換匯設定與本月試算 → 固定註記兩句；拆解多人民幣那一段、成本多人民幣存摺的價差；開頁多讀一個 `fx.json`；從卡片帶 `#fx` 進來會捲到換匯助手 |
| `css/style.css` | 只新增 `.glance*`、`.plain-line`、`button.term`、`.term-def`、`.ana-linkrow`、`.ana-link`，不改既有選擇器 |
| `scripts/test_plain.html`／`test_plain_js.py`、`scripts/test_fxplan.html`／`test_fxplan_js.py`（新） | 白話層 7 題＋接線 4 條；換匯設定 7 題 |
| `scripts/test_analysis_page.html`／`_js.py`、`scripts/test_card_analysis.html`／`_js.py`、`scripts/test_indicators.html`／`_js.py` | 分析分頁 18 → 28 題（換匯助手 10 題）＋接線 1 條；卡片 7 → 9 題；指標多 7 條視窗名稱的測試（A1-5 的 30 組 fixture 原封不動） |
| `scripts/test_analysis_guards.py` | 掃描清單加 10 個新檔；擋字串多三個詞（連同原有的一個，「呈現原則」裡那一句四個詞的列舉是唯一的豁免）；隱私樣式多「預算／已換／目標總額／目標金額後面直接接數字」；資料檔禁用鍵名多 7 個；換匯設定檔的鍵名只准在 `js/fxplan.js`；離線產出的 `fx.json` 也掃 |
| `docs/ANALYSIS.md`、`README.md` | 5.1／5.2／5.3／5.5／5.9 補人民幣；新增 5.10 匯率與換匯助手、第 6 節「呈現原則」；「下一步」改成第 7 節並記 A1-7 的規格 |
| 各 HTML | `bump_assets.py` 版本 20260929-1 |

**怎麼驗的**

- 單元測試 **472 條全綠**（`python -m unittest discover -s scripts -p "test_*.py"`；頁面測試用 Chrome）。A1-5 的燈號 fixture 仍綠。
- **探測**（run 36328892056，2026-09-27 23:15，4 個請求，全部可用）：

  | 列 | 內容 | 結果 |
  |---|---|---|
  | F-10 | FinMind 人民幣 2006 年起 | 5131 列，其中 1738 列是 −1（缺值）；有效資料 2013-01-02～2026-09-24 |
  | F-11a | FinMind 美元最近約 400 個營業日 | 407 列，自 2025-02-04 |
  | F-11b | FinMind 人民幣最近約 400 個營業日 | 407 列，自 2025-02-04 |
  | Y-17 | Yahoo `CNY=X` 週線 | 2001-06-25～2026-09-27，1289 點，幣別 CNY，30 個空值 |

- **日線回補**（2026-09-27，2 個請求）：

  | 幣別 | 重疊的日子 | 完全一致 | 不一致 | 超過 0.3% | 來源有的更早日期 | 補完（上限 400 點） |
  |---|---|---|---|---|---|---|
  | 美元 | 145 天 | 145 天 | 0 筆 | 0 筆 | 262 個（2025-02-04～2026-02-26） | 400 點（2025-02-13～2026-09-24），其中新補 255 點 |
  | 人民幣 | 145 天 | 145 天 | 0 筆 | 0 筆 | 262 個（2025-02-04～2026-02-26） | 400 點（2025-02-13～2026-09-24），其中新補 255 點 |

- **沙盒實跑**（worktree 的副本裡跑 `analyze.py --slot review`，真倉庫不碰）：3 個對外請求（人民幣週線、美元兌人民幣週線各整段一次，外加淨值那一個），結束碼 0；風險矩陣 12 個序列（沒有 `usdcny`）。
- **歷史模擬的結果（舊模型，已被「驗收後的修正」取代，留作紀錄）**（人民幣，36 個月的視窗 76 個：2017-07～2023-10 起算；決策點 111 個）：

  | 比較 | B 換得比較便宜的視窗 | 平手 | 中位數改善 | 最差 | 最好 | 純 B 沒換完預算的視窗 | 進裁決？ |
  |---|---|---|---|---|---|---|---|
  | 主要比較：總預算＝月預算 × 36 個月 | 0.0% | 100.0% | 0.000% | 0.000% | 0.000% | 100.0% | 是 |
  | 對照：所需步調是月預算的 75% | 71.1% | 11.8% | +0.104% | −0.677% | +0.511% | 63.2% | 否 |
  | 對照：所需步調是月預算的 50% | 73.7% | 0.0% | +0.338% | −2.045% | +1.693% | 39.5% | 否 |

  裁決：**預設顯示固定分批**（門檻：B 換得比較便宜的視窗 ≥ 55% 而且中位數改善 ≥ 0.5%，只看主要比較）。純 B（不保底）一般只花掉 58.0% 的預算，它的平均匯率中位數 4.37983、同一批視窗 A 是 4.41583——花的錢比較少，不能直接比。
  **這 76 個視窗逐月往後移、彼此大量重疊，不是獨立樣本；勝率的參考價值要打折。**
- **改前改後 DOM 比對**（同一個假「現在」；版本號、隨機的漸層 id、快取參數正規化之後，一個標籤一行）：
  - 只換程式、資料不動：儀表板 706 行裡 2 行改字（兩張匯率卡燈號的提示文字）；展開的卡——條塊、人民幣存摺、台幣存摺、00646 都是 0 行不同；美元卡 3 行改字；人民幣卡 3 行改字＋6 行新增（「換匯助手 →」）。分析分頁 1 行改字（網頁描述）＋40 行新增。沒有任何一行是單純被拿掉的。
  - 程式＋資料都換：另外多出資料造成的差異（匯率卡 145 天 → 400 天、百分位與最低價、人民幣卡的燈號；人民幣卡與人民幣存摺卡的分析區從「這個標的目前沒有分析項目」變成實際的列）。
- **突變對照組 48 組全部符合預期**（1 組基準綠、47 組紅；改壞 → 只跑指定的測試 → 必須紅 → 還原）：

  | 改壞的方式 | 結果 |
  |---|---|
  | M1 回測偷看未來（百分位的視窗往後多拿 52 根） | 1 條紅 |
  | M2 規則表對應改壞（< 20% 給 60%） | 1 條紅 |
  | M3a／M3b 期限保底拿掉（回測；瀏覽器的本月額度） | 5 條紅；3 條紅 |
  | M4a／M4b 現鈔與即期欄位對調（fx.json；頁面上兩欄放反） | 1 條紅；1 條紅 |
  | M5a～M5d 月預算或已換金額出現在公開輸出、DOM 屬性、表單 id、公開的測試檔 | 2 條紅；1 條紅；3 條紅；1 條紅 |
  | M6a～M6d 資料不到門檻仍顯示「52 週」（門檻改 10；標題寫死；名稱寫死；fx.json 的門檻改 10） | 5 條紅；1 條紅；2 條紅；3 條紅 |
  | M7a～M7c 價差公式改壞（人民幣存摺；卡片拿錯那一張；匯率） | 3 條紅；2 條紅；1 條紅 |
  | M8 既有燈號邏輯被改（門檻 25 改 30） | 1 條紅（A1-5 的 fixture） |
  | P1 圖示沒有並列狀態詞 | 3 條紅 |
  | P2 圖示沒有印規則 | 2 條紅 |
  | P3a～P3c 出現那四個詞（狀態詞；文件換一種寫法；頁面措辭） | 7 條紅；1 條紅；3 條紅 |
  | P4 白話模板遇到資料不足輸出空字串 | 4 條紅 |
  | P5 顯示面向計數 | 1 條紅 |
  | P6 位置的門檻跟印出來的規則不一致 | 2 條紅 |
  | B1～B3 回補把重疊的日子當新增、拿掉 0.3% 檢查、覆寫既有的點 | 2 條紅；1 條紅；1 條紅 |
  | F1～F4 匯率不填也放行、本月已換扣兩次、B 的比例乘錯、設定檔多一個日期戳欄位 | 1 條紅；1 條紅；3 條紅；2 條紅 |
  | D1～D4 裁決門檻改鬆、視窗重疊那一句拿掉（fx.json／頁面）、每天都重算、沒過門檻仍顯示 B | 1 條紅；1 條紅／1 條紅；1 條紅；1 條紅 |
  | C1 「換匯助手 →」入口拿掉 | 1 條紅 |
  | G1／G2 存檔的 commit 訊息帶時間戳、金額印到主控台 | 1 條紅；1 條紅 |
  | K1／K2 名詞解釋少一個詞、儀表板首屏多載白話層 | 1 條紅；2 條紅 |
  | L1 週線長歷史只抓美元 | 3 條紅 |
  | X1／X2 人民幣拆解公式改壞 | 1 條紅；1 條紅 |
  | U1 fx.json 沒列進雲端的擁有清單 | 1 條紅 |

- 儀表板首屏維持 7 個靜態檔（白話層與名詞解釋這一輪只掛在分析分頁）；分析分頁多載 3 支 JS、多讀 1 個 JSON。
- 台銀請求 0 次；排程、workflow 的觸發與時刻一字未改；隱私掃描與擋字串綠；公開倉庫裡沒有任何真實的預算、目標、已換金額或期限。

**怎麼退回**

```bash
git revert --no-edit e3d2c5c..stopA1-6          # 合併前：在分支上把 A1-6 的全部 commit 反轉
git revert -m 1 c3c24ba && git push              # 合併後：退整個 A1-6（2026-09-30 合併）
```
退回後換匯助手、人民幣的分析項目與「近 n 個交易日」的寫法消失，卡片回到「近 N 個月」；私人倉庫裡的 `fx-plan.json` 不受影響（公開倉庫從來沒有它）。
匯率日線那兩個檔會回到 145 點——退回之後雲端每天照常往後追加，不會壞。

### 驗收後的修正：回測改成「預算池」模型（tag `stopA1-6` 之後的 commit，同一個合併；tag 不動）

**為什麼改**：第一版的主要比較是「規則比例 × 月預算、保底＝剩餘 ÷ 剩餘月數」。總預算＝月預算 × 月數時保底每個月都等於月預算，而規則比例最高也只有 100%，B 永遠只能等於 A——這個比較沒有意義。驗收裁決改成預算池：沒換的錢累積起來，便宜時一次多換。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `scripts/analyze.py` | 新的 `fx_pool_quota`（本月額度＝max(規則比例 × 池子, 保底)，不超過池子）與 `fx_pool_plan`（每個月先把月預算放進池子，再換掉本月額度）；`fx_backtest` 的 B 改成「預算池＋期限保底（池子 ÷ 剩餘月數，期限＝視窗結束）」，純 B 改成「規則比例 × 池子、不保底」；結果多「B 在期限前換完的視窗比例」與 A／B 平均匯率的中位數；拿掉舊模型的兩組對照；結果裡記模型名稱，沿用上一次的結果之前先核對，模型不同就重算 |
| `js/fxplan.js` | 本月試算改用預算池：池子＝從計畫起始月累積的預算 − 這段期間已換的台幣；規則額度＝比例 × 池子；保底＝池子 ÷ 剩餘月數，有目標總額時再跟目標那一半比取較大者；本月額度不超過池子。私人設定檔多一個欄位（計畫起始月，必填）。有期限就有保底（不再要求同時有目標） |
| `js/analysis.js` | 本月試算的表改成：預算池（月初）、固定分批、規則額度、保底、本月額度、本月已換、本月還沒換的額度、預算池（現在）；表單多一格計畫起始月（新的設定檔先帶這個月）；回測表只剩主要比較一列，純 B 另列一段；規則表寫明比例是對預算池算的 |
| `js/plain.js`、`js/glossary.js` | 白話那一句改成「規則額度是預算池的 X%」；名詞解釋多「預算池」 |
| `scripts/test_analyze.py`、`scripts/test_fxplan.html`／`_js.py`、`scripts/test_analysis_page.html`、`scripts/test_plain.html` | 回測與本月試算的測試全部改成預算池的版本（見下面的對照組）；換匯設定 7 → 9 題 |
| `scripts/test_analysis_guards.py` | 設定檔鍵名清單與資料檔禁用鍵名加新欄位；隱私樣式加「預算池／池子後面直接接數字」 |
| `data/analysis/fx.json` | 種子用新模型離線重算一次（0 個對外請求）；幣別那一段（位置、成本、規則表那一檔）與重算前完全相同 |
| `scripts/analyze.py`（第二次驗收回覆） | `fx_big_wins`：改善達到裁決門檻的視窗，各自找出單月換最多的那個決策日再按日期歸戶，結果寫在回測結果的 `bigWins`；回測結果多一個格式版本，沿用上一次的結果之前模型與格式都要對得上 |
| `js/plain.js`（第二次驗收回覆） | 新的白話模板：歷史模擬的結論那一句——勝率、中位數、跟換一次的即期價差比、贏得多的那幾次是不是同一次事件、所以預設哪一種；完全由數字決定，事件不只一次時照實說分散在幾個月份 |
| `js/analysis.js`（第二次驗收回覆） | 歷史模擬區在裁決的下面印那一句結論，並列出贏得多的視窗與它們大筆換匯的那一天 |
| `docs/ANALYSIS.md`、`README.md` | 5.10 改寫成預算池模型，並記下舊模型為什麼比不出差別；補「贏得多的視窗來自哪裡」 |

**一個沒有照字面做的地方（請驗收時確認）**：裁決寫「本月已換自然從池子扣掉，不再需要另外扣一次」。照字面做的話，規則額度＝比例 ×「扣掉本月已換之後的池子」——換完本月額度再回來看頁面，它會叫人把剩下的池子再乘一次比例，一直換下去。所以本月額度改用「月初的池子」算（這個月的預算已放進去、這個月換的還沒扣），這個月已經換的再從額度裡扣一次；頁面同時印出「本月還沒換的額度」與「現在的池子」。這跟回測的做法一致（每個月一個決策點、用換之前的池子算），也跟已批准的「保底月初結算」一致。

**第二次驗收回覆（2026-09-30）**：新的回測摘要表通過，裁決「固定分批」照實顯示。「月初的池子」的做法接受、不照字面；頁面同時印「本月還沒換的額度」與「現在的池子」。三個細節全部批准——固定分批時本月額度＝max(月預算, 保底) 且不超過池子；計畫起始月以前的紀錄不扣池子、但算進已換人民幣並提醒；舊模型的兩組對照拿掉；計畫起始月必填、有期限就有保底。另外要求把「改善大的視窗全部押在同一天」寫進頁面的歷史模擬區（見下表最後三列）。

**怎麼驗的**

- 單元測試 **481 條全綠**。A1-5 的燈號 fixture 仍綠。
- **新模型的結果**（人民幣，36 個月的視窗 76 個：2017-07～2023-10 起算；決策點 111 個，2017-07-07～2026-09-04；2026-09-29 離線重算）：

  | 比較 | B 換得比較便宜的視窗 | 平手 | 中位數改善 | 最差／最好 | B 在期限前換完的視窗 | 平均匯率的中位數（A／B） |
  |---|---|---|---|---|---|---|
  | 主要比較：B（預算池＋期限保底）對 A（每月固定換一個月預算）；總額一樣 | 89.5% | 0.0% | +0.089% | −0.063%／+1.244% | 100.0% | 4.41583／4.39674 |

  純 B（不保底）：沒換完預算的視窗 77.6%，一般只花掉 95.9% 的預算；它的平均匯率中位數 4.39119，同一批視窗 A 是 4.41583——花的錢比較少，不能直接比。
  **裁決：預設顯示固定分批。** 兩個門檻只過了一個：B 換得比較便宜的視窗 89.5%（≥ 55%，過），中位數改善 0.089%（≥ 0.5%，沒過）。
  **這 76 個視窗逐月往後移、彼此大量重疊，不是獨立樣本；勝率的參考價值要打折。** 具體來說：改善 ≥ 0.5% 的視窗有 16 個，全部是 2022-07 以後起算的，而且它們的大額換匯都落在同一天——2025-05-02（人民幣兌台幣一個月內從 4.570 掉到 4.276）。也就是同一次事件被算了 16 次。其餘 60 個視窗的改善在 −0.063%～+0.5% 之間；8 個變差的都是 2019 年起算的。
  頁面的歷史模擬區用一句白話講這件事（由程式照數字產生，不是寫死的）：「歷史上依位置分批在大多數期間（89.5%）略勝，但中位數只多 0.09%，比換一次的價差（1.06%）還小；贏得多的那 16 個期間（便宜 0.5% 以上），大筆換匯都落在同一次事件（2025-05），等於同一件事被重複算了 16 次。所以預設顯示固定分批。」
- **突變對照組重跑 67 組全部符合預期**（1 組基準綠、其餘改壞都紅）。跟回測模型、本月試算、歷史模擬那一句有關的：

  | 改壞的方式 | 結果 |
  |---|---|
  | M1 回測偷看未來（百分位的視窗往後多拿 52 根） | 2 條紅 |
  | D1 裁決門檻改鬆（中位數改善 0.5% 改 0.1%） | 2 條紅 |
  | M3a 期限保底拿掉（回測裡的 B 不保底） | 5 條紅 |
  | M3b 期限保底拿掉（瀏覽器的本月額度只看預設做法） | 5 條紅 |
  | M9a 本月額度超過池子（瀏覽器：把上限拿掉） | 2 條紅 |
  | M9b 本月額度超過池子（回測：把上限拿掉） | 1 條紅 |
  | M10a 規則比例乘月預算而不是乘池子（回測） | 3 條紅 |
  | M10b 規則比例乘月預算而不是乘池子（瀏覽器） | 5 條紅 |
  | M11a 池子不累積（回測：每個月只有一個月預算） | 4 條紅 |
  | M11b 池子不累積（瀏覽器：永遠只有一個月預算） | 5 條紅 |
  | M12 換完本月額度之後，用剩下的池子再乘一次比例 | 1 條紅 |
  | M13 計畫開始以前換的也從池子扣 | 1 條紅 |
  | F2 目標那一半的保底不以月初為準（本月已換的被扣兩次） | 1 條紅 |
  | F3 B 的比例乘錯（永遠用 100%） | 4 條紅 |
  | F4 設定檔多一個日期戳欄位（asOf） | 2 條紅 |
  | F5 計畫起始月不填也放行 | 1 條紅 |
  | F6 表單欄位用新鍵名當 id（計畫起始月） | 3 條紅 |
  | D3 回測每天都重算（只在週一重算的規則拿掉） | 2 條紅 |
  | D5 不核對模型就沿用上一次的回測結果 | 1 條紅 |
  | D6 純 B 的沒換完比例不顯示在頁面上 | 1 條紅 |
  | S1 不管資料、一律說是同一次事件 | 2 條紅 |
  | S2 「贏得多」的門檻用錯（用 0 當門檻） | 1 條紅 |
  | S3 歸戶時不看日期（全部算成第一個視窗的那一天） | 1 條紅 |
  | S4 單月換最多的那一天取錯（永遠取第一個月） | 1 條紅 |
  | S5 頁面不印歷史模擬的那一句結論 | 1 條紅 |
  | S6 中位數跟一次價差比的方向寫反 | 1 條紅 |
  | D7 格式版本不核對就沿用（舊的快取沒有「贏得多的視窗來自哪裡」） | 1 條紅 |

- 對外請求 0；排程與 workflow 一字未改；隱私掃描與擋字串綠。

**怎麼退回**

```bash
git revert --no-edit stopA1-6..feat/stopA1-6      # 合併前：只退這一段修正，回到 tag 那一版（舊模型）
git revert -m 1 c3c24ba && git push              # 合併後：修正跟 A1-6 在同一個合併裡，要退就整個 A1-6 一起退
```

---

## 2026-09-26 · 分析系列 A1-5 儀表板整合（第一版）（標籤 `stopA1-5`；等驗收後合併）

**先講一件出事的：** A1-3 的文件腳本把 `docs/ANALYSIS.md` 弄壞了——算第 6 節的切片時，終點找到第 2 節那句頁尾，切片變成空字串，`str.replace("", 新段落)` 把新段落塞進每一個字元之間，整份公開方法文件變成 24 MB（120,955 行），並隨 A1-3 的合併（6292af2）上線；A1-3 的測試沒抓到（守門只掃判斷用語，檔案「乾淨」）。2026-09-25 晚上發現，已直接在 main 修復（commit 2520c18：從 A1-2 合併後的版本重建、用「錨點必須剛好出現一次」補回 A1-3 的段落）。教訓：切片與 replace 的錨點一律要斷言剛好出現一次，空字串當 old 會塞遍全檔。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `js/card-analysis.js`（新） | 純函式：`facts(asset, risk, cost)` 從 risk.json／cost.json 挑出這一張卡的事實；`render(facts)` 畫成幾行小表。風險：年化波動 1／5 年、最大回檔（高點、低點、回到高點的日期）、目前距高點＋小橫條（刻度 0 到該標的歷史最大回檔，顏色中性）；相關：最同向（r 最高）、最不相關（絕對值最接近 0）、反向最強（r < −0.3 才顯示）；成本有才顯示：00646 追蹤差（主口徑 3 年年化）、折溢價（預估／確定各一筆，累積不到 20 個交易日標「累積中 n/20」，滿了才顯示中位數）、存摺價差、條塊各規格溢價。每一列都有資料標籤與資料日期；橫條的週線日期與卡片上方的日線報價日期並列印出。沒有週線長歷史的卡寫「不在相關矩陣」、只列成本；什麼都沒有的卡寫「這個標的目前沒有分析項目」 |
| `js/app.js` | 卡片展開後的 body 最下面多一個預設收合的「分析」摺疊區（`<details class="ana">`）；第一次展開才抓 `data/analysis/risk.json`（需要成本項的四張卡再抓 `cost.json`），抓過存在 `state.analysis`；開頁時什麼都不抓。其餘一行不動 |
| `index.html`、`history.html`、`records.html`、`settings.html` | 導覽列加「分析」；首頁多載 `js/card-analysis.js`（首屏靜態檔 6 → 7）；首頁頁尾那個舊連結改成分析分頁 |
| `analysis.html`（新）、`js/analysis.js`（由 `analysis-debug.js` 改名） | 分析分頁：狀態列、風險總表可按欄排序（`sortableTable`／`sortTable`，資料不足與「—」永遠排最後）、相關矩陣色階（`corrColor`：負相關藍、接近 0 透明、正相關橙；格內數字才是訊息）＋圖例、成本、拆解、集中度、試算（同一套 JS 只換掛載點）；手機上風險總表與矩陣整張橫向捲動、矩陣第一欄固定 |
| `analysis-debug.html` | 改成只做跳轉的小頁（`meta refresh`＋`location.replace`，留一句「此頁已搬到分析分頁」），不載任何程式 |
| `css/style.css` | 只新增 `.ana*` 規則（摺疊區、列、標籤、橫條、手機單欄），不改既有選擇器 |
| `scripts/fixtures/indicators_signal.json`、`scripts/test_indicators.html`、`scripts/test_indicators_js.py`（新） | 燈號釘住：fixture 是在動任何前端程式**之前**用 main 的 `js/indicators.js` 對合成序列產生的（30 組、三種燈號都有），之後每次重算逐值比對 |
| `scripts/test_card_analysis.html`、`scripts/test_card_analysis_js.py`（新） | 7 題：展開有內容、每列有四種標籤之一與日期、橫條刻度與兩個日期、相關三條規則、四張沒長歷史的卡、20 天中位數規則、沒有判斷用語與加總數字 |
| `scripts/test_analysis_page.html`、`scripts/test_analysis_page_js.py`（由 debug 測試改名） | 18 題（＋矩陣格數＝標的數平方與色階、風險表排序）；wiring：分析頁腳本順序與六段、五頁導覽列都有「分析」、跳轉頁會跳、首屏靜態檔釘 7 且 `boot()`／`loadHistories()` 不碰分析檔、README／ANALYSIS.md／首頁沒有「暫時頁」字樣 |
| `scripts/test_analysis_guards.py` | 掃描清單換成新檔名並加 `analysis.html`、`js/card-analysis.js`、三個新測試檔 |
| `docs/ANALYSIS.md`、`README.md` | 5.5 補 all_etf.txt 17:00 那一句、5.9 儀表板整合、「暫時頁」字樣清掉；README 檔案結構與進度 |
| 各 HTML | `bump_assets.py` 版本 20260925-3 |
| `scripts/test_analysis_guards.py`（驗收後、tag 之後的 commit，同一個合併） | docs/ 底下每個 .md 的大小上限：ANALYSIS.md 120 KB、CHANGELOG.md 512 KB、scheduler-setup.md 32 KB、其他 128 KB（各取當時實際大小的 5 倍左右：正常改一次不會長 5 倍，接近上限要有意識地調高）；掃描器有自己的對照組。A1-3 那種 24 MB 事故以後會被自動擋下 |

**怎麼驗的**

- 單元測試 **402 條全綠**（`python -m unittest discover -s scripts -p "test_*.py"`；頁面測試用 Chrome）。既有的 freshness 19 條照舊綠。
- **首屏請求數**（本機 http 伺服器＋瀏覽器實測，不含 HTML 本身）：改前 6 個靜態檔＋16 個 JSON＝22；改後 **7＋16＝23**，多的只有 `js/card-analysis.js`；開頁沒有任何 `data/analysis/` 請求，`decompose.json` 與 `history-long` 完全不載。
- **改前改後 DOM 比對**（`--dump-dom`，同一份資料、同一個假「現在」，把 `?v=` 與迷你走勢線每次隨機的漸層 id 正規化之後）：只有 4 行不同——導覽列多一行「分析」、`<script src="js/card-analysis.js">` 多一行、首頁頁尾那一行連結改字（1 刪 1 增）；儀表板 14 張卡的 DOM 與文字完全相同。diff 全文在驗收報告。
- 突變對照組（改壞 → 只跑指定測試檔 → 必須紅 → 還原）**16 組全部符合預期**（4 組基準綠、12 組紅）：

  | 改壞的方式 | 結果 |
  |---|---|
  | M1 把資料標籤拿掉 | 1 條紅 |
  | M2 把數字換成一個假的加總數字 | 2 條紅 |
  | M3 相關矩陣少畫一列 | 2 條紅 |
  | M4 懶載入改成首屏載入（boot 就抓 risk.json） | 1 條紅（第一版沒紅：檢查漏了大小寫，已改成不分大小寫） |
  | M5 既有燈號邏輯被改（門檻 25 改 30） | 1 條紅（釘住的 fixture） |
  | M6 距高點橫條刻度改錯（用 100% 當刻度） | 1 條紅 |
  | M7 「反向最強」門檻改成 0 | 1 條紅 |
  | M8 「最不相關」改成取最負的 | 1 條紅 |
  | M9 跳轉頁改成真的刪掉 | 1 條紅 |
  | M10 導覽列少了「分析」 | 1 條紅 |
  | M11 docs/ 塞一個超過上限的檔（ANALYSIS.md 尾端塞 130 KB） | 1 條紅 |
  | M12 大小上限的掃描器整個關掉 | 1 條紅 |

- 截圖（1200 與 390 寬）：改前／改後儀表板、分析分頁、矩陣在 390 寬的橫向捲動、展開的卡片三張（00646 有長歷史、黃金存摺只有價差、人民幣存摺「沒有分析項目」），見驗收報告。
- 對外請求 0；Python 與排程一字未改；隱私掃描與擋字串綠。

**怎麼退回**

```bash
git revert --no-edit 2520c18..stopA1-5          # 合併前：在分支上把 A1-5 的全部 commit 反轉
git revert -m 1 bc028ac && git push        # 合併後：退整個 A1-5（2026-09-26 合併）
```
退回後分析分頁與卡片的摺疊區消失、`analysis-debug.html` 變回原本的表格頁；資料檔不受影響。

---

## 2026-09-25 · 分析系列 A1-3 試算清單（標籤 `stopA1-3`；合併排在 A1-2 第二段驗收之後）

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `scripts/analyze.py` | 新增 `--adhoc 代號 --asset-class 類別 [--expense-ratio 值] --out 倉庫外目錄` 試算入口（`build_parser()`，參數名有測試釘住；`--slot` 在 adhoc 模式不用給）。三層結構性禁寫：`--out` 落在倉庫裡就在連網之前結束碼 2；adhoc 模式設 `WRITE_ROOTS`，`write_json`／`save_long`／`save_nav` 都先 `assert_write_allowed`，不在 out 底下就丟 `WriteRefused`；adhoc 的 `status.json` 也只寫到 out。算法沿用 risk.json 那一套：年化波動 1／5 年、最大回檔、目前距高點、對每個公開標的各算一次 3 年週報酬相關（列前三名；同代號在公開清單就略過不跟自己算）；上市未滿 3 年相關與 5 年波動寫資料不足；估值與折溢價一律資料不足；費用率標「使用者輸入」；固定稅務註記。便士：`meta.currency` 完全等於 `GBp` 才 ÷100 並記錄，`GBP` 不動。代號查無（Yahoo 404）明確失敗、不產檔。結果寫 `<out>/<代號>/<執行日>.json`（同一天重跑覆蓋）並更新 `<out>/index.json`（每個代號的最新檔與摘要數字） |
| `scripts/test_analyze.py` | 62 → 74 條：便士、英鎊與美元不動、`--out` 在倉庫裡連網前就擋、寫檔允許清單、查無不產檔、未滿 3 年、同日覆蓋、status 只到 out 且跑前跑後 `git status` 一樣、同代號略過、輸入檢查、介面釘住（含範本檔的四個參數、`persist-credentials: false`、`contents: write`、七類下拉）、正式模式仍要 `--slot`。fixture 代號一律 FAKE.* |
| `js/storage.js` | `listDir(path)`：contents API 對目錄回陣列，只留 name／type／path／sha；不存在回空陣列；非私人倉庫模式回 `entries: null` |
| `js/analysis-debug.js`、`analysis-debug.html` | 「試算」區：按一下先讀 `adhoc/index.json`（1 個請求）列表，點「看詳細」才讀那一檔；沒有 index 用 `listDir` 列目錄當備援（每個代號取檔名最新一筆，最多 20 個代號）；狀態：未設定／還沒有任何試算／有 index／備援清單／詳細／讀不到；固定稅務註記。代號只出現在瀏覽器裡 |
| `scripts/test_analysis_debug.html`、`scripts/test_analysis_debug_js.py` | 頁面檢查 13 → 16 項：有 index 的清單、無 index 的備援清單與空狀態、詳細頁（便士說明、使用者輸入標籤、相關前三名、資料不足原因、稅務註記） |
| `scripts/test_analysis_guards.py`、`scripts/sensitive_terms_hmac.json` | 17 → 20 條：公開 `.github/workflows/*.yml` 不得出現 `--adhoc`；fixture 代號要 FAKE 開頭；離線跑一次 adhoc、產出的檔也掃。具名字串掃描提速：HMAC 清單每筆多存 `cjk` 旗標（只是「有沒有中文字」），含中文的字串只對蓋到中文字的片段算；掃過的內容以雜湊記在鹽旁邊的 `scan-cache.json`（倉庫外），改過的檔才重掃——兩分多鐘變十秒 |
| `scripts/probe_analysis_sources.py`、`scripts/test_probe_analysis.py` | 探測加 `adhoc` 組：Y-16 用 ISF.L（iShares Core FTSE 100 UCITS ETF，倫敦掛牌；**格式探測用、非追蹤標的**）看 `meta.currency`；106 → 108 條 |
| `docs/adhoc-workflow.example.yml`（新） | 私人倉庫 invest-data 用的 workflow 範本：只有 `permissions: contents: write`；checkout 公開倉庫 main 唯讀、不另外給 token、`persist-credentials: false`；代號經環境變數傳、不拼進指令；結果 commit 訊息不含代號；查無代號時 workflow 紅、不產空結果 |
| `docs/ANALYSIS.md`、`README.md` | 5.8 試算清單、5.7 資料條款補一條、第 6 節改 A1-4（淨值回補）起；README 檔案結構、進度、「試算清單怎麼用」三步驟 |
| `index.html`、`history.html`、`records.html`、`settings.html`、`analysis-debug.html` | 只有 `bump_assets.py` 的版本號 |

**怎麼驗的**

- 單元測試 **384 條全綠**（`python -m unittest discover -s scripts -p "test_*.py"`；頁面測試用 Chrome）。
- 探測 adhoc 組在分支上真的跑了一次（`gh workflow run probe-analysis.yml --ref feat/stopA1-3 -f only=adhoc`，run 36118690062，2026-09-25 17:29 台北，1 個請求）：Y-16 可用，`meta.currency` 是 **`GBp`**、exchange LSE、最新值 1044.8 便士＝10.448 英鎊、926 根（2009-01-01 起）。台銀 0 次。
- 筆電真跑一次試算（在 worktree 裡、`--out` 指到倉庫外的暫存目錄）：`--adhoc VT --asset-class index_etf --expense-ratio 0.06`——1 個請求、結束碼 0；952 根（2008-06-23 起）、USD、1 年波動 12.89%、5 年 15.56%、最大回檔 −49.64%（2008-06-23 → 2009-03-02）、距高點 −2.28%、相關前三名 gspc 0.961／sp500tr 0.961／nvda 0.63；out 裡只有 `VT/2026-09-25.json`、`index.json`、`status.json`；**跑前跑後 `git status --porcelain` 完全一樣**。
- 突變對照組（改壞 → 只跑指定測試檔 → 必須紅 → 還原）**19 組全部符合預期**（4 組基準綠、15 組紅）：

  | 改壞的方式 | 結果 |
  |---|---|
  | M1 禁寫第一層：拿掉「--out 不可以在倉庫裡」的檢查 | 1 條紅 |
  | M2 禁寫第二層：寫檔函式略過允許清單 | 1 條紅 |
  | M3 禁寫第三層：公開 workflow 出現 --adhoc | 1 條紅 |
  | M4 便士 ÷100 拿掉 | 1 條紅 |
  | M5 GBP（英鎊）誤當便士 | 1 條紅 |
  | M6 代號查無仍產檔 | 1 條紅 |
  | M7 上市未滿 3 年也硬算相關 | 1 條紅 |
  | M8 adhoc 的 status.json 寫回 data/analysis | 7 條紅（第二層保險擋下，連結果檔都不產） |
  | M9 同一天重跑不覆蓋、多產一份 | 2 條紅 |
  | M10 index.json 不更新 | 2 條紅 |
  | M11 介面改名（--asset-class 改成 --class）、範本沒跟著改 | 1 條紅 |
  | M12 檢視頁：備援清單少列代號 | 1 條紅 |
  | M13 檢視頁：詳細頁少了「使用者輸入」標籤 | 1 條紅 |
  | M14 探測：Y-16 的 note 不帶 currency | 2 條紅 |
  | M15 fixture 代號不是 FAKE 開頭 | 1 條紅 |

- 守門：公開 workflow 一字未改（`update-data.yml`、`probe-analysis.yml`、`probe-bot.yml`）；隱私掃描綠；fixture 代號一律 FAKE.*。
- 截圖（假 fixture）：有 index 的清單、無 index 的備援清單、詳細頁，見驗收報告。

**怎麼退回**

```bash
git revert --no-edit 936b28c..stopA1-3          # 合併前：在分支上把 A1-3 的全部 commit 反轉
git revert -m 1 6292af2 && git push        # 合併後：退整個 A1-3（2026-09-25 晚上合併，A1-2 第二段通過之後）
```
退回後私人倉庫的 workflow 會因為公開倉庫沒有 `--adhoc` 而失敗（結束碼 2），私人倉庫已有的 adhoc/ 結果不受影響。

---

## 2026-09-25 · 分析系列 A1-2 成本＋集中度（標籤 `stopA1-2`）

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `scripts/probe_analysis_sources.py`、`scripts/test_probe_analysis.py` | 探測加 `retest` 組（分支上跑、workflow 一字未改）：N-04 證交所 all_etf.txt 改正式標頭＋Referer、N-05a 先拿 e添富頁面 cookie → N-05b 才 POST（頁面被擋就不 POST）、Y-14 `^SP500TR` 週線（period1=345600 星期一）、Y-15a/b 黃金現貨兩個代號（第一個 404 才發第二個）；「安全性考量」擋頁不管 HTTP 200／307／502 一律判失敗。離線測試 100 → 106 條 |
| `scripts/analyze.py` | 新增成本 `data/analysis/cost.json`：00646 追蹤差（主基準 `^SP500TR` 總報酬、對照 `^GSPC`；累計差＝00646 台幣報酬 −[(1＋基準)(1＋匯率)−1]，年化幾何；1 年／3 年視窗、ISO 週對齊、起點缺了往前找最多 3 週、輸出實際起訖日期）；折溢價每個交易日累積一列到 `data/analysis/nav/<id>.json`（all_etf.txt 正式抓法；「預估」＝當筆成交價對投信盤中預估淨值、「確定」＝前一營業日收盤對官方淨值、隔天回填；分母都是淨值；滿 20 個交易日才給中位數；被擋寫「未接」，00679B 退路櫃買 30 日標「僅 30 日」）；黃金存摺價差＝(本行賣出−本行買入)÷中價；條塊溢價含金鑽 1 台兩＝37.5 公克；靜態費用表只引用不產生。`^SP500TR` 進 `EXTRA_LONG_SERIES`（`data/history-long/sp500tr.json`，不在 assets.json）。`run(paths=…)`／`default_paths()`：所有讀寫可指到倉庫外（A1-3 預留）。risk.json 的 `asOf` 改名 `dataThrough`（撞到設定檔鍵名）。拆解的 notes 加「殘差為什麼常是負的」（期貨基差） |
| `scripts/test_analyze.py` | 48 → 61 條：追蹤差（含匯率換算、中價、往前找起點、資料不足、缺基準）、all_etf 解析與「確定」回填到前一交易日、分母是淨值、滿 20 天才有中位數、黃金價差、條塊台兩、櫃買日期補年份、正式標頭、被擋不假裝接了、`paths` 字典只寫到指定位置、離線跑會產 cost.json |
| `scripts/publish.py`、`scripts/test_publish.py` | 雲端擁有清單加 cost.json、static-costs.json、nav/ 兩檔、history-long/sp500tr.json |
| `js/concentration.js`（新） | 集中度純函式：`validate`（負數／非數字擋下、總和不在 95～105 只警告）、`facts`（最大單一類別、前二合計、與收入代理同向的合計；門檻 0.5、顯示相關係數本身；`other` 不入同向）、`fromForm`／`toFormValues`／`emptyTemplate`。設定檔的三個鍵名只准出現在這個檔 |
| `js/storage.js` | 加 `loadFile(path)`（回 `{data, sha, path}`，404 → `data:null`）與 `saveFile(path, data, message)`；只有私人倉庫模式可用；既有 `ghLoad`／`ghSave` 改成呼叫同一組函式 |
| `js/analysis-debug.js`、`analysis-debug.html` | 檢視頁加成本區（追蹤差兩個口徑、折溢價、價差、條塊、靜態費用表）與集中度區（未設定／有設定／表單；表單欄位 id 用 `w_<類別>`；先測連線再存；commit 訊息「analysis-profile 更新（時間）」不含數字；不 console.log 任何值）；預留 `<section id="adhoc">`；風險表改讀 `dataThrough` |
| `scripts/test_analysis_debug.html`、`scripts/test_analysis_debug_js.py` | 13 項頁面檢查（Chrome 無頭）：成本區有畫、三個事實 30／50／30、`other` 不在同向列表、未設定狀態、表單驗證、設定檔鍵名不進 DOM、storage 有 loadFile／saveFile、腳本順序與 adhoc 區 |
| `scripts/test_analysis_guards.py` | 14 → 17 條：具名字串（HMAC）掃描對 data/ 的 JSON 只掃鍵名與字串值、去重（長歷史逐字算 HMAC 要一分多鐘）；`js/concentration.js` 進掃描清單；設定檔鍵名（分開寫的字串）只准在 `js/concentration.js`；**離線跑一次 analyze、產出的每個 JSON 也掃**（禁用鍵名、判斷用語、設定檔鍵名）；掃描器自己的對照組 |
| `data/analysis/static-costs.json`（新，手抄） | 11 筆：00646／00679B 的經理費與保管費分級費率（元大投信官網）、最近一年總費用率（投信投顧公會各項費用比率頁，2025 全年：00646 0.36％、00679B 0.14％；查詢條件寫在出處欄）、證券交易稅（股票千分之三、ETF 千分之一、債券 ETF 停徵至 2026-12-31；全國法規資料庫）；「目前適用級距」留 null 並寫原因；每筆帶網址、查核日期、標籤「官方公告」 |
| `data/analysis/cost.json`、`data/analysis/nav/tw00646.json`、`data/analysis/nav/tw00679b.json`、`data/history-long/sp500tr.json`、`data/analysis/status.json`／`risk.json`／`decompose.json` | 種子資料：筆電沙盒 2026-09-25 11:40 的一次真實跑（11 次請求）；合併後由雲端 15:30 那一輪接手維護。status／risk／decompose 也一起換成這一次的（risk 的欄位已是 `dataThrough`） |
| `docs/ANALYSIS.md`、`README.md` | 5.5 成本、5.6 集中度、5.7 資料條款（證交所／櫃買／靜態表）、第 6 節改 A1-3 起；三個錯字（籌碼、矩陣、口徑）；README 檔案結構、進度、回滾表 |
| `index.html`、`history.html`、`records.html`、`settings.html`、`analysis-debug.html` | 只有 `bump_assets.py` 的版本號（20260925-1） |

**怎麼驗的**

- 單元測試 **364 條全綠**（`python -m unittest discover -s scripts -p "test_*.py"`；頁面測試用 Chrome：`IW_BROWSER="C:\Program Files\Google\Chrome\Application\chrome.exe"`）。
- 探測 retest 組真的跑了一次（分支上 `gh workflow run probe-analysis.yml --ref feat/stopA1-2 -f only=retest`，run 36084006372，2026-09-25 09:54 台北，6 個請求）：N-04／N-05a／N-05b／Y-14 可用，Y-15a／Y-15b 404（黃金現貨拿不到）。台銀 0 次。
- 筆電沙盒真實跑兩次（worktree 副本，真倉庫不碰）：11:24（11 次請求、結束碼 0、cost.json 產出）與 11:40（換上最終版程式與費用表，再 11 次）。追蹤差 1 年：00646 22.27% vs `^SP500TR` 台幣 22.28%（差 −0.01%）、3 年年化 −1.02%；折溢價 00646 預估 +0.23%（9/24）、確定 +0.96%（9/23）；存摺價差 1.19%；條塊溢價 1.35%（1 公斤）～2.13%（1 台兩）。
- 突變對照組（改壞 → 只跑指定測試檔 → 必須紅 → 還原）**30 組全部符合預期**（4 組基準綠、26 組紅）：

  | 改壞的方式 | 結果 |
  |---|---|
  | M1 追蹤差的幣別換算改壞（基準只用美元報酬） | 1 條紅 |
  | M2 追蹤差用即期賣出而不是中價 | 1 條紅 |
  | M3 追蹤差不給視窗起訖日期 | 2 條紅 |
  | M4 折溢價分母改錯（用價格） | 2 條紅 |
  | M5 預估與確定的標籤對調 | 1 條紅 |
  | M6 官方淨值填到今天而不是前一交易日 | 1 條紅 |
  | M7 不到 20 個交易日也顯示中位數 | 1 條紅 |
  | M8 被擋時把舊資料當成接了 | 1 條紅 |
  | M9 all_etf 不帶正式標頭（拿掉 Referer） | 1 條紅 |
  | M10 台兩的公克數改壞 | 1 條紅 |
  | M11 黃金價差分母改成本行賣出價 | 1 條紅 |
  | M12 拆解 notes 少了期貨基差的解釋 | 1 條紅 |
  | M13 paths 字典沒被尊重（status.json 寫回模組常數的位置） | 1 條紅 |
  | M14 基準序列 ^SP500TR 從清單拿掉 | 2 條紅 |
  | M15 other 混進同向計算 | 1 條紅（第一版沒紅：other 沒有代理標的、混進去結果也一樣，已補「other 不得出現在同向列表」的檢查） |
  | M16 同向門檻比較改壞（> 0 就算同向） | 1 條紅 |
  | M17 表單欄位改用設定檔的鍵名當 id | 1 條紅 |
  | M18 驗證：負數也放行 | 1 條紅 |
  | M19 驗證：總和不在 95～105 變成錯誤而不是警告 | 1 條紅 |
  | M20 設定檔鍵名出現在公開輸出（cost.json 多印一個鍵） | 1 條紅（第一版沒紅：守門只掃倉庫裡現成的檔；已補「離線產出的檔也掃」） |
  | M21 守門：設定檔鍵名的檢查整個關掉 | 1 條紅（第一版沒紅：掃描器沒有對照組；已補） |
  | M22 探測：N-05b 不等 N-05a 就 POST | 1 條紅 |
  | M23 探測：Y-15b 不管 Y-15a 結果都發 | 2 條紅（第一版只被別條抓到；已把兩個方向都釘進同一條） |
  | M24 publish 擁有清單少了 nav 檔 | 1 條紅 |
  | M25 補抓判斷改壞成每天抓（tag 之後的修正） | 1 條紅 |
  | M26 「最近一個完成週」少減 7 天（tag 之後的修正） | 2 條紅 |

- 守門：`data/analysis/*.json`、`data/history-long/*`、頁面靜態內容、畫出來的 DOM 都掃過設定檔鍵名——0 次；分析系列檔案沒有判斷用語（第一版全套跑出 `analyze.py` 一個裸的「賣出」，已改成牌價欄位名「本行賣出」）。
- 截圖（假設定檔 10／20／30…）：成本區、未設定、有設定＋表單，見驗收報告。
- **補抓規則修正在 tag 之後的 commit 2a53ff8，同一個合併**：A1-1 的「最後一根超過 7 天才補抓」實際上從星期二到下週一每天都會補抓（最後一根永遠是上週一、年齡 8～13 天），一天 9 次 Yahoo 請求。改成確定性判斷：最近一個已完成週的週一＝今天所在 ISO 週的週一減 7 天，存檔最後一根早於它才補抓——每週只在週一那次 review 抓一次，週一沒跑到週二自動補。測試：連續 14 天每天跑一次 review 恰好抓 2 次；週一休市的週二週棒、匯率的週五點都算「已經有」。突變 M25（判斷改成每天抓）、M26（少減 7 天）各 1～2 條紅。ANALYSIS.md 5.1 那句改成真的。

**怎麼退回**

```bash
git revert -m 1 d398775 && git push        # 退整個 A1-2（合併後；含 tag 之後的補抓修正）
git revert --no-edit 9ea8f65..stopA1-2           # 或在分支上逐個 commit 反轉（探測 + 主體）
```
退回後雲端下一輪不再產生 cost.json 與 nav/，已產生的檔案可另外刪；risk.json 的欄位會變回 `asOf`（檢視頁舊版讀得懂）。

---

## 2026-09-24 · A1-1 資料層＋風險＋拆解（assetClass、國際金價、週線長歷史、risk／decompose、檢視頁、守門）

**為什麼要做**：分析系列 A1～A4 的每一個面向都要 10 年等級的長歷史，這個專案原本只存 400 點日線；
風險面向（波動、回檔、相關）全部是事實、不含預測，先做它最不會出錯；黃金與 00646 的拆解則是把
「台幣價格裡有多少是匯率」講清楚，是之後估值與成本面向的基礎。這一段照使用者的裁決拆成 A1-1／A1-2 兩段，
A1-2（成本、集中度）另外一段。

**改了什麼**

| 檔案 | 內容 |
|---|---|
| `data/assets.json` | 14 項全部加 `assetClass`（gold_tw／index／stock／index_etf／bond_etf／commodity／crypto／fx，跟 `type` 並存）；新增雲端資產 **gold_intl**（國際金價，COMEX 近月期貨 GC=F，type yahoo、owner cloud、group 貴金屬、`cadence: full`＝只在 09:30／11:30／13:35／15:30 更新）；`types` 說明補 assetClass 與 cadence 的新規則 |
| `data/schedule.json` | `fieldNotes.cadence` 補：目前 cadence=full 的四項與 gold_intl 的節奏（過期判定只看 full.at 那幾個點） |
| `scripts/fetch_data.py` | 新增 `skip_for_cadence()`：`--light` 遇到 `cadence=full` 且上一次成功 → 沿用上次結果；上一次失敗或沒抓過 → 照抓。主迴圈在呼叫 handler 之前統一判斷，實體條塊與 FinMind 匯率原本在 handler 裡的那兩條留著當第二道保險 |
| `scripts/net_policy.py` | 新增。主機白名單（台銀永遠拒絕、帶帳密的網址不算數）從探測腳本抽出來，探測與分析共用；多一個 `response_hook` 讓轉址的每一跳都被檢查 |
| `scripts/probe_analysis_sources.py` | 改成 `import net_policy`，行為不變（100 條測試照跑） |
| `scripts/analyze.py` | 新增。只在 review 那一輪跑：(1) 維護 `data/history-long/<id>.json`——Yahoo 週線（`period1=345600`＝1970-01-05 星期一、`period2=<現在>`、`interval=1wk`；檢查宣告粒度是 1wk **且** 時間戳中位間距 6～8 天；起始＋7 天 > 現在的進行中週不收；最後一根完成週棒超過 7 天才補抓）＋ USD/TWD 週線（FinMind，2006 起，每 ISO 週取最後一個營業日，抓取當週不收，標原始出處）；(2) `risk.json`：年化波動 52／260 週（缺 >10% 資料不足）、最大回檔（整段、含高低點與回到高點的日期）、目前距高點、3 年相關矩陣（ISO 週對齊、成對可用、重疊 <100 週資料不足、對角線≠1 會喊）、00679B 的 10 年視窗寫「資料不足，2027-01 起才滿」；(3) `decompose.json`：台銀金價 ＝ GC=F × USD/TWD 中價 ÷ 31.1035 ＋ 殘差（同一天與前一日兩個口徑、每日序列、60 日摘要、latest.json 的即時一列）、00646 月報酬 ＝ (1＋S&P)(1＋匯率) − 1 ＋ 殘差（還沒走完的當月不算）；(4) `status.json`：上次執行、ok、errors、每個長歷史做了什麼、請求數，錯誤訊息洗掉本機路徑。結束碼 0／2／1；資料標籤照裁決用文字（估算／單一來源／有對照／多來源一致），★ 只出現在方法文件 |
| `scripts/publish.py` | `owned_paths()`：雲端多擁有 `data/history-long/<雲端標的>.json` 與 `ANALYSIS_PATHS`（status／risk／decompose），競態重試時才不會被丟掉 |
| `.github/workflows/update-data.yml` | 報告之後多一步「分析（只在 review 那一輪）」：`if: mode == full && slot == review`、`continue-on-error: true`；結束碼 2 印 `::warning::`、其他非 0 印 `::error::` 但**下面照樣存檔**；執行摘要多印分析狀態一行。觸發方式與時刻都沒改 |
| `js/app.js` | 「台灣白天海外市場尚未收盤」那句提示改看 `type === 'yahoo'`（不看 group，國際金價在貴金屬組） |
| `index.html`／各 HTML | 頁尾加「分析檢視」連結（A1-5 起改為分析分頁）；`bump_assets.py` 版本 20260924-1 |
| `analysis-debug.html`、`js/analysis-debug.js` | 新增。檢視頁（A1-5 起併入分析分頁）：最上面先顯示分析上次執行時間與最新錯誤，再用純表格列 risk／decompose，每一格帶資料日期與資料標籤；讀不到檔要紅字說讀不到 |
| `docs/ANALYSIS.md` | 新增。公開版方法文件：兩套等級（方法 ★／資料文字標籤）的定義並列、誠實規則、五個面向的方法清單、assetClass 對應與自動套用、A1-1 已實作的定義、資料條款、A1-2 起的預告。只涵蓋公開標的，沒有任何個人資料 |
| `scripts/test_analyze.py`（48）、`scripts/test_cadence.py`（10）、`scripts/test_analysis_guards.py`（12）、`scripts/test_analysis_debug.html`＋`scripts/test_analysis_debug_js.py`（11）、`scripts/test_publish.py`（+1）、`scripts/test_schedule_util.py`（cadence 清單加 gold_intl）、`scripts/test_probe_analysis.py`（第二道保險的測試改成改 `net_policy` 的清單） | 離線測試全部不連網 |
| `scripts/sensitive_terms_hmac.json` | 新增。隱私掃描的具名字串清單——只存長度與**加鹽 HMAC-SHA256**，鹽放在倉庫外（預設 `../iw-private/scan-salt.txt`，環境變數 `IW_SCAN_SALT_FILE` 可指定）；沒有鹽（GitHub runner）就跳過這一段，通用樣式與禁止鍵名永遠掃 |
| `README.md` | 標的 13→14（國際金價一列）、檔案結構、回滾表、進度 |
| 本機 `PLAN.md`（不進倉庫） | 7.6 補週線抓法與 period1 的坑、7.11 補匯率長歷史、7.12 註記 A1-1 已接的來源；改前備份 `backup/PLAN.md.before-A1-1` |

**怎麼驗證的**

- **順序規則**：先寫離線測試、綠了才動真來源。這一段對真來源的請求：沙盒實跑兩次（各 1 個 Yahoo 日線＋9 個 Yahoo 週線＋1 個 FinMind）＋ 1 次對齊檢查（2 個 Yahoo）＝ **24 個請求，台銀 0**；全部在 worktree 的沙盒副本裡跑，真倉庫沒有寫入任何資料檔。
- 全套測試 **333 條全綠**（既有 251＋新 82）。瀏覽器測試改用 Chrome（`IW_BROWSER`）：這台的 Edge 這幾天無頭模式對任何頁面都回空輸出（版本目錄有兩個、像是更新待重啟），Chrome 正常。
- **突變對照 32 個**（工作區複製到暫存目錄→改壞一處→只跑對應的測試檔→必須紅）：3 個基準綠、**29 種改壞全部紅**——

  | 改壞的方式 | 結果 |
  |---|---|
  | 波動率視窗改壞：不夠 90% 也硬算 | 1 條紅 |
  | 波動率年化用 √252 不是 √52 | 1 條紅 |
  | 相關矩陣把自相關≠1 放過 | 1 條紅 |
  | 相關矩陣重疊不足也照算 | 1 條紅 |
  | 拆解公式的盎司→公克改成常衡盎司 28.35 | 3 條紅 |
  | Yahoo 週線不看宣告的粒度／不看實際間距／進行中的當週也收 | 1／1／2 條紅 |
  | 補抓規則改壞（每天重抓整段） | 2 條紅 |
  | 匯率週線不是取每週最後一個營業日 | 1 條紅 |
  | 白名單拿掉台銀那一條（分析測試）／（A0 探測測試） | 1／2 條紅（第一輪這一項**沒有紅**：白名單抽到 net_policy 後，A0 那條測試改的是探測腳本 import 進來的名字，碰不到規則本體——補了直接改 `net_policy.ALLOWED_HOSTS` 的測試、也把 A0 那條改成同樣寫法，第二輪才紅） |
  | PolicedFetcher 不查主機 | 1 條紅 |
  | 算不出來時 status.json 不寫錯誤／錯誤訊息不洗路徑 | 1／1 條紅 |
  | 10 年視窗用 520 週算（00679B 會被說成 2026-12 就夠） | 1 條紅 |
  | 隱私掃描：持倉數字樣式拿掉／禁止鍵名清空／HMAC 永遠不中 | 1／1／1 條紅 |
  | 擋字串：判斷用語清單清空／在 analyze.py 塞一個判斷用語／在 ANALYSIS.md 塞一個假持倉數字／私人目錄從 .gitignore 拿掉 | 1／1／1／1 條紅 |
  | 通用 cadence 判斷拿掉／不看上一次成功與否 | 2／2 條紅 |
  | publish 擁有清單少了分析檔 | 1 條紅 |
  | 檢視頁：日期欄不標日期／塞一個判斷用語／沒有 status 時不喊 | 1／1／1 條紅 |

- **沙盒實跑**（最終版程式，2026-09-24 00:47）：先抓 gold_intl 日線（252 點）→ merge → analyze：10 個長歷史全部整段回補（^GSPC 2,959 週自 1970-01-05、^TWII 1,505、2330 1,394、00646 563、00679B 506、NVDA 1,444、BTC 627、CL=F 1,361、GC=F 1,360、USD/TWD 1,070 週自 2006-01-06），每檔都略過進行中的 2 根（當週＋Yahoo 附帶的即時點），合計 **836 KB**（最大 ^GSPC 189 KB；覆述時估 650 KB，實際多三成——每點多了 dateSource 欄與較長的日期）；status ok、0 錯誤、對外 10 個請求。risk：對角線全部 1；00679B 的 10 年視窗寫「資料不足，2027-01 起才滿 10 年」。decompose：黃金殘差近 60 日中位數 −0.3%～−0.4%（台銀價格略低於公式值，殘差含期貨基差與時間差）、即時一列殘差 +0.17%；00646 129 個月、近 12 個月殘差累計 +1.35%、月殘差標準差 0.91%。守門掃描對這些真實輸出也綠。
- **第一次實跑抓到、第二次才修好的**：(1) Yahoo 把「一週」的起點對齊 `period1` 那一天的星期幾——`period1=0` 是 1970-01-01 星期四，歷史夠長的 ^GSPC 就變成週四起的週（2,959 根全是星期四），其他標的因為歷史起點較晚仍是星期一；用 1 個對照請求證實 `period1=345600`（星期一）後全部對齊，程式改成一律用星期一（A0 學到的「period1=0」在這裡要修正）。(2) 匯率週線收進了還沒走完的當週（9/23）；(3) 00646 月拆解收進了還沒走完的 9 月（讓月殘差標準差從 0.9% 被抬到 2.3%）。三項都補了測試與對照組。
- 隔天 15:30 review 實跑後的檔案內容摘要與 gold_intl 卡片：見驗收回報（合併之後才會有）。

**怎麼退回**

- `git revert -m 1 <這次的合併 commit> && git push`（它是 7459b34 之後的第一個合併）。退回後雲端下一輪就不再跑分析、不再產生 `data/history-long/` 與 `data/analysis/`；已產生的檔案不會自己消失，要的話另外刪。gold_intl 的卡片與 `data/history/gold_intl.json` 也隨 assets.json 一起退回。
- 標籤 `stopA1-1` 打在分支上的最後一個 commit（`git log --oneline stopA1-1 -1` 可查）。
