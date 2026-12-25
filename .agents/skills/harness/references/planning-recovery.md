# 產生計畫書與中斷續作

除非指定唯讀或草稿，預設做到第 06 階段。每次恢復先查當版，依 [階段索引](../SKILL.md) 使用對應的繁中階段標題。工作目錄、原始需求、最新決議和證據留在原工作下。禁止用新代號或重做初始化繞過問題。

## 先辨認誰能處理

從工作區根目錄執行本 Skill 的 [workflow.py](../scripts/workflow.py)。下方省略直譯器及腳本路徑。

1. `status <id> --compact` 讀取目前階段、授權、決議與待答題。若舊結果失效，用 `status <id> --explain` 核對變更。保留舊快照，重驗受影響的版本。
2. `doctor <id> --compact` 只讀輸入，逐類顯示一筆樣本和全量計數。`doctor <id> --item PROBE_ARG` 或 `--item UAT-050` 顯示相關細節。核對 code、path、actual、expected、fix、owner。同一問題可觸發多個檢查，勿把筆數當成獨立缺陷數。
3. `agent` 由 Agent 讀取對應檔案、補齊可推導的資料、重跑檢查。`user` 是會改變驗收的選擇或逐項詞彙核定。`external` 先查現有附件和專案證據，仍無法取得時才列入補件。混合缺口先做不依賴答案的部分。`questions=[]` 且 `pending_decisions` 有值，通常表示回答待登錄。逐題查核引文，別再詢問相同問題。
4. `explore`、`preflight`、`follow-up`、`resolve`、`scaffold` 也支援 `--compact`。摘要只顯示前五個語意缺口。需要原始證據時移除該旗標。`preflight --environment` 只診斷環境。`CHECKED`、環境通過、草案或驗證結果都不能取代計畫審查。

## 從來源補齊規格

- `preview` 和 `init` 保留 HTML 的標題、列位置與儲存格內容。工作區的 SQL、XLSX 用 `--context-file` 加入。以 `--request-file` 指定這兩類也會另存參考路徑和雜湊。根據實際結構查核資料表與範本，不能從檔名推論欄位或把附件當作授權。舊版快照保留原字串和分隔符號。
- `scaffold <id> --write` 只另存 `SCAFFOLD.json`。工作中的 `plan.json`、`verification/ledger.json`、模型和審查紀錄保持原樣。已有人工修改時改用不寫檔預覽，逐項比對。先完成領域語言核定，再合併核對過的片段。空欄、設計適用性、機器產生的編號與連結都待查證。自行補完能從證據推導的內容，禁止以空字串、假測試、虛構回覆或一律不適用通過檢查。
- `source_map` 逐段串回全部原文。每個列首的 `UAT-數字` 各有一筆 SRC。適用列填 `req` 及 `cases` 陣列，經同一 SRC 的 RULE 連到包含該需求與案例的 CLAIM。多列可共用同一個有效 CASE，仍逐列審查。確定排除才用 `excluded` 連到 scope 的 DEC，核定的問題或原始排除依據須列明各編號。待答先填 `question`。禁止整份列為背景或只對照 UAT 編號而省略內容。
- `PROBE` 的 `arg` 填 CASE.args 索引，`control` 填同一 AC 內另一個 CASE 編號。其他參數不變，只改受測條件。依 [反例探索](exploration.md) 逐項核對探測與處置，補齊同庫 TEST、斷言與關鍵產品反例。
- 例「有引用就保留，沒有就替換」決定可觀察行為，登錄 `behavior`，保留逐字回答及受影響條件。以「上傳是否成功」「舊資料是否被引用」作為不同輸入，驗證兩者的四種組合及混合批次。重傳中斷的處理須有原文、現況或決議依據。相同函式的同型別同輸入不可同時期待刪除和保留。勿為了避開檢查降為 scope。
- 同一份 `follow-up <id> --write` 可分批逐題回覆。依[清單回填](questioning.md)執行 `resolve <id> --file reply.json`，核對寫回結果及 `sheet_warning`。有人工修改時保留原檔，比對 `FOLLOW-UP.pending.md`。已回答的題號留作證據，登錄決議並替換來源及探索中的待決連結。新增或變更詞義、別名和技術名稱才回到逐項核定。

## 交付前逐版檢查

1. 修正診斷後跑完整 `preflight <id>`。核對現況及可執行的命令，依[驗收方法](acceptance.md)取得 `baseline`、實跑模型、獨立性質、約束及變異驗證。環境、產品與模型結果分開回報。
2. 執行 `plan <id>`、`review-template <id>`，依[計畫審查](phases/06-plan-review.md)逐項取得審查證據，再送 `review-plan <id> --file plan-review.json`。針對駁回內容回到相應階段，補正後整版重驗、重審。不得以範例或自動產生的 PASS 代替審查。
3. 同版 `summary <id>` 顯示 `PLAN READY` 才交付。核對 `trace <id> --write` 的 UAT、決議、情境及文件版本，附 PLAN、三層開發文件、GLOSSARY、JSON、Gherkin 與 TRACEABILITY。缺少實作指示就止於此，勿呼叫 authorize 或 begin。
