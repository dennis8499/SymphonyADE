# 回歸規則、靜態檢查與 CI

以下命令在工作區根目錄執行。`workflow.py` 代表 `python -I -B -X utf8 .agents/skills/harness/scripts/workflow.py`。新工作由 `init` 保存 `verification/guards-base.json`。遇到沒有規則快照的 6.1 工作，保留原件並以原版續作。採用新版請另建代號。

## 規劃與改動

1. 用 `workflow.py guard work-a` 查已命中規則、來源及缺口。`preflight`、`plan` 和 `replan` 比較任務與規則的實際 Repo 及檔案或目錄範圍。測試型規則要有本次唯一的完整方法名、斷言路徑與指定失敗訊息，且能對上本版的 CLAIM、CASE、TEST 和 FAULT。目錄不能供應執行命令。
2. 可在 `plan.json` 加入 `"import_rules": [{"id":"REG-IO","repo":"member","paths":["member.py"],"language":"python","forbid":"smtp"}]`。語言可選 `python` 或 `csharp`，路徑為明確檔案或以斜線結尾的目錄。範例會拒絕新增 `smtp.client`，允許 `smtp_tools`。既有違規未新增時不重報。繼承規則不可用本地同名規則遮蔽。
3. 授權開工後先用 `workflow.py lint work-a`。`--task TASK-1` 只供局部查詢。需要 C# 時，在專案根目錄明確執行 `python -I -B -X utf8 .agents/skills/harness/scripts/bootstrap.py --setup-csharp`，使用獨立鎖定環境。掃描不安裝套件、不載入產品。
4. 正式 `test`、`test --only`、`observe` 會掃描所有變更。確定違規為 FAIL（1），解析不完整為 UNVERIFIED（2），停止成功路徑。red 可以在明確違規時記錄產品失敗。NEEDS_REVIEW（2）可繼續取證。PASS（0）仍須完成產品實測、審查和驗收。

Python AST 針對 app、router 裝飾器、DTO 及直接匯入。C# 語法樹核對 Map 動詞、Route 與 Http 動詞、DTO、using 及別名。HTML 表單、SQL 建表和 JS／TS 路由只支援可辨識的宣告。`limits` 列出未支援的檔案。這些檢查不解析完整呼叫圖、型別、反射、間接依賴或所有框架語法。

## 待查項目

`review-template` 的 `static_review` 列出每個待查 ID。通過前在實作審查 JSON 以各 ID 為鍵，填入判斷、解析值、對應 TECH 與本次實測。`quote` 須能在該 CASE 的具名結果或人工觀測找到，需由審查者核對語義。以下節錄假設測試已觀測路由。

~~~json
{"static_review":{"STATIC-替換為本版編號":{"judgment":"核對路由表與會員更新的成功回應","value":"POST /me/profile","basis":"TECH-005","test":"TEST-1","case":"CASE-01","quote":"accept_profile.Product.test_api_CASE-01"}}}
~~~

動態匯入需提供實際模組名，`basis` 指向適用的限制 ID。未設限制時填 `import`。不得覆蓋明確違規。改動產品或重新取得證據後重新審查。

## 回顧與共用

先驗收，從 `guard` 的 `sources` 複製來源鍵。已解決的 P0、P1、阻擋或重複缺陷必須逐一處置。既有行為決議也可提案。完成 `retrospective.md`，在工作目錄建立 `prevention.json`，例如下列節錄。

~~~json
{
  "schema": 1,
  "items": [
    {"source":"plan-review/<事件摘要>/PC-1","id":"REG-NOTIFY","kind":"test","repo":"member","paths":["member.py"],"claim":"CLAIM-9","case":"CASE-01","check":"TEST-1","test":"accept_profile.Product.test_no_notification","fault":"FAULT-9"},
    {"source":"plan-review/<事件摘要>/PC-2","id":"REG-IO","kind":"forbid_import","bad":"bad.txt","good":"good.txt"}
  ]
}
~~~

匯入規則須指向計畫已登記的限制，提供恰好一次命中與零次命中的兩份純文字程式片段。無法自動化時用 `kind=manual`，只填 `source`、`kind`、`reason`、`evidence`、`owner`、`recheck`。人工處置和練習工作不能發布。未要求處置的工作可直接完成回顧。

~~~sh
workflow.py retro work-a
workflow.py guard work-a --publish REG-NOTIFY
workflow.py guard work-a --publish REG-NOTIFY --apply <proposal> --quote "同意更新專案回歸規則"
workflow.py guard work-b --retire REG-NOTIFY --reason "已停用此入口"
~~~

只在使用者對本次預覽另行說出同意原話後才套用。退役同樣需要預覽、原因、同意和提案摘要。替換舊規則時在處置附 `replaces`，含 `version` 和舊項目依 `workspace.hash_object` 計算的 `digest`。鎖衝突或過期時重查，保留他人鎖檔。目錄 `.harness/guards.json` 更新僅影響新工作。`catalog_changed` 表示目前目錄已不同。拒絕共用不影響結案。

## 交付查驗

`workflow.py gate work-a --target verify` 只讀既有證據。`plan` 需要代表情境、C1～C3 檢查及計畫審查通過，`verify` 另需授權、同版最終驗證及待查結清，`accept` 另需 C4 對照、實作審查和實際驗收，`complete` 再核對回顧。只有 PASS 與 0 放行。FAIL 為 1、UNVERIFIED 為 2、WAITING_DECISION 為 3。CI 還要核對 JSON 的 schema=1、工作代號、目標及 exit_code。保留原工作目錄、相同產品位元組與 Git 物件。非 Git 本機基準無法重建時回 BASELINE_MISSING，回原環境查驗，不可用現況補造基準。
