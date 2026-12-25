# 統一領域語言（Ubiquitous Language）

在需求探索、上下文工程、回填或設計變動時讀取本頁。由 Agent 依情境辨識名詞，Python 核對登錄的定義、來源、關聯與核定紀錄。每個新業務詞、新別名、新技術名稱及定義變更都需要逐項確認。

## 01　按來源找出概念

1. 執行 `workflow.py explore <id>` 及 `workflow.py glossary <id>`。讀取 `request.json` 全文、使用者補充、表單、專案詞彙與現有契約。`language.hints` 列出部分引號內文字，`matches` 僅提示共用詞彙的字面命中。兩者都可能有誤或漏列。
2. 逐句整理實體、角色、動作、狀態、欄位、單位與不變條件，從畫面沿 API、DTO、業務程式追到資料表。比對兩個名稱是否可在同一情境互換。用一組可區分的例子核對讀寫對象、生命週期和權限。例如會員能修改暱稱，登入帳號可能只能由管理者變更。
3. 先界定限界上下文。相同上下文同義詞只留一個標準名稱，每個別名各列一項。名稱相似時先提出候選與差異，交由需求單位判斷。相同拼法在不同上下文有不同意義時，分配不同 TERM。實際來源引文、原生技術名稱與測試輸入保持原樣。

## 02　填寫與核對快照

`init` 固定專案共用表當時的版本，保存在工作內的 `verification/language-base.json`。缺少共用表時從空白基準開始。保留 `verification/ledger.json` 的 `language.base` 原值及基準檔。這個工作採用的項目填在 `language.items`，不需要將整個專案目錄列入 sources。

- 沿用共用詞時，從 `glossary` 的 `available` 複製所需的 item，保留編號、上下文及完整定義。設定 `source` 為 `project`，移除 `quote`。別名和技術名稱要一起帶入所屬 TERM。只有語意和對應完全相同才會顯示 `reused`。
- 新增或變更時，指定 `source` 與逐字 `quote`。來源可指向 request.json、SRC 編號、已登錄設計編號或 ledger.sources 中可讀的本機文字檔。新提案引用提出此需求的原話或設計。即使原文明示名稱，仍需完成逐項核定。
- 每個編號需唯一，跨版沿用同一概念的編號。先查專案基準，避免與其他領域共用編號。標準詞填 name、context、definition，可加英文名稱 english 和不得混用的 distinct 清單。別名與技術名稱用 term 指回標準詞。owner 用穩定的元件、介面、型別或表名區分同名技術欄位。
- 技術角色可用 `api`、`dto`、`table`、`field`、`class`、`function`、`state`、`symbol`。API 以方法和路徑為一項。前端、後端欄位即使拼法相同，也依擁有者分開確認。純內部輔助函式和暫存變數免列。
- 完成所有來源和受影響契約的盤點後設定 `language.reviewed=true`。若整件工作只有內部技術整理，items 留空，另用 `language.none` 說明理由，交由審查者核對。不得藉此略過欄位、資料表或 API。

假設原話為「會員顯示名稱，原型稱暱稱」。下列內容可作為 `language.items` 起點。技術名稱是提案，仍須逐項回覆。

~~~json
[
  {"id":"TERM-001","context":"會員管理","name":"顯示名稱","english":"Display Name","definition":"會員資料頁供其他人識別的名稱。","distinct":["登入帳號"],"source":"request.json","quote":"會員顯示名稱"},
  {"id":"ALIAS-001","term":"TERM-001","name":"暱稱","source":"request.json","quote":"暱稱"},
  {"id":"TECH-001","term":"TERM-001","role":"field","owner":"會員資料表單","name":"displayName","source":"request.json","quote":"顯示名稱"},
  {"id":"TECH-002","term":"TERM-001","role":"field","owner":"members","name":"display_name","source":"request.json","quote":"顯示名稱"}
]
~~~

## 逐項確認

執行 `workflow.py follow-up <id> --write`，在同一份清單依序列出業務詞、別名、技術名稱、待補資料及待決行為。在對話中列出本次可回覆的題號與定義。採用[清單回填](questioning.md)的實際 revision 與題號，可一次提交多題或分次回答。

- Q-UL 題號由項目和所屬定義計算。每個編號須有獨立答案。A 核定單項，B 退回修正或拆分。使用者只說「全部同意」時，請提供逐項填答方式。不得代填。
- `resolve` 將詞彙決議、版本與回覆原文一起記在 `verification/answers.json`。保留舊紀錄，更新候選內容後以新題號重問。無需將 Q-UL 另填入 questions 或建立行為 DEC。若牽涉業務結果，依原流程另列行為問題、決議及回歸案例。
- 查看 `glossary` 的 `language.state`。DRAFT 先完成盤點，WAITING_DECISION 回填缺少的項目，BLOCKED 修正 gaps。只有 READY 才進入第 03 階段。詞彙核定不授權開工。

部分回覆後的示例，假設詞彙練習只剩最後一題。請用當前清單的完整題號、定義和連結。

> **【Harness｜02 上下文工程｜待確認】**
>
> language-demo 已核定 5 項，剩下 `Q-UL-TECH-002-d99088e9`。會員資料表的 `members.display_name` 是否對應「供其他會員辨識的名稱」？請回覆完整題號加 A 核定，或加 B 並說明要修正的地方。核定後進入第 03 階段，由我整理驗收條件。

## 共用異動須另行同意

核定完畢後用 `workflow.py glossary <id>` 預覽 changes 的前後內容與 publication_gaps。未取得共用更新同意時保留工作快照，繼續本次工作。使用者明確選擇「同意更新專案詞彙表」後，才可用本次 proposal 及原話執行下列命令。

~~~sh
python -I -B -X utf8 .agents/skills/harness/scripts/workflow.py glossary <id> --apply <proposal> --quote "同意更新專案詞彙表"
~~~

共用檔案位於專案根目錄下的 `.harness/ubiquitous-language.json`。更新時合併本次核定項目，未使用的專案詞彙繼續保留。若專案檔已改變，重新預覽並取得當版同意。同一編號存在並行修改或舊別名仍依賴變動定義時，先核對來源及相關對應，禁止覆蓋。既有工作保持原快照。合成練習的核定資料只供測試。

## 03～11　讓規格、設計與實作共用定義

1. 每個 REQ 在 `terms` 引用適用的 TERM 編號，AC、CLAIM、RULE 和案例沿需求連結追溯。業務描述統一使用標準詞。每個 AC 欄位契約的 `term` 指向所屬 TERM，`name` 等於標準名稱，`targets` 保留實際欄位名。
2. 每個適用設計的 `technical` 列出 TECH 編號，涵蓋 symbol、各欄位、資料表、API 與狀態值。其餘 DTO、類別、業務函式及狀態等用 `names` 明列，例如 `{"dto":["ProfileDto"],"state":["active"]}`。新技術名稱回到第 02 階段。對照[會員範例](../assets/member/ledger.json)。
3. 計畫發布時交付 GLOSSARY.md。兩次審查均逐項核對 TERM、ALIAS、TECH 的定義及引文，沿 CHANGE 和測試反查有沒有新名稱、舊別名誤用或錯誤合併。工具會比對主要符號與部分靜態路由、表單、建表及 DTO 宣告。動態路由、其他語法與業務語意由審查者查證。
4. 盤點後有新增或變更時，先保存已做的修改，補齊定義與證據，重新確認、驗證及審查。開工後用 `revision-template` 和 `replan` 核對受影響範圍。驗收前比對 `trace` 的詞彙數與核定紀錄，回顧時列出誤解及預防方法。
