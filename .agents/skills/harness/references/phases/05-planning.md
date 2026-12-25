# 05 執行規劃

**交接重點**　說明任務順序、各項如何測試與環境缺口。列出已產生的計畫、三層文件及情境，標明仍待審查。

> **【Harness｜05 執行規劃｜進行中】**
>
> 表單、後端和資料表都要調整長度限制。我先排出修改順序，替各項任務配好驗收案例，確認測試環境可用後再交出計畫草稿。這一步還不會修改產品。

[情境與架構驗證](../architecture.md)　檢查代表情境與 C1～C3 圖文，從一項具體結果追到元件、任務與驗收。補正所有架構缺口後重跑驗證。

[統一領域語言](../ubiquitous-language.md)　檢查 preflight 的 language 與工作範圍。發布後逐項核對 GLOSSARY.md、計畫、設計、JSON 和 Gherkin 的詞彙編號。

依[逐項承諾與實測](../consistency.md)核對本階段的必備資料。

按[執行契約](../workflow.md)完成 plan.json。每項任務交付一段可展示或可測試的行為，指定 Repo、修改檔、前置任務、AC 與可觀察產物。跨庫破壞性重構先擴充相容介面，再分批遷移，最後移除舊契約。

自動檢查依[測試報告契約](../product-results.md)指定測試名稱與報告來源。檢查新增情境無法只靠舊測試總數通過。

送審前執行 `workflow.py preflight <id>`，依[環境預檢](../diagnostics.md)區分規劃、實作、驗收的相依。修正報告格式，將尚無法實跑的整合情境列入風險並保留驗收要求。修訂既有版本先讀 `revision-template <id>`，合併同一批非阻擋文字修正後再重驗。

逐項模擬前置任務的交付物能否滿足下一項任務的輸入。檢查命令以專案已有工具為準，確認工作目錄、成功訊號、必要案例數及證據位置。每個 TEST 列出實際涵蓋的 CASE，逐一反查 AC、TASK、REQ 與必要消費端。每個產品驗收寫明操作、客觀門檻和保存方式。v6 計畫也是驗證輸入，完成後重跑 bootstrap，核對 contract、三引擎、變異測試與實證。執行 workflow.py plan，逐例核對 PLAN.md、scenarios.json 和 scenarios.feature 的前提、輸入與結果及版本。v6 同時檢查 FRONTEND.md、BACKEND.md、DB-TABLES.md。
