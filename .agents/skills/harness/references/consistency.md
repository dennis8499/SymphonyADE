# v6 承諾、差異與實測

只處理 v6。舊版工作以原工具續作，或依原始資料另建代號重做驗收。計畫與需求帳的 version 均為 6。先對照[會員需求帳](../assets/member/ledger.json)、[會員計畫](../assets/member/plan.json)、[產品測試](../assets/member/sample/accept_profile.py)。無畫面、無資料表的純函式用[兩倉範例](../assets/example-plan.json)。

## 01–06　從意圖推導可驗證承諾

1. 先不看設計，從原話、已確認決議與須保留的舊版行為重建需求。每個可獨立失敗的結果拆成一項 CLAIM。確認字數單位、優先序、邊界、錯誤、狀態、回滾、不得發生的副作用及受影響的呼叫端。遇到歧義先建可區分的反例，交給 [FOLLOW-UP](questioning.md)。
2. 在 ledger.json 的 claims 寫入承諾。req 是所屬 ac 的需求子集，cases 是該 AC 的案例子集，合計必須覆蓋全部需求及案例。when 說明觸發條件，then 寫出可觀察結果，forbidden 指明不得發生的事，method 指明量測方式。風險 risk 可選 standard、access、write、transaction、transfer、retry、external、critical。權限、寫入、交易、數量移轉、重送、外部副作用與已決定的關鍵承諾必須使用相應高風險值。每個非 standard 承諾必須有產品反例。後端 access 與 transaction 連結的承諾不可填 standard，純背景另附具體理由。
3. 每個適用的三層設計用 bindings 對照該層每一段設計文字。使用 CLAIM 編號陣列。只有純背景、前提、排除或操作指引才能填 {"context":"理由"}。逐句檢查有無以背景夾帶尚未列帳的行為。沿用的項目以 reuse 給出既有符號、來源與回歸驗法。完全不適用的層填 na 並說明原因。
4. 在 plan.json 每個 task 的 claims 列出實際負責的承諾。所有必要檢查都要對應具名 CASE。case_tests 使用完整實際名稱，表單和既有回歸也要逐項列名。每組 assertions 記錄 claims、tests、observe。每個指定測試都必須能驗到該組所有承諾，交叉組合不成立就拆列。自動項另填測試檔相對 path 與可唯一定位斷言的 quote，尚未撰寫時在計畫中固定預定的斷言片段。每項必要測試都要覆蓋，最低筆數不可大於具名數。人工項 tests 填 CASE 編號。
5. 從原始資料重新推導正確結果，核對需求、異常及禁止的副作用都有足夠斷言。用 review-template 核對每個來源、承諾與反例。未決事項保留阻擋。只規劃時交付同版文件和待實測清單。

~~~json
{"id":"CLAIM-6","ac":"AC-2","req":["REQ-3"],"when":"更新後觸發例外","then":"回滾且交易結束","forbidden":"任何名稱異動","risk":"transaction","method":"觸發寫入例外後重讀兩筆並檢查交易","cases":["CASE-13"]}
~~~

## 07–08　保留原始內容並實跑反例

begin 只為核准路徑保存可重建的首次開工內容。優先使用逐位元組相符的 Git index 或 HEAD 物件。其餘必要文字副本留在本機使用者快取 Harness/v6，位置依序採 LOCALAPPDATA、XDG_CACHE_HOME、家目錄下的 .cache。快取不打包、不推送。先排除機敏檔與不相關產物，內建辨識無法涵蓋全部機敏資料。缺件時依提示的 SHA-256 查找原始版本，切勿用目前版本頂替。重訂範圍沿用第一次開工基準。二進位項目核對整檔雜湊、用途及實測。

產品反例宣告在自動檢查的 faults。先檢閱每個差異及實際命令。old 是候選版中唯一的原文片段，new 是只引入一種錯誤的替代內容，path 必須是同承諾的產品設計檔。test 指定必須失敗的測試，message 是該斷言失敗的可辨識片段，對應 assertions 也填相同的 failure。unittest 的失敗堆疊需能找到檔案及該行 quote。避免把敏感原始碼放進反例。

~~~json
{"id":"FAULT-6","claim":"CLAIM-6","test":"accept_profile.Product.test_rollback","path":"member.py","old":"with db:","new":"if True:","message":"rollback failed"}
~~~

執行 workflow.py test <id>。final 先在當前版本實測，核對斷言檔、引文與雜湊，再於獨立暫存目錄重跑正確版本與各反例。測試必須使用相對路徑並支援乾淨副本。此隔離保護工作檔案，命令仍以目前使用者身分執行。禁止指向正式服務或共用資料，先確認外部相依可安全重跑。無法安全執行就報告缺口。red 和 green 不可替代 final。

反例需要完整的測試報告、結束碼 1、目標具名測試 Failed，並核對該測試的斷言訊息。unittest 使用 verbose AssertionError，TRX 使用 UnitTestResult 的 ErrorInfo/Message，JSON 適配器失敗結果附 failure_kind 為 assertion 及 message。跳過、啟動錯誤、編譯失敗及逾時均無法作證。

## 09–11　逐段反查與交付

依[C4 實作核對](architecture.md)逐一核對元件的實際程式位置和直接呼叫。用同版 CASE 與收據反查結果，審查 JSON 一併填 code_map。

先獨立閱讀實際差異、測試和受影響的呼叫端。追查間接變更、額外通知、被刪除的檢查與需保留的舊行為。用 review-template <id> 取得 claims、changes、checklist 與 subject。old、new 各為 [一開始算的行號, 行數]，零行表示插入點。可用 `workflow.py trace <id> --change CHANGE-…` 在本機查看單段原文，不會寫入報告。機敏或二進位內容請在原處查閱。改名需核對刪除及新增兩側。每一段可以連結多項承諾。核對逐段內容與原始證據，再填入審查紀錄，不能按路徑自動批准。

- 延用[逐項判斷與引文](workflow.md#審查輸入)。每個 CLAIM 的 coverage 另填 assertions 與 implementation 兩段具體判斷，說明實際斷言、實作位置、沿用依據、呼叫端影響及未涵蓋風險。核對每個關鍵 FAULT 的失敗原因。獨立審查優先，無法取得時揭露自審理由，證據要求一致。
- changes 以每個 CHANGE 編號為鍵，填入 kind、tasks、claims、reason 與 impact。behavior、preserve、remove 另填 designs，保留行為填 baseline，移除行為的 decision 必須引用已確認決議，取代原檔時在設計的 removed_paths 列明原路徑。純改名在刪除側以 preserve 及 renamed_to 記錄目標。test 另填 cases，測試輔助檔補 helper 說明。technical 供純技術修改使用，填 unchanged 提供無行為影響的依據。無法解釋的行為列入阻擋缺陷，依問題修正程式或回到需求決議與 replan。
- 審查者負責判斷語意是否成立。工具核對清單、路徑、版本、關聯與實測證據。未宣告的業務語意仍需審查者找出。

~~~json
{"changes":{"CHANGE-範例":{"kind":"behavior","tasks":["TASK-2"],"claims":["CLAIM-1","CLAIM-2"],"designs":["BE-1"],"reason":"放寬名稱檢查至 100 字","impact":"會員表單與處理器邊界一致，核對 51、100、101 字"}}}
~~~

workflow.py trace <id> 輸出即時 JSON，--format markdown 輸出文字，--write 另存 TRACEABILITY.md。status --explain 和 summary 列出缺口。accept 與 retro 同步輸出帶版本的快照，判定以即時狀態為準。任何實作或測試異動均須重新實測及審查。只有 ACCEPTED 或 COMPLETE 可稱產品通過。
