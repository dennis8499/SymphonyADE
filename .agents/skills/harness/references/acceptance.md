# 開發前驗證與交接契約 v6

搭配 [v6 逐項承諾、證據與變更對照](consistency.md) 使用。

搭配[需求帳範例](../assets/ledger.json)及[計畫範例](../assets/example-plan.json)。本頁說明 v6的驗收方法。新工作另需遵循 [v6 契約](layers.md)。先讀使用者原話、業務決議與現況證據，再寫模型和驗收。

## 01　逐段核對原話

在 plan.json 的 `source_map` 按順序記錄 `id`、`quote`，每段再選一種處置。

- `req` 填一個以上有對應的需求編號。分開記錄同一句中不同的承諾。
- `excluded` 填 ledger.decisions 中已確認排除的 scope 決議編號。
- `context` 填純背景的具體理由。
- `question` 填 ledger.questions 內的待決問題編號，依[回填流程](questioning.md)處理。

依序串接所有 quote 須精確還原去識別化的 request，含標點、空白和換行。其他從既有契約推得的 REQ，其 source 須對應 decisions 的編號或 sources 的路徑。依[探索流程](exploration.md)將原話片段連到規則、觀測及可重現案例。程式檢查文字和連結，審查者逐段核對實際語意。若原話包含「失敗時不得通知」，要用拒絕案例檢查通知次數為零，僅驗證錯誤碼會漏掉這項承諾。

## 02　實測現況

每個 repos 項目填寫 baseline，包括只驗證的消費端。先檢閱本機程式、命令參數和測試資料，確定不會寫入正式服務，再在工作區執行 `workflow.py baseline <id>`。此命令只對 local 啟動測試，另會回報各庫檔案快照的 revision。MEASURED 表示量測完成，開工資格另由 plan 和 review-plan 判定。

**local**　使用可重現的舊版行為測試或介面探查。沿用[自動檢查](workflow.md)的 argv、count、success、minimum 與 timeout。對 Bug 寫一個確認舊錯誤仍發生的正向斷言，工具啟動錯誤或沒有案例均無法作證。

~~~json
{
  "kind":"local",
  "method":"在舊版以相同交易編號重送，確認庫存被扣兩次，並核對不同交易的正常對照。",
  "argv":["{python}","-m","unittest","test_retry_baseline","-v"],
  "count":"Ran (\\d+) tests?",
  "minimum":2,
  "success":"(?m)^OK\\s*$"
}
~~~

證據在工作目錄 evidence 下，包含命令、版本、時間、結束碼、測試數、匹配的輸出片段與完整輸出摘要雜湊。正規式只擷取可公開的內容。將具體舊值和副作用寫進算例及 context.md，讓 preserve 和 reproduce 的 baseline 指向 sources 中可核對的檔案。改動基準或命令後重測。開工後重新規劃保留原版已核准的檔案基準。

**record**　無法本機重跑時使用同版檔案。將實證存在工作目錄的 evidence/ 之下，將路徑列入 ledger.sources。填寫 file、sha256、revision、method、observed 和 reason。revision 為該庫的快照指紋，由 baseline 報告。先以來源版本、建置紀錄及實際觀測核對是否對應，缺少版本關係就補證。更新指紋無法取代這項比對。

**new**　全新功能、空白修改庫使用，附 reason。允許根目錄一般 README、授權、Git、編輯器設定與 AGENTS.md 骨架。已有產品、要保留行為或需查驗的消費端須有 local 或 record。

## 03　由固定情境辨認錯誤

每個可建模 AC 的 examples 各有唯一 id、risk、args、expect。重現 Bug 再填 before。title 可描述期望行為，given、when、then 可具體化該例，省略時沿用 AC。驗收依據用 AC 的 basis。數值資料以算例為準。每個人工 AC 以 case_id 和 risk 定義一個情境，詳見[雙向對帳](double-entry.md)。

逐個輸入檢查有效範圍、臨界值及影響結果的組合。明列錯誤輸出與不能發生的副作用。重送及並行使用有界事件序列，保留已確認的前後狀態與次數。每個可建模 AC 在 mutations 至少列一個合理偏差，每個關鍵風險各一個，包含唯一 id、risk 及 function。在 verification/ 目錄建立 [mutants.py](../assets/mutants.py) 撰寫同參數的純函式。每個函式只模擬一種可能的錯誤。審查其業務意義，避免用無關常數湊數。

執行 bootstrap 後逐筆查結果。三引擎先驗證候選模型與獨立期望。變異測試另在隔離程序以全部固定輸入執行錯誤版本，檢查 JSON 回傳值與型別。killed_by 指出辨認錯誤的 CASE，observations 記錄實際錯值。全部相同為 FAILED，出錯、逾時、缺模組或資料無效為 UNVERIFIED。遇到倖存版本時從業務規則獨立求解能分辨的最小例子，加入固定算例並重跑。確認兩版本語意等價時記下推導，改用有實質差異的錯誤版本，仍須實測。

## 04～06　審查與交接

- TASK 沿用 ac。每個 TEST 以 cases 指定實際檢查的 CASE，所屬 AC 集合須與 ac 完全一致。修改庫覆蓋其任務的所有情境。只驗證的庫另列受影響的 ac，覆蓋其所有情境。計畫內的 SRC、REQ、AC、CASE、MUT、TASK、TEST 編號互異，建議用英文、數字及連字號。
- 執行 `workflow.py plan <id>`。工具以同一份驗收帳產生 PLAN.md、scenarios.json、scenarios.feature，並以 Gherkin 解析器編譯所有情境、核對標籤及步驟。三者共同發布。產物手改時保留原稿，將決議合併回輸入。中斷時保留 .plan-pending.json，排除寫入問題後以 plan 接續。
- 由審查者先從原話及舊版證據獨立推導，再依[審查格式](workflow.md)逐項核對。審查通過才交付這三份文件，列出版本及待實測的人工項目。只讀 status 不啟動模型、測試、解析器或安裝程序。
- 開發者在 begin 後依相同 revision 使用 JSON 的 scenarios 陣列或 Gherkin 的 CASE 標籤。每筆含 req、ac、tasks、checks、tests、detects、risk、basis、前提、操作與預期行為。人工案例標示 @manual，待實作觀測另加 @pending。按[測試報告契約](product-results.md)連結真實測試名稱。執行器核對結果及版本，審查者仍需確認斷言是否能辨別預期行為。
