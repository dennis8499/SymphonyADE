# 從需求情境到實際程式

規劃時先讓需求方看懂功能，再讓開發者從同一個情境追到各端責任。以[會員範例](../assets/member/plan.json)和[調撥範例](../assets/example-plan.json)對照欄位。圖與表由指令從結構化資料重建。變更請改回輸入並重驗。

## 01～03　先寫使用者能辨認的結果

- 在 plan.json 填入 audience、outcome、non_goals。在需求帳寫明 current、goal、scope，將現況依據與尚待開發的目標分開。記錄誰在什麼情況需要這項變更、原本的限制、預期差異和保留行為。
- 先依原話、決議與舊版獨立推導各 CASE。以 given、steps 或 when、then 寫出前提、操作、成功或拒絕後的結果及禁止的副作用。按需填 feature，沿用既有領域詞。僅有狀態碼時補上對使用者的影響。
- plan.summary_cases 是依閱讀順序排列的 CASE 編號。每項 AC 的每個功能、每項 CLAIM 至少選一例。按實際行為納入主要成功、臨界值、拒絕、例外和保留案例。完整清單仍走原有驗證。例，100 字應完整儲存，直接向介面送 101 字應拒絕、零寫入並保留原值。分清表單限制與直接呼叫的差別。

## 04　建立 C1～C3

在 plan.architecture 只維護一份有方向的關係圖。先從 context.md、ledger.sources、REQ、已確認決議和實際提供端核對系統邊界。找不到依據時標明缺口，補查或走待決流程。新設計標明預計行為與依據，禁止假造現況。

| 欄位 | 如何填寫 |
|---|---|
| system | name 和 responsibility，描述一個目標系統的業務責任 |
| actors | 每筆 ACT- 編號、kind 為 person 或 external、name、responsibility。只列直接互動者，排程或上游服務也可作為外部來源 |
| containers | 每筆 CTR- 編號、name、technology、responsibility。按應用程式與資料儲存的真實邊界劃分，同庫可有多個容器 |
| components | 每筆 CMP- 編號、name、responsibility、所屬 container 編號及 designs 清單。對應各項適用的 FE、BE 或 DB 設計，每項設計恰有一個歸屬 |
| relationships | 每筆 LINK- 編號、from 和 to 為 ACT 或 CMP 編號、label 寫明傳什麼及作用、protocol 寫明介面或技術、claims 引用各元件端的行為承諾。跨系統邊界另填白話 purpose。動態分派填 dynamic 為 true |

清單編號用 id。每個相關容器都展開此次修改與直接相依，沿用的元件依[三層契約](layers.md)指定 reuse 和回歸測試。每個需要獨立定位的程式元素建立一項設計，同一元件可含多個設計。缺少資料時保留草稿。單一純函式也要說明使用者、所在應用、運算元件與介面，無關的層依據現況標成 na。

- C1 將內部端點收合為目標系統，說明各角色與外部系統的目的。
- C2 將元件收合至容器，檢查傳遞方向、資料擁有者、技術及通訊協定。
- C3 每次展開一個容器，鄰接的其他容器只顯示邊界。對照每個元件的輸入輸出、前後狀態、拒絕或回滾、設計位置及任務。用同一筆成功和失敗資料逐端試算。

## 05～06　驗證與計畫審查

1. 查看 preflight 的 architecture，完成任務、檢查與回歸規則後重跑 bootstrap。核對 results.json 的 ARCH-CASES 和 ARCH-C1～ARCH-C3，與契約、模型、變異測試一起判讀。欄位或行為限制只在獨立 AC 及設計契約中定義。涉及變更的圖文敘述必須能追到 CLAIM、CASE、TASK、TEST。
2. 用 plan 產生 PLAN.md，先從代表情境核對功能與範圍。再對照實際來源逐張檢視圖、關係表與三層文件，檢查方向、依賴、遺漏和矛盾。讀圖環境未支援 Mermaid 時核對同源文字表。
3. 用 review-template 逐項審查 ARCH-CASES、ARCH-C1、ARCH-C2、ARCH-C3。分別記錄判斷及具體來源引文。情境引用 scenarios.json 所選案例的前提、步驟或結果。C1～C3 各引用 plan.json 該層的名稱或責任原文。反查有無漏列的角色、旁路、重送或額外寫入。工具核對結構與證據關聯，審查者核對業務語意。仍有疑點列阻擋缺陷。只有通過本版審查才能 READY，需等產品才能判斷的觀測列入待實測。
4. 沿用 v6 格式。舊工作交由原工具續作。用新版重訂計畫時保存原件、補齊情境與架構，重新驗證、產生計畫及審查。未授權不開工。

## 07～10　實作並核對 C4

1. 核對本版授權和 begin 結果。依 C3 找到受影響的程式入口、類別、方法、欄位或資料表，按 TASK 及 [BDD／TDD](phases/07-implementation.md) 實作。比對直接呼叫、保留行為及禁止副作用。設計邊界有變走 replan，保留開工前 PLAN.md。
2. 依[產品驗證](product-results.md)執行 lint、完整 final 測試、必要反例和人工觀測。動態關係或無解析器的路徑，預先在對應具名測試宣告 runtime 通道或指定人工觀測，保留真實執行證據。不得用無關的成功測試、預期值或過期版本代替。
3. 實作審查用 review-template 的 code_map 填入實作審查 JSON。核對現版程式與開工基準後填寫，保留原有 changes、coverage 和 static_review。以下為會員範例的局部資料，實際送審需涵蓋所有適用設計與關係。

~~~json
{
  "code_map": {
    "elements": {
      "BE-1": {"component":"CMP-2","symbol":"update_profile","line":2,"detail":"update_profile(db, member_id, form) 先檢查身分及名稱，再執行單筆交易，回傳狀態與名稱或錯誤碼。"}
    },
    "links": {
      "LINK-3": {"source":"BE-1","target":"DB-1","line":9,"anchor":"UPDATE members","check":"TEST-1","case":"CASE-04","test":"accept_profile.Product.test_api_CASE-04","claim":"CLAIM-4","judgment":"以本人主鍵限定 UPDATE，核對 100 字讀回與另一人的原值。"}
    }
  }
}
~~~

- elements 逐項列設計、C3 歸屬、實際符號、從 1 開始的宣告行與 detail。寫明實際簽章、參數和回傳值、交易或錯誤處理。前端寫操作和事件，資料層寫結構、鍵和約束。位置取自各設計的 repo 和 path。沿用元素也要核對。
- links 每條關係的 source、target 填該端的設計編號或 ACT 編號。line 和 anchor 指向發起端的直接呼叫，外部發起時指向接收端入口。靜態入口行號須與 elements 的宣告位置一致。只用可公開的最短識別片段。填入同一承諾、案例、檢查和具名測試，人工項 test 使用 CASE 編號。動態關係的自動測試另填 channel，引用同版實測名稱。判斷需說明該證據能確認什麼、尚有哪些限制。
- 使用 review-implementation 送審。核對 trace 的 code_map、metrics、gaps 及逐段差異，再用 accept 驗收。TRACEABILITY.md 逐元件顯示已審查的 C4 圖、程式位置、直接相依及實測收據。只讀查驗不執行產品或解析器。輸入或產品版本異動後重新取得相符的驗證及審查。
