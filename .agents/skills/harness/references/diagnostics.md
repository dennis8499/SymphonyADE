# 預檢、續接與交付

搭配 [v6 逐項承諾、證據與變更對照](consistency.md) 使用。

長需求先查 [規劃續作](planning-recovery.md)。`status <id> --compact` 顯示當前階段與決議，`doctor <id> --compact` 彙整各類缺件，`doctor <id> --item UAT-050` 顯示指定明細。計畫審查狀態以同版 `summary` 為準。

在工作區根目錄執行 [workflow.py](../scripts/workflow.py)。下列操作只讀取檔案和本機狀態，不安裝套件、不啟動服務、不執行計畫命令或驗證模型，也不會授權開工。

## 領域詞彙

`status --brief`、`preflight` 和 `summary` 的 language 顯示盤點狀態、核定數、待答題號與缺口。用 `glossary <id>` 讀取個別定義及專案異動。依[詞彙核定](ubiquitous-language.md)處理後再進入規格。環境診斷 `--environment` 可在等待回覆時使用。

## 環境預檢

在執行基準及送審之前使用 `workflow.py preflight <id>`。開工後只診斷環境，改用 `workflow.py preflight <id> --environment`。沒有參數的預檢仍會拒絕已開工的工作，以免重新產生規格覆蓋開工時的證據。

| 輸出 | 如何處理 |
|---|---|
| `blocked.planning` | 處理直譯器、專用環境、必要基準或產品報告格式的問題，再驗證及送審 |
| `blocked.implementation` | 核對相依的任務，保留其他可獨立進行的工作 |
| `blocked.acceptance` | 保留失效的 TEST 與 CASE。先用 `test <id> --only TEST-1` 執行無關的測試，恢復環境後補驗 |
| `probes` | 查看各項 `detail`。`WARNING` 是風險，`UNKNOWN` 需另查證，`OK` 僅代表該項預檢有結果 |

`state=READY` 只表示規劃預檢可以繼續。首次使用時專用環境由 bootstrap 建立。快取依 `UV_CACHE_DIR` 或平台預設目錄與上層權限估算，不寫入測試檔。Windows 權限、磁碟或自訂路徑仍可能導致實際安裝失敗。

- `tasks[]`、`checks[]` 和 local 基準可設定 `requires`，值為 `dotnet`、`docker`、`testcontainers`、`sqlserver` 的不重複清單。例如只有整合測試使用容器時，僅在該 TEST 加 `"requires":["testcontainers","sqlserver"]`。
- .NET 測試優先用 [TRX](product-results.md) 避免中文或英文摘要差異。必要時只執行系統 `dotnet --list-sdks`，不保證符合專案 SDK 版本。若測試專案參照 Testcontainers，預檢提示本機 Docker 端點風險。只有確實相依的檢查或任務受阻。自訂 Docker 端點與 SQL 連線需另行確認，工具不連線、不讀取密碼。找到端點不能證明容器可用。
- 每個任務動手前可用 `workflow.py preflight <id> --task TASK-1 --path src/File.cs --path tests/FileTests.cs` 核對相對於該 Repo 的路徑。遇到 `outside` 先核實範圍，必要時走 [replan](workflow.md)。空清單沒有授權效力。

## 續接與修訂

1. 先讀 `workflow.py status <id> --brief`。以 `phase`、`target`、`can_begin`、`revision` 和 `next` 決定下一步。`decisions` 最多列最後八筆，每筆最多 160 字。需要核對完整原話時按編號回查 `verification/ledger.json`。清單已回填且決議已入帳時，接著重驗，不重問已決事項。
2. 驗證有缺口或草稿有變動時，讀 `workflow.py status <id> --explain`。`changed_inputs` 是相對於已發布版本的差異，`changed_sources` 也可能包含開工後允許的產品修改。`scope` 區分核准、擴充及範圍外的檔案，已忽略的舊建置產物只列數量。要查完整清單才執行 `replan <id>`。
3. 用 `workflow.py revision-template <id>` 預覽修訂，補寫修訂原因、決議、驗證與限制。`changes` 比較草稿和上次發布，列出新增、移除、編輯及全域欄位。`affected` 依新舊關聯推導 REQ、AC、CASE、MUT、三層設計、任務和測試，包含相依任務。未連結的全域規則與程式語意仍須人工追查。保留原缺陷編號，將非阻擋文字修正集中在下一版，修改輸入後一次重驗及重審。範本不發布計畫。
4. `workflow.py review-template <id>` 依當前階段輸出待審編號、來源、關聯、收據與既有缺陷。由審查者另外撰寫[審查紀錄](workflow.md)，禁止用產生器代填判斷。

若舊版只有 `begin`、缺少能與該版審查配對的 `authorize`，`unconfirmed_start=true` 且 `target=plan`。先保留原變更並核對使用者指示。歷程中已有實作指示但目前版本失效時，`authorization_valid=false`，不可依歷史目標開工。

## 交付狀態

交付前查 `workflow.py summary <id>`，保留輸出的版本、檢查明細、阻擋原因和下一步。只按同版有效的 final 收據陳述產品結果，其他執行可另列為歷史觀測。發現外部報告與事件紀錄不一致時，指出差異及補證方式。

| state | 可報告的結果 |
|---|---|
| DRAFT | 計畫仍在準備或待審 |
| PLAN READY | 計畫審查通過。依 `can_begin` 區分等待指示及已登錄指示，兩者都尚未開工 |
| IMPLEMENTED | 任務範圍內有修改，待驗證、實作審查或驗收，以 `phase` 為準 |
| UNVERIFIED | 尚有任務或必要驗證未完成。列出缺少的檢查與情境 |
| BLOCKED | 驗證失敗、審查受阻、證據失效或無法核對歷程。列出原因，不能沿用舊版通過紀錄 |
| ACCEPTED | 同版產品驗收通過，待回顧 |
| COMPLETE | 同版產品驗收及回顧完成 |

## 對話示例

依當下結果選用一種開場，另附實際版本、明細及可開啟的證據。回報受阻時保留目前階段，確認退回後再標示重做的階段。

> **【Harness｜06 計畫審查｜已完成】**
>
> 會員名稱的開發計畫已通過審查，本次規劃到此結束。產品尚未修改，100 字儲存與拒絕時保留原值仍待實測。若要接續開發，可回覆「請依這份計畫實作」。

下列兩例由外部執行器操作。只將自己判讀的部分寫成第一人稱。

> **【Harness｜08 自動化驗證｜受阻】**
>
> 執行器在副本移除回滾後，預期測試會失敗，實測仍通過。目前無法證明寫入失敗時會保留原值。執行器需回到第 07 階段補上資料比對並重跑，我再判斷新測試能否抓出錯誤。你不用另外操作。

> **【Harness｜03 規格定義｜重新執行】**
>
> 你已確認只含空格的名稱要視為空值，其他已核定用語沿用。執行器補上半形與全形空格的拒絕案例，重驗模型後再送審計畫。我對照三層設計，說明哪一層還可能接受空白名稱。

> **【Harness｜11 回顧改善｜已完成】**
>
> 會員名稱更新已通過同版驗收，回顧也已完成。100 字應完整儲存，實測讀回相同內容。101 字應拒絕並保留原值，實測更新遭拒、原值不變。已在回顧記錄下次調整欄位時要保留的邊界測試，本次工作已結束。
