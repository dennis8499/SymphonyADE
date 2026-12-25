# Codex Multi-Agent V2 支援｜後端開發文件

**正式版**　計畫審查 PASS　規格驗證 VERIFIED

內容版本 `673b58ac5f7084881fc531e0c3a538980b33490291827835e124a44ddfafddec`

[統一領域語言](GLOSSARY.md) · [開發計畫](PLAN.md) · [需求快照](request.json) · [情境](scenarios.json) · [驗證結果](verification/results.json) · [反例](verification/counterexamples.json)

[本版審查紀錄](reviews/414d4a1d180db1acbbfbd3400cbedf725b8730b5b3fed710287498ec03b95bbf.json)

## BE-01　Codex 設定組成與 CLI 驗證（修改）

沿用現有 scope-aware TOML draft/save，提供正整數設定與 strict-config 相容性診斷。

契約核對 **PASS**　修改，核對 2 個欄位，src/SymphonyADE.Agents.Codex/CodexConfiguration.cs · CodexSession

技術名稱　TECH-001、TECH-002、TECH-005

- 位置　app / src/SymphonyADE.Agents.Codex/CodexConfiguration.cs · CodexSession
- 現況 SHA-256　b901569e2c91bc0bac71d8c9e06bac4bc999bc2ccad8ad6cceccdc77d45b151f

| 項目 | 設計與操作 | 依據 |
|---|---|---|
| 公開介面與方法 | WebView configurationDraft / configurationSave。 | CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07 |
| 請求與 DTO | workspace 或 project partial TOML；UI 傳來的 positive safe integer 轉成 TOML integer，features.multi_agent_v2 bool 與可選 agents.max_concurrent_threads_per_session integer。 | CLAIM-01, CLAIM-02 |
| 回應與 DTO | 回傳合併後有效設定、validation result 或可定位的 CLI unsupported error。 | CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07 |
| 業務規則 | DOM 數字欄位先由 FE 轉為數值型別；BE/TOML 層只接受 integer，字串 "2" 不作隱式轉型。空白移除本層 concurrency override；正整數原值寫入；V2=true 且明確 agents.enabled=false 時在啟動 CLI 前拒絕，不自動啟用工具；strict-config 不接受的 CLI 設定不可靜默略過。 | CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07 |
| 權限 | 沿用使用者已選的 workspace/project 設定 scope，不能寫入另一層或全域 CLI 設定。 | 背景 · 設定寫入範圍由既有 workspace/project scope 控制；無新增使用者身份或權限模型。 |
| 錯誤碼 | 無效輸入在執行工作前拒絕；V2 與明確停用的 agents.enabled 衝突時顯示可理解的設定錯誤且不改寫原值；CLI 不支援 feature/key 時回報 CLI 版本及原始可讀原因。 | CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07 |
| 交易範圍 | 先建立 TOML draft 並完成驗證，再保存單一設定 scope；失敗時不覆寫原值。 | 背景 · 沿用單一 workspace/project TOML save，沒有跨記錄或資料庫交易承諾。 |
| 資料存取 | 沿用 ConfigurationCommands 現有 TOML 持久化；不新增本機設定表。 | CLAIM-01, CLAIM-02, CLAIM-07 |


### 逐項承諾

| 承諾及來源 | 條件 → 預期 | 禁止的副作用 | 風險與驗法 | 案例 | 設計與任務 | 檢查 |
|---|---|---|---|---|---|---|
| CLAIM-01, TERM-001, TERM-002, REQ-1, REQ-2, AC-01 | 載入或編輯完整開發模式設定 → multi_agent_v2 預設 false 且只有明確啟用才設 true；若明確 agents.enabled=false 與 V2=true 衝突，啟動 CLI 前拒絕且不改寫使用者設定 | 範本預設啟用 V2，或靜默啟用明確停用的 agents.enabled | standard · 讀回設定 TOML 與一般設定控制項 | CASE-01, CASE-02, CASE-35 | FE-01, BE-01, BE-04, TASK-02 | TEST-01 |
| CLAIM-02, TERM-001, TERM-002, REQ-1, REQ-4, AC-01 | 設定單一 Codex CLI 工作階段子 Agent 上限 → 留白沿用 CLI default、正整數原值寫入 | 0、負數、非整數寫入；改變 SymphonyADE task concurrency | standard · 核對一般設定 draft/save、TOML 及 global/project task parallelism | CASE-01, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22 | FE-01, BE-01, BE-04, TASK-02 | TEST-01 |
| CLAIM-06, TERM-001, TERM-002, REQ-1, AC-04 | 宣告某 Codex CLI 版本支援 V2 → 該版本接受實際設定組合且產生可解讀的 child event receipt，才列為支援；未知或拒絕的 key/payload 必須回報版本和原因，不得靜默降級。 | 在設定或事件不支援時靜默降級或宣稱成功 | standard · 版本化 CLI 相容性矩陣與 sanitized runtime evidence | CASE-21 | FE-01, BE-01, BE-03, TASK-01, TASK-02, TASK-04 | TEST-04, TEST-07, TEST-08 |
| CLAIM-07, TERM-002, REQ-4, AC-05 | 開發者在 Codex 偏好設定編輯子 Agent 上限欄位 → Blank removes the current-scope override; the browser numeric value must correspond to the visible input, normalize to a positive safe integer, and persist as a numeric TOML integer. Mismatched, fractional or unsafe values are rejected while preserving the prior setting. | 把 DOM 字串直接寫成 TOML 字串或在無效輸入時覆寫既有設定 | standard · 以 DesktopTests 的真實 WebView 表單檢查 valueAsNumber、configurationSave 與設定讀回 | CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33 | FE-01, BE-01, TASK-02 | TEST-05 |

| 欄位 | 邏輯型別 | 必填 | 限制 |
|---|---|---|---|
| features.multi_agent_v2 | boolean | 是 | 無額外限制 |
| agents.max_concurrent_threads_per_session | integer | 否 | 最小 1 |

### 欄位對照

| 驗收 | 語意 | 依據 | 各層位置 | 轉換 |
|---|---|---|---|---|
| AC-01 | TERM-001 Codex CLI Multi-Agent V2 | 完整開發範本 multi_agent_v2=false；Q-01 A。 | FE-01.Multi-Agent v2 ↔ BE-01.features.multi_agent_v2 | 原值 |
| AC-01 | TERM-002 子 Agent 並行上限 | Codex CLI config reference；Q-03 A。 | FE-01.子 Agent 並行上限 ↔ BE-01.agents.max_concurrent_threads_per_session | 原值 |

### 驗收與回歸

| 需求與案例 | 前提及操作 | 預期結果 | 任務 | 檢查 | 辨認偏差 |
|---|---|---|---|---|---|
| REQ-1, REQ-2, REQ-4, AC-01, CASE-01, CLAIM-01, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，使用完整開發範本並留白子 Agent 上限。 | multi_agent_v2=false，並無本層 concurrency key。　[null,null] → ["valid",false,null,null] | TASK-02 | TEST-01 | MUT-01 |
| REQ-1, REQ-2, AC-01, CASE-02, CLAIM-01 | 開發者開啟一般 Codex 執行環境設定。，啟用 V2 並留白上限。 | V2 設為 true，CLI 上限沿用預設。　[true,null] → ["valid",true,null,null] | TASK-02 | TEST-01 | — |
| REQ-1, REQ-4, AC-01, CASE-03, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，啟用 V2 並輸入 2。 | CLI 上限為 2；SymphonyADE 任務並行值不變。　[true,2] → ["valid",true,2,null] | TASK-02 | TEST-01 | MUT-02 |
| REQ-1, REQ-4, AC-01, CASE-04, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，V2 關閉但填入 CLI 子 Agent 上限 1。 | V2 保持關閉，子 Agent 上限獨立保留。　[false,1] → ["valid",false,1,null] | TASK-02 | TEST-01 | MUT-02 |
| REQ-1, REQ-4, AC-01, CASE-05, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，填入 0。 | 在執行前拒絕且不保存本次設定。　[true,0] → ["reject",false,null,null] | TASK-02 | TEST-01 | MUT-03 |
| REQ-1, REQ-4, AC-01, CASE-06, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，填入 -1。 | 在執行前拒絕且不保存本次設定。　[true,-1] → ["reject",false,null,null] | TASK-02 | TEST-01 | — |
| REQ-1, REQ-4, AC-01, CASE-07, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，直接送入非整數型別。 | 拒絕輸入，無 TOML 寫入。　[true,0.5] → ["reject",false,null,null] | TASK-02 | TEST-01 | — |
| REQ-1, REQ-4, AC-01, CASE-08, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，V2 關閉且 child limit 留白。 | V2 關閉、CLI 上限沿用預設、SymphonyADE 主任務並行設定完全不變。　[false,null] → ["valid",false,null,null] | TASK-02 | TEST-01 | — |
| REQ-1, REQ-4, AC-01, CASE-22, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，A string value "2" reaches settings parsing from TOML or a direct configuration caller. | Reject the value before CLI validation and do not persist this settings change.　[true,"2"] → ["reject",false,null,null] | TASK-02 | TEST-01 | MUT-04 |
| REQ-1, REQ-2, AC-01, CASE-35, CLAIM-01 | 開發者開啟一般 Codex 執行環境設定。，Advanced TOML explicitly sets features.multi_agent_v2=true and agents.enabled=false. | Reject the incompatible configuration before CLI startup; agents.enabled remains false and child-agent tools are not automatically enabled. The product assertion separately compares the original Advanced TOML string before and after rejection and requires byte-for-byte equality.　[true,null,false] → ["reject",false,null,false] | TASK-02 | TEST-01 | MUT-18, MUT-19 |
| REQ-1, AC-04, CASE-21, CLAIM-06 | 工作區安裝某一個宣告支援版本的 Codex CLI。，在宣告支援的 CLI 版本上檢查所有輸出的 multi-agent 設定（既有開關、V2 開關與子 Agent 上限），再觀測受控的獨立唯讀派工。 | 只有 strict-config 和實際子 Agent 生命週期事件都已證實的 CLI 版本才列為支援；若不支援，回報版本與拒絕原因且不可靜默降級。 | TASK-01, TASK-02, TASK-04 | TEST-04, TEST-07, TEST-08 | — |
| REQ-4, AC-05, CASE-23, CLAIM-07 | The developer edits the child-agent limit in the visible Codex preferences form.，Enter 2 in the child-agent limit number control. | Save numeric integer 2 and read it back unchanged.　["2",2] → ["valid",2] | TASK-02 | TEST-05 | MUT-11 |
| REQ-4, AC-05, CASE-24, CLAIM-07 | The developer edits the child-agent limit in the visible Codex preferences form.，Clear the child-agent limit field. | Remove this scope override and leave the CLI default in effect.　["",null] → ["valid",null] | TASK-02 | TEST-05 | MUT-12 |
| REQ-4, AC-05, CASE-25, CLAIM-07 | The developer edits the child-agent limit in the visible Codex preferences form.，Enter 0 in the child-agent limit field. | Keep the entered text visible and do not save the settings.　["0",0] → ["reject",null] | TASK-02 | TEST-05 | — |
| REQ-4, AC-05, CASE-26, CLAIM-07 | The developer edits the child-agent limit in the visible Codex preferences form.，Enter -1 in the child-agent limit field. | Keep the entered text visible and do not save the settings.　["-1",-1] → ["reject",null] | TASK-02 | TEST-05 | — |
| REQ-4, AC-05, CASE-27, CLAIM-07 | The developer edits the child-agent limit in the visible Codex preferences form.，Enter 0.5. The browser reports valueAsNumber as 0.5, which must not be truncated into an integer. | Keep the entered value visible and do not save the settings.　["0.5",0.5] → ["reject",null] | TASK-02 | TEST-05 | MUT-13 |
| REQ-4, AC-05, CASE-28, CLAIM-07 | The developer edits the child-agent limit in the visible Codex preferences form.，Enter 1 in the child-agent limit field. | Save numeric integer 1 and read it back unchanged.　["1",1] → ["valid",1] | TASK-02 | TEST-05 | MUT-11 |
| REQ-4, AC-05, CASE-29, CLAIM-07 | The developer edits the child-agent limit in the visible Codex preferences form.，The form value is 2 but the normalized integer supplied to save is 1. | Reject the mismatched value and leave the existing setting unchanged.　["2",1] → ["reject",null] | TASK-02 | TEST-05 | MUT-14 |
| REQ-4, AC-05, CASE-30, CLAIM-07 | The developer edits the child-agent limit in the visible Codex preferences form.，Enter Number.MAX_SAFE_INTEGER in the child-agent limit field. | Save the exact integer value and read it back unchanged.　["9007199254740991",9007199254740991] → ["valid",9007199254740991] | TASK-02 | TEST-05 | MUT-11 |
| REQ-4, AC-05, CASE-31, CLAIM-07 | The developer edits the child-agent limit in the visible Codex preferences form.，Enter the first integer above Number.MAX_SAFE_INTEGER. | Keep the entered value visible and do not save the settings.　["9007199254740992",9007199254740992] → ["reject",null] | TASK-02 | TEST-05 | MUT-14, MUT-15 |
| REQ-4, AC-05, CASE-32, CLAIM-07 | The developer edits the child-agent limit in the visible Codex preferences form.，Enter 2.0 in the step-one child-agent limit control; valueAsNumber is 2. | Save numeric integer 2 and read it back unchanged.　["2.0",2.0] → ["valid",2] | TASK-02 | TEST-05 | MUT-11, MUT-16 |
| REQ-4, AC-05, CASE-33, CLAIM-07 | The developer edits the child-agent limit in the visible Codex preferences form.，Enter 2.0000000000000001; the browser reports valueAsNumber as 2.0 after numeric precision rounding. | Reject the exact text/value mismatch, preserve the previous setting, and do not save.　["2.0000000000000001",2.0] → ["reject",null] | TASK-02 | TEST-05 | MUT-14, MUT-17 |

- TEST-01　執行 SettingsTests 單元測試，逐例檢查預設、opt-in、留白、正整數（包含高於 JavaScript MAX_SAFE_INTEGER 的 Advanced TOML 整數）、零／負數／非整數與 TOML 型別拒絕，並確認主任務併行設定不變；另以 CASE-35 檢查 V2 開啟時明確停用 agents.enabled 會在 CLI 啟動前被拒絕。產品測試先保存 Advanced TOML 原字串，再呼叫 Effective，並比較拒絕前後原字串。。所有列名案例通過；Advanced TOML 允許正整數原值（包括高於 JavaScript MAX_SAFE_INTEGER 的整數），並在啟動工作前拒絕零、負數、非整數與字串型別；無效設定不改寫 CLI 預設。JavaScript MAX_SAFE_INTEGER 僅是 WebView 輸入型別邊界。CASE-35 的模型只驗證 agents.enabled=false 的語意值在拒絕後仍為 false；產品斷言另以字串逐字比較驗證 Advanced TOML 拒絕前後 byte-for-byte 相同。
- TEST-04　對每個宣告支援的 codex --version，在隔離工作目錄中檢查既有 features.multi_agent、V2 flag、agents.max_concurrent_threads_per_session 的 TOML 組合（留白／正整數），並執行含兩個獨立唯讀工作的受控回合；保存 sanitized 開始／完成事件 JSON、threadId 關聯及版本。遇到不支援的 key 或事件時，確認有明確版本診斷且不靜默移除設定或把主任務標成 V2 成功。。每個宣告支援版本均接受其版本化設定對映並產生可解析 child lifecycle receipt；至少一個不支援版本被明確阻擋，設定不被靜默移除。
- TEST-05　以 DesktopTests 的 WebView 偏好設定表單輸入數字，核對 DOM 字串和值的正規化、configurationSave、TOML integer 型別與讀回；涵蓋空白、零、負數、小數、錯誤解析配對及安全整數上界。。輸入 2、2.0 及最大安全整數後均以相同 numeric integer 讀回；空白移除本層 key；0、負數、小數、不配對（含高精度小數被 IEEE-754 舍入的情況）或超出安全上界的數值不得儲存，且舊設定不變。
- TEST-07　以 strict-config refusal 與版本 fixture 核對未知設定診斷的版本、欄位名稱與遮蔽，並固定 V2 只允許已有 child lifecycle receipt 的 0.179.0。。診斷包含 CLI 版本與可辨識拒絕原因；unknown field 只回報欄位名；0.179.0 通過版本閘門、0.180.0 被拒絕。
- TEST-08　先設定 ADE_TEST_CODEX=1，再用 installed Codex CLI 直接呼叫 CodexSession.Validate；檢查 V2=true／legacy=false／limit=2、V2=false／limit=2 及 unknown-field refusal。Start 對 ValidateMultiAgentSettingsForRun 的呼叫由 C4 code review 核對。。CLI 0.179.0 strict-config 接受 V2 與 cap-only 組合；unknown field 拒絕訊息含 CLI 版本與欄位名。此項實測 validation helper，實際 Start 呼叫由 C4 code review 核對。

## BE-04　Codex 有效設定正規化與衝突驗證（修改）

在 CLI adapter 使用設定前驗證合併後的 V2／子 Agent 設定，避免無效型別或互斥選項進入工作階段。

契約核對 **PASS**　修改，核對 0 個欄位，src/SymphonyADE.Core/RunSettings.cs · RunSettings

技術名稱　TECH-001、TECH-002、TECH-008

- 位置　app / src/SymphonyADE.Core/RunSettings.cs · RunSettings
- 現況 SHA-256　465897d8bfde1e01c904dd25070751760c7eb46053db305ea1d3b114b39e5b0e

| 項目 | 設計與操作 | 依據 |
|---|---|---|
| 公開介面與方法 | RunSettings.Effective()。 | CLAIM-01, CLAIM-02 |
| 請求與 DTO | Restricted、workspace 與 project scope 合併後的 Codex TOML 設定。 | CLAIM-01, CLAIM-02 |
| 回應與 DTO | 符合 CLI 型別與範圍的有效 JsonObject；不符時在啟動 CLI 前回報 InvalidDataException。 | CLAIM-01, CLAIM-02 |
| 業務規則 | V2=true 且 agents.enabled 明確為 false 時拒絕且不改寫來源；max_concurrent_threads_per_session 留白保留 CLI 預設，非空值只接受正 TOML 整數。JavaScript MAX_SAFE_INTEGER 只限制 WebView 輸入正規化，不限制既有 Advanced TOML 整數。 | CLAIM-01, CLAIM-02 |
| 權限 | 只讀取既有各 scope 設定並產生有效合併結果，不提高工具權限或改變設定寫入 scope。 | 背景 · 沿用 workspace/project scope 和 Codex CLI 權限設定，無新增身份或授權。 |
| 錯誤碼 | 明確回報 V2 與 agents.enabled=false 衝突或 child limit 非正整數；不得靜默轉型或降級。 | CLAIM-01, CLAIM-02 |
| 交易範圍 | 純設定合併與驗證，不開啟持久化交易。 | 背景 · 有效設定建立期間沒有資料寫入或跨資源交易。 |
| 資料存取 | 不寫入設定來源；由既有 configurationSave 負責單一 scope 持久化。 | 背景 · 驗證失敗不變更原始 TOML；持久化仍由既有設定儲存流程執行。 |


### 逐項承諾

| 承諾及來源 | 條件 → 預期 | 禁止的副作用 | 風險與驗法 | 案例 | 設計與任務 | 檢查 |
|---|---|---|---|---|---|---|
| CLAIM-01, TERM-001, TERM-002, REQ-1, REQ-2, AC-01 | 載入或編輯完整開發模式設定 → multi_agent_v2 預設 false 且只有明確啟用才設 true；若明確 agents.enabled=false 與 V2=true 衝突，啟動 CLI 前拒絕且不改寫使用者設定 | 範本預設啟用 V2，或靜默啟用明確停用的 agents.enabled | standard · 讀回設定 TOML 與一般設定控制項 | CASE-01, CASE-02, CASE-35 | FE-01, BE-01, BE-04, TASK-02 | TEST-01 |
| CLAIM-02, TERM-001, TERM-002, REQ-1, REQ-4, AC-01 | 設定單一 Codex CLI 工作階段子 Agent 上限 → 留白沿用 CLI default、正整數原值寫入 | 0、負數、非整數寫入；改變 SymphonyADE task concurrency | standard · 核對一般設定 draft/save、TOML 及 global/project task parallelism | CASE-01, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22 | FE-01, BE-01, BE-04, TASK-02 | TEST-01 |

### 驗收與回歸

| 需求與案例 | 前提及操作 | 預期結果 | 任務 | 檢查 | 辨認偏差 |
|---|---|---|---|---|---|
| REQ-1, REQ-2, REQ-4, AC-01, CASE-01, CLAIM-01, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，使用完整開發範本並留白子 Agent 上限。 | multi_agent_v2=false，並無本層 concurrency key。　[null,null] → ["valid",false,null,null] | TASK-02 | TEST-01 | MUT-01 |
| REQ-1, REQ-2, AC-01, CASE-02, CLAIM-01 | 開發者開啟一般 Codex 執行環境設定。，啟用 V2 並留白上限。 | V2 設為 true，CLI 上限沿用預設。　[true,null] → ["valid",true,null,null] | TASK-02 | TEST-01 | — |
| REQ-1, REQ-4, AC-01, CASE-03, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，啟用 V2 並輸入 2。 | CLI 上限為 2；SymphonyADE 任務並行值不變。　[true,2] → ["valid",true,2,null] | TASK-02 | TEST-01 | MUT-02 |
| REQ-1, REQ-4, AC-01, CASE-04, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，V2 關閉但填入 CLI 子 Agent 上限 1。 | V2 保持關閉，子 Agent 上限獨立保留。　[false,1] → ["valid",false,1,null] | TASK-02 | TEST-01 | MUT-02 |
| REQ-1, REQ-4, AC-01, CASE-05, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，填入 0。 | 在執行前拒絕且不保存本次設定。　[true,0] → ["reject",false,null,null] | TASK-02 | TEST-01 | MUT-03 |
| REQ-1, REQ-4, AC-01, CASE-06, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，填入 -1。 | 在執行前拒絕且不保存本次設定。　[true,-1] → ["reject",false,null,null] | TASK-02 | TEST-01 | — |
| REQ-1, REQ-4, AC-01, CASE-07, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，直接送入非整數型別。 | 拒絕輸入，無 TOML 寫入。　[true,0.5] → ["reject",false,null,null] | TASK-02 | TEST-01 | — |
| REQ-1, REQ-4, AC-01, CASE-08, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，V2 關閉且 child limit 留白。 | V2 關閉、CLI 上限沿用預設、SymphonyADE 主任務並行設定完全不變。　[false,null] → ["valid",false,null,null] | TASK-02 | TEST-01 | — |
| REQ-1, REQ-4, AC-01, CASE-22, CLAIM-02 | 開發者開啟一般 Codex 執行環境設定。，A string value "2" reaches settings parsing from TOML or a direct configuration caller. | Reject the value before CLI validation and do not persist this settings change.　[true,"2"] → ["reject",false,null,null] | TASK-02 | TEST-01 | MUT-04 |
| REQ-1, REQ-2, AC-01, CASE-35, CLAIM-01 | 開發者開啟一般 Codex 執行環境設定。，Advanced TOML explicitly sets features.multi_agent_v2=true and agents.enabled=false. | Reject the incompatible configuration before CLI startup; agents.enabled remains false and child-agent tools are not automatically enabled. The product assertion separately compares the original Advanced TOML string before and after rejection and requires byte-for-byte equality.　[true,null,false] → ["reject",false,null,false] | TASK-02 | TEST-01 | MUT-18, MUT-19 |

- TEST-01　執行 SettingsTests 單元測試，逐例檢查預設、opt-in、留白、正整數（包含高於 JavaScript MAX_SAFE_INTEGER 的 Advanced TOML 整數）、零／負數／非整數與 TOML 型別拒絕，並確認主任務併行設定不變；另以 CASE-35 檢查 V2 開啟時明確停用 agents.enabled 會在 CLI 啟動前被拒絕。產品測試先保存 Advanced TOML 原字串，再呼叫 Effective，並比較拒絕前後原字串。。所有列名案例通過；Advanced TOML 允許正整數原值（包括高於 JavaScript MAX_SAFE_INTEGER 的整數），並在啟動工作前拒絕零、負數、非整數與字串型別；無效設定不改寫 CLI 預設。JavaScript MAX_SAFE_INTEGER 僅是 WebView 輸入型別邊界。CASE-35 的模型只驗證 agents.enabled=false 的語意值在拒絕後仍為 false；產品斷言另以字串逐字比較驗證 Advanced TOML 拒絕前後 byte-for-byte 相同。

## BE-02　依 V2 設定產生主任務提示（修改）

將已核定的獨立有界派工規則綁定到有效 V2 設定，保持 V2 關閉時既有明確要求行為。

契約核對 **PASS**　修改，核對 0 個欄位，src/SymphonyADE.Infrastructure/WorkflowLoader.cs · Resolve

技術名稱　TECH-006

- 位置　app / src/SymphonyADE.Infrastructure/WorkflowLoader.cs · Resolve
- 現況 SHA-256　9d9fb9bedb0f48c12a418c165fce8c42ae7999fe9fff9b3f5dfa71a19f7c84b1

| 項目 | 設計與操作 | 依據 |
|---|---|---|
| 公開介面與方法 | IWorkflowLoader.Resolve 工作提示組成。 | CLAIM-03, CLAIM-04 |
| 請求與 DTO | Job、WORKFLOW 覆寫與有效 RunSettings features.multi_agent_v2。 | CLAIM-03 |
| 回應與 DTO | 含一般任務指引及條件式 V2 派工規則的 prompt。 | CLAIM-03, CLAIM-04 |
| 業務規則 | V2 開啟時允許主 Agent 主動分派獨立、有界、非小型工作；避開相依和共享寫入；提示需說明拆分、等待和摘要，主 Agent 整合。V2 關閉時保留明確要求才啟動子 Agent。 | CLAIM-03, CLAIM-04 |
| 權限 | 沿用 Codex CLI sandbox 和既有提示，不提高存取權限。 | 背景 · 沿用 Codex CLI sandbox 和既有提示，不提高存取權限。 |
| 錯誤碼 | 保留現有 prompt template parse/render 錯誤處理；不得因 V2 關閉移除使用者的明確工作指示。 | CLAIM-03 |
| 交易範圍 | 提示組成不開啟資料交易。 | 背景 · 提示產生不開啟資料交易。 |
| 資料存取 | 不持久化 prompt 或子 Agent 對話。 | 背景 · 提示只供主任務使用，未保存子 Agent 對話。 |


### 逐項承諾

| 承諾及來源 | 條件 → 預期 | 禁止的副作用 | 風險與驗法 | 案例 | 設計與任務 | 檢查 |
|---|---|---|---|---|---|---|
| CLAIM-03, TERM-001, REQ-3, AC-02 | 主 Agent 判斷工作是否平行分派 → V2 可主動分派獨立有界且值得平行的工作；未開啟則不主動分派 | 派發相依或共享寫入工作 | write · 讀取有效提示並以反例核對工作分派條件 | CASE-09, CASE-10, CASE-11, CASE-12, CASE-13, CASE-14, CASE-15, CASE-16 | BE-02, TASK-03 | TEST-02 |
| CLAIM-04, TERM-001, REQ-3, AC-02 | 子 Agent 已受派工作 → 主 Agent 等待必要結果、審閱並整合後再回覆 | 把未整合的子 Agent 結果當成最終交付 | standard · 提示內容斷言與多路任務完成流程 | CASE-10, CASE-15 | BE-02, TASK-03 | TEST-02 |

### 驗收與回歸

| 需求與案例 | 前提及操作 | 預期結果 | 任務 | 檢查 | 辨認偏差 |
|---|---|---|---|---|---|
| REQ-3, AC-02, CASE-09, CLAIM-03 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。，工作適合平行但 V2 關閉且未明確要求。 | 主 Agent 自行完成。　[false,true,true,false,false,false,false] → false | TASK-03 | TEST-02 | MUT-07 |
| REQ-3, AC-02, CASE-10, CLAIM-03, CLAIM-04 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。，V2 開啟，兩項獨立有界工作。 | 可分派子 Agent，主任務等待並整合結果。　[true,true,true,false,false,false,false] → true | TASK-03 | TEST-02 | — |
| REQ-3, AC-02, CASE-11, CLAIM-03 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。，兩項工作會寫入同一共享檔案。 | 不分派，留給主 Agent 協調寫入。　[true,true,true,true,false,false,false] → false | TASK-03 | TEST-02 | MUT-05 |
| REQ-3, AC-02, CASE-12, CLAIM-03 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。，後續工作需等待前項輸出。 | 按相依順序由主 Agent 處理。　[true,true,true,false,true,false,false] → false | TASK-03 | TEST-02 | MUT-06 |
| REQ-3, AC-02, CASE-13, CLAIM-03 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。，工作很短且分派成本不成比例。 | 由主 Agent 直接完成。　[true,true,true,false,false,true,false] → false | TASK-03 | TEST-02 | MUT-08 |
| REQ-3, AC-02, CASE-14, CLAIM-03 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。，子工作沒有清楚交付邊界。 | 不分派，先由主 Agent 澄清或拆界。　[true,true,false,false,false,false,false] → false | TASK-03 | TEST-02 | — |
| REQ-3, AC-02, CASE-15, CLAIM-03, CLAIM-04 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。，使用者明確要求對獨立唯讀工作分工但 V2 關閉。 | 保留原明確要求分工行為。　[false,true,true,false,false,false,true] → true | TASK-03 | TEST-02 | — |
| REQ-3, AC-02, CASE-16, CLAIM-03 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。，明確要求分工但子工作寫入同一檔案。 | 維持主 Agent 協調，不平行寫入。　[false,true,true,true,false,false,true] → false | TASK-03 | TEST-02 | MUT-05 |

- TEST-02　檢查 WorkflowLoader 產生提示內容與有效設定的組合；具名測試核對主 Agent 等待子 Agent 完成、審閱結果並整合的責任。。全部列名案例通過；V2 開啟也不得提示派發小型、相依或共享寫入工作，並須明確提示主 Agent 等待、審閱及整合委派結果。

## BE-03　Codex app-server 子 Agent 事件正規化（修改）

避免 primary thread filter 丟棄已核實 child event，並轉成既有精簡 AgentEvent。

契約核對 **PASS**　修改，核對 0 個欄位，src/SymphonyADE.Agents.Codex/CodexSession.cs · CodexSession

技術名稱　TECH-005

- 位置　app / src/SymphonyADE.Agents.Codex/CodexSession.cs · CodexSession
- 現況 SHA-256　af44182a302fdea04d238a294e2b795345ae9bf3adc98d07ae4d1915106cc053

| 項目 | 設計與操作 | 依據 |
|---|---|---|
| 公開介面與方法 | CodexSession.Run app-server JSON-RPC event stream。 | CLAIM-05, CLAIM-06 |
| 請求與 DTO | app-server notification，含 method、data.threadId、data.item.type、子 Agent event fields。 | CLAIM-05, CLAIM-06 |
| 回應與 DTO | AgentEvent(kind=tool,text=精簡子 Agent 標籤／狀態)，交給 Engine.Log。 | CLAIM-05 |
| 業務規則 | 只對經相容性證據確認的 collabAgentToolCall、subAgentActivity 作 child routing；保留可用名稱、kind、status；未知 child event不錯標成已知活動；不收集完整子 Agent 對話。 | CLAIM-05, CLAIM-06 |
| 權限 | 沿用主任務工作目錄及 CLI sandbox，主 Agent 仍負責整合及對外回覆。 | 背景 · 事件來源為已啟動 Codex CLI app-server；不增加 CLI 權限。 |
| 錯誤碼 | 不支援或不完整 event 欄位以通用安全標籤呈現或明確記為不支援，不因缺少 optional field 中止主任務。 | CLAIM-05, CLAIM-06 |
| 交易範圍 | 轉換單一 event，不跨資料庫交易。 | 背景 · 轉換單一 event，不跨資料庫交易。 |
| 資料存取 | 輸出既有 AgentEvent，經 Engine.Log → IStateStore.Log 寫入 Activity JSON。 | CLAIM-05 |


### 逐項承諾

| 承諾及來源 | 條件 → 預期 | 禁止的副作用 | 風險與驗法 | 案例 | 設計與任務 | 檢查 |
|---|---|---|---|---|---|---|
| CLAIM-05, TERM-001, TERM-002, REQ-1, AC-03 | Codex CLI 傳送 app-server activity event → 核實 child event 可見且沿用 Activity JSON 持久化／重播 | 丟棄已核實 child event、誤標未知 child event或保存完整子 Agent 對話 | standard · 事件 fixture、Store 回讀與工作台即時／歷史畫面 | CASE-17, CASE-18, CASE-19, CASE-20, CASE-34 | BE-03, TASK-04 | TEST-03, TEST-06 |
| CLAIM-06, TERM-001, TERM-002, REQ-1, AC-04 | 宣告某 Codex CLI 版本支援 V2 → 該版本接受實際設定組合且產生可解讀的 child event receipt，才列為支援；未知或拒絕的 key/payload 必須回報版本和原因，不得靜默降級。 | 在設定或事件不支援時靜默降級或宣稱成功 | standard · 版本化 CLI 相容性矩陣與 sanitized runtime evidence | CASE-21 | FE-01, BE-01, BE-03, TASK-01, TASK-02, TASK-04 | TEST-04, TEST-07, TEST-08 |

### 驗收與回歸

| 需求與案例 | 前提及操作 | 預期結果 | 任務 | 檢查 | 辨認偏差 |
|---|---|---|---|---|---|
| REQ-1, AC-03, CASE-17, CLAIM-05 | Codex app-server 傳入帶 threadId 的通知。，收到子 Agent 呼叫開始事件。 | 工作活動顯示子 Agent 呼叫正在執行。　["collabAgentToolCall",true] → ["agent","collabAgentToolCall"] | TASK-04 | TEST-03 | MUT-09 |
| REQ-1, AC-03, CASE-18, CLAIM-05 | Codex app-server 傳入帶 threadId 的通知。，收到 subAgentActivity 完成事件。 | 工作活動顯示事件種類及完成狀態。　["subAgentActivity",true] → ["agent","subAgentActivity"] | TASK-04 | TEST-03 | MUT-09 |
| REQ-1, AC-03, CASE-19, CLAIM-05 | Codex app-server 傳入帶 threadId 的通知。，收到未核實的 child-thread event type。 | 不把它冒充成受支援的子 Agent 活動。　["unknownChildEvent",true] → ["ignore"] | TASK-04 | TEST-03 | MUT-10 |
| REQ-1, AC-03, CASE-20, CLAIM-05 | Codex app-server 傳入帶 threadId 的通知。，收到主 thread 的一般 commandExecution。 | 沿用原本主任務活動處理。　["commandExecution",false] → ["primary","commandExecution"] | TASK-04 | TEST-03 | — |
| REQ-1, AC-03, CASE-34, CLAIM-05 | Codex app-server 傳入帶 threadId 的通知。，Receive a verified subAgentActivity event for a child thread, then reopen the task history. | Show the same concise child-agent activity kind and status in the live stream and history replay.　["subAgentActivity",true] → ["agent","subAgentActivity"] | TASK-04 | TEST-06 | MUT-09 |
| REQ-1, AC-04, CASE-21, CLAIM-06 | 工作區安裝某一個宣告支援版本的 Codex CLI。，在宣告支援的 CLI 版本上檢查所有輸出的 multi-agent 設定（既有開關、V2 開關與子 Agent 上限），再觀測受控的獨立唯讀派工。 | 只有 strict-config 和實際子 Agent 生命週期事件都已證實的 CLI 版本才列為支援；若不支援，回報版本與拒絕原因且不可靜默降級。 | TASK-01, TASK-02, TASK-04 | TEST-04, TEST-07, TEST-08 | — |

- TEST-03　以 app-server event fixture 驗證 child thread routing、開始／完成文字及 SQLite Activity JSON 寫入／重播；只核對 CodexSession 與 Engine/Store 邊界，不涵蓋 WebView 呈現。。已核實的 child start/completion 均存為精簡 Activity 並能讀回；unknown child event 忽略；primary event 保持既有路由；無 schema migration。
- TEST-04　對每個宣告支援的 codex --version，在隔離工作目錄中檢查既有 features.multi_agent、V2 flag、agents.max_concurrent_threads_per_session 的 TOML 組合（留白／正整數），並執行含兩個獨立唯讀工作的受控回合；保存 sanitized 開始／完成事件 JSON、threadId 關聯及版本。遇到不支援的 key 或事件時，確認有明確版本診斷且不靜默移除設定或把主任務標成 V2 成功。。每個宣告支援版本均接受其版本化設定對映並產生可解析 child lifecycle receipt；至少一個不支援版本被明確阻擋，設定不被靜默移除。
- TEST-06　在 DesktopTests 的實際 WebView2 harness 中，透過 mocked history bridge 載入子 Agent Activity，再送入同一內容的 live event；核對兩處畫面顯示相同種類、標籤和狀態。。子 Agent Activity 在 live stream 和重新開啟的 task history 都可見，文字／種類／狀態一致，不重複或遺失。
- TEST-07　以 strict-config refusal 與版本 fixture 核對未知設定診斷的版本、欄位名稱與遮蔽，並固定 V2 只允許已有 child lifecycle receipt 的 0.179.0。。診斷包含 CLI 版本與可辨識拒絕原因；unknown field 只回報欄位名；0.179.0 通過版本閘門、0.180.0 被拒絕。
- TEST-08　先設定 ADE_TEST_CODEX=1，再用 installed Codex CLI 直接呼叫 CodexSession.Validate；檢查 V2=true／legacy=false／limit=2、V2=false／limit=2 及 unknown-field refusal。Start 對 ValidateMultiAgentSettingsForRun 的呼叫由 C4 code review 核對。。CLI 0.179.0 strict-config 接受 V2 與 cap-only 組合；unknown field 拒絕訊息含 CLI 版本與欄位名。此項實測 validation helper，實際 Start 呼叫由 C4 code review 核對。

## 驗證範圍

features.multi_agent_v2 未列於現行公開 Codex 設定參考。實作前須驗證每個支援 CLI 版本的 strict-config 與實際事件 payload；未支援時明確阻擋，不自動映射或靜默移除。若 V2=true 且進階 TOML 明確設定 agents.enabled=false，設定在啟動 CLI 前拒絕，不自動啟用子 Agent 工具。事件只保留必要名稱、類型和狀態，不保存子 Agent 完整對話。 AC-05 覆蓋前端數字欄位正規化；實際 CLI key/payload 仍只由 AC-04 的版本化 runtime 證據決定。

本版以需求與固定的現況證據為依據。產品行為仍須在實作後依 CASE 實測。
