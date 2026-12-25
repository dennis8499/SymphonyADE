# Codex Multi-Agent V2 支援

**正式版 · VERIFIED**　新功能　2026-12-25T08:27:09+00:00

本次驗證範圍以模型、來源版本及實證為限。驗證編號為 `4fc08e7273e02ad34e49579823ac06057f7595b78b6136b76eaecc2ec8e16a8e`。

## 1. 需求背景與目標

讓使用者在 SymphonyADE 中 opt-in 使用 Codex CLI Multi-Agent V2，透過可視設定正確設定單一 CLI 工作階段子 Agent 上限，並辨識子 Agent 活動。

## 2. 現況調查與證據

完整開發範本預設 multi_agent=true、multi_agent_v2=false。一般設定已有兩個 feature checkbox，但無子 Agent 數值欄位。CodexSession 已辨識 collabAgentToolCall、subAgentActivity，卻先略過非主 thread；Activity JSON 已由 Store 持久化並供工作台重播。 HTML number input 的 DOM value 是文字；UI 必須明確正規化後才寫入 TOML integer。

- request.json
- context.md
- ../../../README.md
- ../../../docs/User-Guide.zh-TW.md
- ../../../docs/Codex.example.toml
- ../../../src/SymphonyADE.Core/RunSettings.cs
- ../../../src/SymphonyADE.Core/Contracts.cs
- ../../../src/SymphonyADE.Agents.Codex/CodexConfiguration.cs
- ../../../src/SymphonyADE.Agents.Codex/CodexSession.cs
- ../../../src/SymphonyADE.Orchestration/Engine.cs
- ../../../src/SymphonyADE.Infrastructure/Store.cs
- ../../../src/SymphonyADE.Desktop/Web/preferences.js
- ../../../src/SymphonyADE.Desktop/Web/main.js
- ../../../tests/SymphonyADE.UnitTests/SettingsTests.cs
- ../../../tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs
- ../../../tests/SymphonyADE.IntegrationTests/CodexTests.cs
- ../../../tests/SymphonyADE.DesktopTests/DesktopTests.cs
- ../../../src/SymphonyADE.Infrastructure/WorkflowLoader.cs
- evidence/baseline-app.md

## 3. 功能範圍與排除事項

以 CLI 原生設定控制 V2 與每回合子 Agent 上限；V2 開啟後只提示主 Agent分派獨立、有界工作；把已核實的子 Agent 生命週期事件送入既有 Activity 顯示和儲存流程。

## 4. 業務規則與不變條件

- **REQ-1**　SymphonyADE 完善 Codex CLI Multi-Agent V2 支援，並將子 Agent 並行控制與 SymphonyADE 主任務並行限制清楚區分。（SRC-2）
- **REQ-2**　完整開發模式保持 V2 關閉，使用者明確 opt-in 後才啟用 V2。（DEC-01）
- **REQ-3**　V2 開啟後，只提示主 Agent 分派獨立、有界且非小型工作；避免相依或共享寫入，並由主 Agent 整合結果。（DEC-02）
- **REQ-4**　一般設定提供子 Agent 並行上限；留白沿用 Codex CLI 預設，填寫只接受正整數。（DEC-03）

### 原話與規則

- RULE-01　SRC-2「在 SymphonyADE 中完善 Codex CLI Multi-Agent V2 支援」→ 可選擇啟用 V2、設定子 Agent 上限並辨識子 Agent 活動　CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CLAIM-05, CLAIM-06
- RULE-02　DEC-01「V2 維持 opt-in，完整開發模式預設關閉。」→ multi_agent_v2=false　CLAIM-01
- RULE-03　DEC-02「V2 開啟後只對獨立有界工作分派，避開相依／共享寫入並由主 Agent 整合。」→ 只並行安全且有界的工作，主 Agent 整合子 Agent 結果　CLAIM-03, CLAIM-04
- RULE-04　DEC-03「一般設定新增子 Agent 上限欄位；留白沿用 CLI 預設。」→ 留白省略 override、正整數設定原值　CLAIM-02
- RULE-05　DEC-03「一般設定新增子 Agent 上限欄位；留白沿用 CLI 預設。」→ 空欄移除目前設定 scope 的 override；非空值經 UI numeric normalization 後才交給 integer TOML 設定　CLAIM-07

### Codex Multi-Agent V2 支援｜統一領域語言

工作快照基準　2dbf34ce51b812031bd470efa9bde32f8d48e1d7723198774bb4a32df3ae851f

已確認 12 / 12 項。原文及各層實際名稱保留供追溯。

#### 業務定義

| 編號 | 上下文 | 標準名稱 | 定義或對應 | 來源 | 核定紀錄 |
|---|---|---|---|---|---|
| TERM-001 | Codex CLI 工作階段 | Codex CLI Multi-Agent V2 | 英文名「Codex CLI Multi-Agent V2」。Codex CLI 的多代理協作模式；主控 Agent 將邊界清楚的工作交給子 Agent，並負責整合結果。 | request.json Codex Multi-Agent V2 | 本次核定 codex-multi-agent-v2 Q-UL-TERM-001-cd67ccad |
| TERM-002 | Codex CLI 工作階段設定 | 子 Agent 並行上限 | 英文名「Concurrent subagent thread limit」。Codex CLI 單一工作階段同時開啟的子 Agent thread 數量，不計主 thread；未設定時由 Codex 選預設值。 | context.md agents.max_concurrent_threads_per_session | 本次核定 codex-multi-agent-v2 Q-UL-TERM-002-5aa8843c |

#### 別名

| 編號 | 上下文 | 標準名稱 | 定義或對應 | 來源 | 核定紀錄 |
|---|---|---|---|---|---|
| ALIAS-001 | Codex CLI 工作階段 | Codex CLI Multi-Agent V2 | Multi-Agent v2 → TERM-001 | ../../../src/SymphonyADE.Desktop/Web/preferences.js Multi-Agent v2 | 本次核定 codex-multi-agent-v2 Q-UL-ALIAS-001-004bc46d |
| ALIAS-002 | Codex CLI 工作階段 | Codex CLI Multi-Agent V2 | Codex Multi-Agent V2 → TERM-001 | request.json Codex Multi-Agent V2 | 本次核定 codex-multi-agent-v2 Q-UL-ALIAS-002-e87ec877 |

#### 技術名稱

| 編號 | 上下文 | 標準名稱 | 定義或對應 | 來源 | 核定紀錄 |
|---|---|---|---|---|---|
| TECH-001 | Codex CLI 工作階段 | Codex CLI Multi-Agent V2 | Codex CLI features 設定 field features.multi_agent_v2 → TERM-001 | ../../../src/SymphonyADE.Core/RunSettings.cs multi_agent_v2 = false | 本次核定 codex-multi-agent-v2 Q-UL-TECH-001-9039fa57 |
| TECH-002 | Codex CLI 工作階段設定 | 子 Agent 並行上限 | Codex CLI agents 設定 field agents.max_concurrent_threads_per_session → TERM-002 | context.md agents.max_concurrent_threads_per_session | 本次核定 codex-multi-agent-v2 Q-UL-TECH-002-ef4a4036 |
| TECH-003 | Codex CLI 工作階段 | Codex CLI Multi-Agent V2 | SymphonyADE preferences.js 一般設定控制項 field Multi-Agent v2 → TERM-001 | ../../../src/SymphonyADE.Desktop/Web/preferences.js Multi-Agent v2 | 本次核定 codex-multi-agent-v2 Q-UL-TECH-003-86b0aa6b |
| TECH-004 | Codex CLI 工作階段設定 | 子 Agent 並行上限 | SymphonyADE preferences.js 一般設定控制項 field 子 Agent 並行上限 → TERM-002 | FE-01 子 Agent 並行上限 | 本次核定 codex-multi-agent-v2 Q-UL-TECH-004-aeb9ae45 |
| TECH-005 | Codex CLI 工作階段 | Codex CLI Multi-Agent V2 | Codex CLI app-server adapter class CodexSession → TERM-001 | ../../../src/SymphonyADE.Agents.Codex/CodexConfiguration.cs public sealed partial class CodexSession | 本次核定 codex-multi-agent-v2 Q-UL-TECH-005-502b4659 |
| TECH-006 | Codex CLI 工作階段 | Codex CLI Multi-Agent V2 | WorkflowLoader function Resolve → TERM-001 | ../../../src/SymphonyADE.Infrastructure/WorkflowLoader.cs public static (Workflow Result, bool Repository) Resolve | 本次核定 codex-multi-agent-v2 Q-UL-TECH-006-c2d9b7a3 |
| TECH-007 | Codex CLI 工作階段設定 | 子 Agent 並行上限 | SymphonyADE preferences.js function normalizePositiveSafeInteger → TERM-002 | ../../../src/SymphonyADE.Desktop/Web/preferences.js normalizePositiveSafeInteger | 本次核定 codex-multi-agent-v2 Q-UL-TECH-007-a0af5d05 |
| TECH-008 | Codex CLI 工作階段 | Codex CLI Multi-Agent V2 | SymphonyADE Core Codex 設定類別 class RunSettings → TERM-001 | ../../../src/SymphonyADE.Core/RunSettings.cs public sealed record RunSettings | 本次核定 codex-multi-agent-v2 Q-UL-TECH-008-8f99f30f |


### 可驗證承諾

- **CLAIM-01** （REQ-1, REQ-2）載入或編輯完整開發模式設定 → multi_agent_v2 預設 false 且只有明確啟用才設 true；若明確 agents.enabled=false 與 V2=true 衝突，啟動 CLI 前拒絕且不改寫使用者設定。禁止 範本預設啟用 V2，或靜默啟用明確停用的 agents.enabled。驗法 讀回設定 TOML 與一般設定控制項（CASE-01, CASE-02, CASE-35）
- **CLAIM-02** （REQ-1, REQ-4）設定單一 Codex CLI 工作階段子 Agent 上限 → 留白沿用 CLI default、正整數原值寫入。禁止 0、負數、非整數寫入；改變 SymphonyADE task concurrency。驗法 核對一般設定 draft/save、TOML 及 global/project task parallelism（CASE-01, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22）
- **CLAIM-03** （REQ-3）主 Agent 判斷工作是否平行分派 → V2 可主動分派獨立有界且值得平行的工作；未開啟則不主動分派。禁止 派發相依或共享寫入工作。驗法 讀取有效提示並以反例核對工作分派條件（CASE-09, CASE-10, CASE-11, CASE-12, CASE-13, CASE-14, CASE-15, CASE-16）
- **CLAIM-04** （REQ-3）子 Agent 已受派工作 → 主 Agent 等待必要結果、審閱並整合後再回覆。禁止 把未整合的子 Agent 結果當成最終交付。驗法 提示內容斷言與多路任務完成流程（CASE-10, CASE-15）
- **CLAIM-05** （REQ-1）Codex CLI 傳送 app-server activity event → 核實 child event 可見且沿用 Activity JSON 持久化／重播。禁止 丟棄已核實 child event、誤標未知 child event或保存完整子 Agent 對話。驗法 事件 fixture、Store 回讀與工作台即時／歷史畫面（CASE-17, CASE-18, CASE-19, CASE-20, CASE-34）
- **CLAIM-06** （REQ-1）宣告某 Codex CLI 版本支援 V2 → 該版本接受實際設定組合且產生可解讀的 child event receipt，才列為支援；未知或拒絕的 key/payload 必須回報版本和原因，不得靜默降級。。禁止 在設定或事件不支援時靜默降級或宣稱成功。驗法 版本化 CLI 相容性矩陣與 sanitized runtime evidence（CASE-21）
- **CLAIM-07** （REQ-4）開發者在 Codex 偏好設定編輯子 Agent 上限欄位 → Blank removes the current-scope override; the browser numeric value must correspond to the visible input, normalize to a positive safe integer, and persist as a numeric TOML integer. Mismatched, fractional or unsafe values are rejected while preserving the prior setting.。禁止 把 DOM 字串直接寫成 TOML 字串或在無效輸入時覆寫既有設定。驗法 以 DesktopTests 的真實 WebView 表單檢查 valueAsNumber、configurationSave 與設定讀回（CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33）

## 5. 雙向對帳表

| 需求 | 驗收 | 角色 | 驗證結果 |
|---|---|---|---|
| REQ-1, REQ-2, REQ-4 | AC-01 | target | z3 PASS / hypothesis PASS / crosshair PASS / mutation PASS / mutation PASS / mutation PASS / mutation PASS / mutation PASS / mutation PASS |
| REQ-3 | AC-02 | target | z3 PASS / hypothesis PASS / crosshair PASS / mutation PASS / mutation PASS / mutation PASS / mutation PASS |
| REQ-1 | AC-03 | target | z3 PASS / hypothesis PASS / crosshair PASS / mutation PASS / mutation PASS |
| REQ-1 | AC-04 | target | manual PASS |
| REQ-4 | AC-05 | target | z3 PASS / hypothesis PASS / crosshair PASS / mutation PASS / mutation PASS / mutation PASS / mutation PASS / mutation PASS / mutation PASS / mutation PASS |

## 6. 系統設計與介面契約

維持 V2 opt-in；普通設定新增可留白的 CLI 原生正整數上限；提示政策條件式依 V2 設定；對 app-server child event 調整 thread 過濾和 Activity 格式。 UI numeric control 的 DOM string、valueAsNumber 和後端 TOML integer 為不同型別邊界；空欄先映射為無 override。

## 7. 驗收條件與測試情境

### AC-01 · settings

- 前提　開發者開啟一般 Codex 執行環境設定。
- 操作　未覆寫 V2 或子 Agent 上限、明確啟用 V2、留白或輸入上限值；或進階 TOML 明確停用 agents.enabled。
- 預期　V2 預設關閉且可 opt-in；上限留白時不寫入此層 key，正整數原值寫入，零、負數及非整數拒絕；SymphonyADE 主任務並行值不變。V2=true 且 agents.enabled=false 時，在啟動 CLI 前拒絕並保留使用者設定，不自動啟用子 Agent 工具。
- 獨立依據　已核定 Q-01、Q-03；CLI config reference 對 agents.max_concurrent_threads_per_session 的未設定語意與不含 primary thread 說明。V2 flag 需另做 CLI 相容閘門。
- CASE-01 V2 預設意外開啟或留白寫成固定數字。　`[None, None]` → 預期 `['valid', False, None, None]`
- CASE-02 opt-in 勾選後被吞掉。　`[True, None]` → 預期 `['valid', True, None, None]`
- CASE-03 正整數值未被保留。　`[True, 2]` → 預期 `['valid', True, 2, None]`
- CASE-04 兩種並行限制被錯誤綁定。　`[False, 1]` → 預期 `['valid', False, 1, None]`
- CASE-05 零被序列化為有效上限。　`[True, 0]` → 預期 `['reject', False, None, None]`
- CASE-06 負數被接受。　`[True, -1]` → 預期 `['reject', False, None, None]`
- CASE-07 文字數字被隱式轉換造成介面／TOML 差異。　`[True, 0.5]` → 預期 `['reject', False, None, None]`
- CASE-08 一般設定意外改變主任務併行數。　`[False, None]` → 預期 `['valid', False, None, None]`
- CASE-22 A TOML/domain string may be silently coerced even though the stored setting contract requires an integer.　`[True, '2']` → 預期 `['reject', False, None, None]`
- CASE-35 V2 may silently override an explicit agents.enabled=false setting or start without usable child-agent tools.　`[True, None, False]` → 預期 `['reject', False, None, False]`

### AC-02 · delegation

- 前提　主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。
- 操作　主 Agent 判斷任務是否交給 Codex CLI 子 Agent。
- 預期　V2 開啟且工作獨立、有界、非小型、無相依且無共享寫入時可分派；不合條件時主 Agent 自行處理；分派後主 Agent 等待並整合結果。V2 關閉時維持明確要求才分工。
- 獨立依據　已核定 Q-02 A；Codex Subagents guide 的獨立 read-heavy 工作、謹慎平行寫入及清楚分工／等待／摘要建議。
- CASE-09 V2 關閉時意外主動派工。　`[False, True, True, False, False, False, False]` → 預期 `False`
- CASE-10 合格的獨立工作未被分派。　`[True, True, True, False, False, False, False]` → 預期 `True`
- CASE-11 共享寫入競爭及檔案覆蓋。　`[True, True, True, True, False, False, False]` → 預期 `False`
- CASE-12 相依步驟被同時啟動。　`[True, True, True, False, True, False, False]` → 預期 `False`
- CASE-13 小型工作額外耗費 token 和協調時間。　`[True, True, True, False, False, True, False]` → 預期 `False`
- CASE-14 範圍不清的工作造成重疊探索。　`[True, True, False, False, False, False, False]` → 預期 `False`
- CASE-15 V2 關閉時明確且安全的要求被忽略。　`[False, True, True, False, False, False, True]` → 預期 `True`
- CASE-16 明確要求仍造成共享寫入競爭。　`[False, True, True, True, False, False, True]` → 預期 `False`

### AC-03 · event_route

- 前提　Codex app-server 傳入帶 threadId 的通知。
- 操作　事件為已核實的子 Agent 類型，或是未知 child-thread 事件。
- 預期　已核實的 collabAgentToolCall 與 subAgentActivity 不因非主 thread 被略過；名稱／種類及開始或完成狀態可用時進入 Activity；未知 child event 不洩漏為主 Agent 活動。即時及歷史顯示一致，不保存完整子 Agent 對話。
- 獨立依據　現行 CodexSession 已辨認兩種 item type，但 child-thread filter 在 switch 前；實際 payload 以 AC-04 手動證據核對。
- CASE-17 child thread start event 被過濾。　`['collabAgentToolCall', True]` → 預期 `['agent', 'collabAgentToolCall']`
- CASE-18 子 Agent 完成狀態無法追查。　`['subAgentActivity', True]` → 預期 `['agent', 'subAgentActivity']`
- CASE-19 任意 child event 被誤顯示成已知活動。　`['unknownChildEvent', True]` → 預期 `['ignore']`
- CASE-20 既有主任務活動遭破壞。　`['commandExecution', False]` → 預期 `['primary', 'commandExecution']`
- CASE-34 A child activity is persisted but omitted from the live workbench or differs after the history is reopened.　`['subAgentActivity', True]` → 預期 `['agent', 'subAgentActivity']`

### AC-04 · 實證

- 前提　工作區安裝某一個宣告支援版本的 Codex CLI。
- 操作　在宣告支援的 CLI 版本上檢查所有輸出的 multi-agent 設定（既有開關、V2 開關與子 Agent 上限），再觀測受控的獨立唯讀派工。
- 預期　只有 strict-config 和實際子 Agent 生命週期事件都已證實的 CLI 版本才列為支援；若不支援，回報版本與拒絕原因且不可靜默降級。
- 獨立依據　現行公開 Codex config reference 列 features.multi_agent（stable、預設開啟）、agents.enabled 與 agents.max_concurrent_threads_per_session，但未列本專案使用的 features.multi_agent_v2；V2 支援及 child event payload 需由每個實際 CLI 版本證明。
- 實證方式　每個宣告支援的 CLI 版本，確認 strict-config 接受及實際 app-server 子 Agent event payload；保存版本、隔離設定結果、開始／完成 JSON 和 threadId 對應，並核對不支援版本會明確阻擋。

### AC-05 · ui_limit

- 前提　The developer edits the child-agent limit in the visible Codex preferences form.
- 操作　The HTML number control is blank or contains a positive integer, zero, a negative number, or a fraction.
- 預期　An empty control removes the current-scope override; a positive safe integer matching the displayed numeric input is saved as a numeric TOML value; mismatched, fractional or unsafe values remain visible and are rejected without saving.
- 獨立依據　Q-03 A establishes the visible blank-or-positive-integer field. HTMLInputElement.valueAsNumber can be a number or NaN; the UI model independently checks that the numeric value corresponds to the visible text, is a positive safe integer, and is persisted as a TOML integer.
- CASE-23 The visible number text is passed through as a string instead of an integer.　`['2', 2]` → 預期 `['valid', 2]`
- CASE-24 Blank input becomes zero or a fixed limit instead of inheriting the CLI default.　`['', None]` → 預期 `['valid', None]`
- CASE-25 Zero is stored as a usable limit.　`['0', 0]` → 預期 `['reject', None]`
- CASE-26 A negative child-agent limit is stored.　`['-1', -1]` → 預期 `['reject', None]`
- CASE-27 A fractional UI number is rounded or truncated into a valid limit.　`['0.5', 0.5]` → 預期 `['reject', None]`
- CASE-28 The smallest positive integer is rejected at the lower boundary.　`['1', 1]` → 預期 `['valid', 1]`
- CASE-29 A stale or incorrect parser result is saved even though it does not match the displayed numeric input.　`['2', 1]` → 預期 `['reject', None]`
- CASE-30 The largest JavaScript safe integer is incorrectly rejected.　`['9007199254740991', 9007199254740991]` → 預期 `['valid', 9007199254740991]`
- CASE-31 A value beyond JavaScript safe-integer precision is rounded or stored inaccurately.　`['9007199254740992', 9007199254740992]` → 預期 `['reject', None]`
- CASE-32 A browser-valid whole-number representation is rejected even though the normalized value is exactly 2.　`['2.0', 2.0]` → 預期 `['valid', 2]`
- CASE-33 IEEE-754 rounds a fractional DOM lexeme to 2, so parsed-number-only validation can silently accept the wrong value.　`['2.0000000000000001', 2.0]` → 預期 `['reject', None]`

## 8. 詰問及決策紀錄

- DEC-01　V2 維持 opt-in，完整開發模式預設關閉。　CASE-01
- DEC-02　V2 開啟後只對獨立有界工作分派，避開相依／共享寫入並由主 Agent 整合。　CASE-11
- DEC-03　一般設定新增子 Agent 上限欄位；留白沿用 CLI 預設。　CASE-03

### 待決問題

無

## 9. 驗證結果、反例與重跑方式

- ledger · reconcile · **PASS**　需求與驗收雙向連結完整
- FE-01 · contract · **PASS**　修改，核對 2 個欄位，src/SymphonyADE.Desktop/Web/preferences.js · normalizePositiveSafeInteger
- BE-01 · contract · **PASS**　修改，核對 2 個欄位，src/SymphonyADE.Agents.Codex/CodexConfiguration.cs · CodexSession
- BE-04 · contract · **PASS**　修改，核對 0 個欄位，src/SymphonyADE.Core/RunSettings.cs · RunSettings
- BE-02 · contract · **PASS**　修改，核對 0 個欄位，src/SymphonyADE.Infrastructure/WorkflowLoader.cs · Resolve
- BE-03 · contract · **PASS**　修改，核對 0 個欄位，src/SymphonyADE.Agents.Codex/CodexSession.cs · CodexSession
- DB-01 · contract · **PASS**　子 Agent 活動沿用現有 Activity kind/text 和 events.body JSON；此工作不新增或更改資料表、欄位、索引或 migration，活動寫入／重播屬於既有介面回歸。
- ARCH-CASES · architecture · **PASS**　35 個代表情境，涵蓋各驗收、功能及承諾
- ARCH-C1 · architecture · **PASS**　SymphonyADE Codex CLI 工作階段支援 與 2 個角色或外部系統
- ARCH-C2 · architecture · **PASS**　1 個應用程式或資料儲存
- ARCH-C3 · architecture · **PASS**　3 個元件、4 條關係、5 項開發設計
- AC-01 · z3 · **PASS**　blank_inherits_cli_default 前提可滿足，否定性質無解。positive_integer_is_written 前提可滿足，否定性質無解。zero_is_rejected 前提可滿足，否定性質無解。negative_is_rejected 前提可滿足，否定性質無解。default_v2_stays_off 前提可滿足，否定性質無解。v2_with_explicitly_disabled_agent_tools_is_rejected 前提可滿足，否定性質無解
- AC-02 · z3 · **PASS**　v2_enabled_safe_work_can_dispatch 前提可滿足，否定性質無解。v2_disabled_without_request_stays_single 前提可滿足，否定性質無解。shared_write_never_dispatches 前提可滿足，否定性質無解。dependent_work_never_dispatches 前提可滿足，否定性質無解。small_work_never_dispatches 前提可滿足，否定性質無解。unbounded_work_never_dispatches 前提可滿足，否定性質無解
- AC-03 · z3 · **PASS**　recognized_child_event_survives_filter 前提可滿足，否定性質無解。unknown_child_event_is_not_promoted 前提可滿足，否定性質無解。primary_event_keeps_existing_route 前提可滿足，否定性質無解
- AC-05 · z3 · **PASS**　blank_removes_scope_override 前提可滿足，否定性質無解。positive_ui_integer_is_written 前提可滿足，否定性質無解。zero_ui_value_is_rejected 前提可滿足，否定性質無解。negative_ui_value_is_rejected 前提可滿足，否定性質無解。fractional_or_unparseable_ui_value_is_rejected 前提可滿足，否定性質無解
- AC-01 · hypothesis · **PASS**　target 固定算例 10 組，性質測試 100 次
- AC-02 · hypothesis · **PASS**　target 固定算例 8 組，性質測試 100 次
- AC-03 · hypothesis · **PASS**　target 固定算例 5 組，性質測試 100 次
- AC-05 · hypothesis · **PASS**　target 固定算例 11 組，性質測試 100 次
- AC-01 · crosshair · **PASS**　settings L9 Confirmed over all paths.
- AC-02 · crosshair · **PASS**　delegation L31 Confirmed over all paths.
- AC-03 · crosshair · **PASS**　event_route L38 Confirmed over all paths.
- AC-05 · crosshair · **PASS**　ui_limit L71 Confirmed over all paths.
- MUT-01 · mutation · **PASS**　V2 未 opt-in 即開啟。，辨認案例 CASE-01
- MUT-02 · mutation · **PASS**　拒絕合法正整數上限。，辨認案例 CASE-03, CASE-04
- MUT-03 · mutation · **PASS**　將 0 當成留白。，辨認案例 CASE-05
- MUT-04 · mutation · **PASS**　將字串數字靜默轉型。，辨認案例 CASE-22
- MUT-18 · mutation · **PASS**　V2 proceeds with agents.enabled=false instead of rejecting the incompatible settings.，辨認案例 CASE-35
- MUT-19 · mutation · **PASS**　The settings are rejected after changing the modeled agents.enabled value from false to true.，辨認案例 CASE-35
- MUT-05 · mutation · **PASS**　共享檔案仍被多個子 Agent 同時修改。，辨認案例 CASE-11, CASE-16
- MUT-06 · mutation · **PASS**　相依工作被並行分派。，辨認案例 CASE-12
- MUT-07 · mutation · **PASS**　V2 關閉時主動分工。，辨認案例 CASE-09
- MUT-08 · mutation · **PASS**　短工作承受不必要派工成本。，辨認案例 CASE-13
- MUT-09 · mutation · **PASS**　child thread event 在 route 前被丟棄。，辨認案例 CASE-17, CASE-18, CASE-34
- MUT-10 · mutation · **PASS**　未知事件被冒充為子 Agent 活動。，辨認案例 CASE-19
- MUT-11 · mutation · **PASS**　Reject the valid integer typed into the visible number control.，辨認案例 CASE-23, CASE-28, CASE-30, CASE-32
- MUT-12 · mutation · **PASS**　Turn a blank UI value into a fixed child-agent limit.，辨認案例 CASE-24
- MUT-13 · mutation · **PASS**　Silently truncate a fractional UI number into an integer.，辨認案例 CASE-27
- MUT-14 · mutation · **PASS**　Persist a normalized integer that does not match the visible input text.，辨認案例 CASE-29, CASE-31, CASE-33
- MUT-15 · mutation · **PASS**　Accept a value beyond JavaScript safe-integer precision.，辨認案例 CASE-31
- MUT-16 · mutation · **PASS**　Reject a browser-valid whole-number decimal representation such as 2.0.，辨認案例 CASE-32
- MUT-17 · mutation · **PASS**　Trust a rounded valueAsNumber and accept a high-precision fractional input as integer 2.，辨認案例 CASE-33
- AC-04 · manual · **PASS**　Codex implementation agent · 2026-12-25　CLI 0.179.0 接受 multi_agent=false、V2=true、上限 2，唯讀回合完成並出現三個 child thread；CLI 0.136.0 在 strict-config 階段拒絕啟動參數。（verification/evidence/CASE-21.md）
- semantics · semantics · **PASS**　核對 5 條規則，8 組固定探索

[完整執行紀錄](verification/results.json) · [失敗與反例](verification/counterexamples.json) · [需求與驗收帳](verification/ledger.json)

在專案根目錄執行以下指令。若已移除專用環境，請用 Python 3.11～3.14 取代指令開頭的直譯器路徑，由啟動程式重建環境。修改需求、程式來源、驗收或模型後應重新驗證。

```sh
python -I -B .agents/skills/harness/scripts/bootstrap.py --timeout 90 .harness/specs/codex-multi-agent-v2
```

## 10. 驗證限制、風險與結論

features.multi_agent_v2 未列於現行公開 Codex 設定參考。實作前須驗證每個支援 CLI 版本的 strict-config 與實際事件 payload；未支援時明確阻擋，不自動映射或靜默移除。若 V2=true 且進階 TOML 明確設定 agents.enabled=false，設定在啟動 CLI 前拒絕，不自動啟用子 Agent 工具。事件只保留必要名稱、類型和狀態，不保存子 Agent 完整對話。 AC-05 覆蓋前端數字欄位正規化；實際 CLI key/payload 仍只由 AC-04 的版本化 runtime 證據決定。

本版必要驗收均取得範圍內有效證據。產品實作仍須依本文件驗收。
