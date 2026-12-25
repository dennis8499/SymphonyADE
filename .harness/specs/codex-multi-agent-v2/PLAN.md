# Codex Multi-Agent V2 支援｜開發計畫

**正式計畫**　工作代號 codex-multi-agent-v2　類型 feature　計畫審查 PASS

內容版本 `673b58ac5f7084881fc531e0c3a538980b33490291827835e124a44ddfafddec`

## 1. 目標及成功條件

讓使用者在 SymphonyADE 中 opt-in 使用 Codex CLI Multi-Agent V2，透過可視設定正確設定單一 CLI 工作階段子 Agent 上限，並辨識子 Agent 活動。

- 使用者　在 SymphonyADE 使用 Codex CLI 的開發者。
- 成功條件　開發者可明確啟用 Codex CLI Multi-Agent V2、設定每個 CLI 工作階段的子 Agent 並行上限，並在工作活動中辨識子 Agent 進度。完整開發範本仍預設關閉 V2。

## 2. 需求與範圍

請幫我根據 Codex Multi-Agent V2 的官方最佳實踐來建立開發計畫書
在 SymphonyADE 中完善 Codex CLI Multi-Agent V2 支援


- 納入　以 CLI 原生設定控制 V2 與每回合子 Agent 上限；V2 開啟後只提示主 Agent分派獨立、有界工作；把已核實的子 Agent 生命週期事件送入既有 Activity 顯示和儲存流程。
- 排除　不由 SymphonyADE 直接建立或排程子 Agent；不移植 Responses API 多代理協定；不保存子 Agent 完整對話；不改動 GitLab 派工、主任務並行限制或發佈契約。

### 現況與影響

完整開發範本預設 multi_agent=true、multi_agent_v2=false。一般設定已有兩個 feature checkbox，但無子 Agent 數值欄位。CodexSession 已辨識 collabAgentToolCall、subAgentActivity，卻先略過非主 thread；Activity JSON 已由 Store 持久化並供工作台重播。 HTML number input 的 DOM value 是文字；UI 必須明確正規化後才寫入 TOML integer。

# Codex CLI Multi-Agent V2 支援｜上下文

盤點日期：2026-12-24。工作區根目錄是 SymphonyADE 單一 Git 專案。`codex --version` 實際回報 `codex-cli 0.179.0`；README 記載已測 CLI 為 `0.177.4`，因此本次不能把舊版驗證當作 0.179.0 或後續版的 V2 證據。

## 使用者目標

原話在 `request.json`：希望依 Codex Multi-Agent V2 官方最佳實踐建立計畫；之後指定成果為「在 SymphonyADE 中完善 Codex CLI Multi-Agent V2 支援」。這是規劃授權，不是產品實作授權。

## 官方依據

- Codex CLI [Configuration Reference](https://developers.openai.com/codex/config-reference/) 公開列出 `features.multi_agent`（stable、預設開啟），也列出 `[agents].enabled`（預設 true）與 `agents.max_concurrent_threads_per_session`；後者只計 spawned-agent threads、不含主 thread，留白時由 Codex 選預設值。現行公開參考未列本專案使用的 `features.multi_agent_v2`；不能由基礎多 Agent 欄位推定 V2 key 或 child-event payload 的支援，仍須按實際版本用 strict-config 與 runtime evidence 建立支援矩陣。
- Codex [Subagents 指南](https://developers.openai.com/codex/multi-agent/) 說明目前本機 Codex CLI 可按使用者指示或適用 AGENTS.md／skill 指示分派，主 thread 收集子 Agent 結果；子 Agent 會增加 token 用量。指南建議從獨立、偏讀取的工作開始，謹慎處理平行寫入，並讓 delegation prompt 說清楚拆分方式、等待條件及回傳摘要。
- 官方設定文件只作為設定欄位與語意來源。本專案的 V2 flag、既有基礎多 Agent 開關與 app-server 子 Agent 事件格式，仍須按 CLI 版本以 strict-config 和實際執行期證據核實，不以其他 API 的 beta 協定代替。

## UI 型別邊界

- MDN 的 [HTMLInputElement.valueAsNumber](https://developer.mozilla.org/en-US/docs/Web/API/HTMLInputElement/valueAsNumber) 說明數字控制項會回傳 number，無法轉換時回傳 NaN；因此空欄需先用 input.value 判斷並映射成「移除本層 override」，非空值再檢查正整數後提交。

## 專案現況

- `src/SymphonyADE.Core/RunSettings.cs` 的受限模式將 `features.multi_agent` 與 `features.multi_agent_v2` 都關閉；完整開發模式開啟 `multi_agent`、關閉 `multi_agent_v2`。兩者目前都是獨立的布林設定。使用者可在 `src/SymphonyADE.Desktop/Web/preferences.js` 分別調整兩項。
- `src/SymphonyADE.Agents.Codex/CodexConfiguration.cs` 會以 `codex app-server --strict-config` 檢查設定，讀回兩項 feature flag，並檢查 managed `featureRequirements`。V2 的啟用情形會進入環境診斷。
- `src/SymphonyADE.Agents.Codex/CodexSession.cs` 已辨認 `collabAgentToolCall` 和 `subAgentActivity` 項目，但目前轉成一般 `tool` 活動字串，只拼出 `tool`、`kind` 和開始／完成狀態。收到非主 thread 的 event 時，主 thread 過濾器會略過該 event；需以目前 CLI 實際事件確認 V2 子 Agent 觀測方式。
- `AgentEvent` 在 `src/SymphonyADE.Core/Contracts.cs` 目前只有 `Kind`、`Text`。`Engine.Log` 將非串流活動交給 `IStateStore.Log`；`src/SymphonyADE.Infrastructure/Store.cs` 將 `Activity` JSON 放在 SQLite `events.body`。預定設計可先沿用此表，不預設需要資料表 migration。
- README 的全域並行數與每專案並行數約束 SymphonyADE 同時派工的主任務。它們不是 Codex CLI 單一任務內的子 Agent thread 上限，兩種併行控制不可共用一個欄位或數值。
- `docs/User-Guide.zh-TW.md` 的完整開發模式目前要求使用者、`AGENTS.md` 或適用 Skill 明確要求後才啟動子 Agent。若要在 V2 開啟時改成按任務特性主動分工，這會改變現有使用者可見規則，須先取得決議。

## 已核定的設計

1. Q-01 A：V2 維持 opt-in，完整開發範本仍預設關閉。
2. Q-02 A：V2 開啟後，僅對獨立有界工作提示主 Agent 分派；避開小型、相依和共享寫入，並由主 Agent 整合。
3. Q-03 A：一般執行環境設定提供子 Agent 並行上限；留白移除 SymphonyADE 本層覆寫，沿 CLI 設定層級解析，未設定時用 CLI 預設；正整數才寫入。此值和 SymphonyADE 主任務並行欄位分開。

## 驗證邊界

本次只規劃，未執行產品測試、未呼叫 CLI 建立回合、未取得實際 V2 子 Agent event receipt。測試檔名只代表可追查的現有測試範圍；未核對斷言之前不作為已通過的基準。

## 3. 使用情境與預期結果

| 功能 | 前提 | 操作 | 預期結果 | 案例 |
| --- | --- | --- | --- | --- |
| Codex Multi-Agent V2 支援 | 開發者開啟一般 Codex 執行環境設定。 | 使用完整開發範本並留白子 Agent 上限。 | multi_agent_v2=false，並無本層 concurrency key。 | CASE-01 |
| Codex Multi-Agent V2 支援 | 開發者開啟一般 Codex 執行環境設定。 | 啟用 V2 並留白上限。 | V2 設為 true，CLI 上限沿用預設。 | CASE-02 |
| Codex Multi-Agent V2 支援 | 開發者開啟一般 Codex 執行環境設定。 | 啟用 V2 並輸入 2。 | CLI 上限為 2；SymphonyADE 任務並行值不變。 | CASE-03 |
| Codex Multi-Agent V2 支援 | 開發者開啟一般 Codex 執行環境設定。 | V2 關閉但填入 CLI 子 Agent 上限 1。 | V2 保持關閉，子 Agent 上限獨立保留。 | CASE-04 |
| Codex Multi-Agent V2 支援 | 開發者開啟一般 Codex 執行環境設定。 | 填入 0。 | 在執行前拒絕且不保存本次設定。 | CASE-05 |
| Codex Multi-Agent V2 支援 | 開發者開啟一般 Codex 執行環境設定。 | 填入 -1。 | 在執行前拒絕且不保存本次設定。 | CASE-06 |
| Codex Multi-Agent V2 支援 | 開發者開啟一般 Codex 執行環境設定。 | 直接送入非整數型別。 | 拒絕輸入，無 TOML 寫入。 | CASE-07 |
| Codex Multi-Agent V2 支援 | 開發者開啟一般 Codex 執行環境設定。 | V2 關閉且 child limit 留白。 | V2 關閉、CLI 上限沿用預設、SymphonyADE 主任務並行設定完全不變。 | CASE-08 |
| Codex Multi-Agent V2 支援 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 | 工作適合平行但 V2 關閉且未明確要求。 | 主 Agent 自行完成。 | CASE-09 |
| Codex Multi-Agent V2 支援 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 | V2 開啟，兩項獨立有界工作。 | 可分派子 Agent，主任務等待並整合結果。 | CASE-10 |
| Codex Multi-Agent V2 支援 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 | 兩項工作會寫入同一共享檔案。 | 不分派，留給主 Agent 協調寫入。 | CASE-11 |
| Codex Multi-Agent V2 支援 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 | 後續工作需等待前項輸出。 | 按相依順序由主 Agent 處理。 | CASE-12 |
| Codex Multi-Agent V2 支援 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 | 工作很短且分派成本不成比例。 | 由主 Agent 直接完成。 | CASE-13 |
| Codex Multi-Agent V2 支援 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 | 子工作沒有清楚交付邊界。 | 不分派，先由主 Agent 澄清或拆界。 | CASE-14 |
| Codex Multi-Agent V2 支援 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 | 使用者明確要求對獨立唯讀工作分工但 V2 關閉。 | 保留原明確要求分工行為。 | CASE-15 |
| Codex Multi-Agent V2 支援 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 | 明確要求分工但子工作寫入同一檔案。 | 維持主 Agent 協調，不平行寫入。 | CASE-16 |
| Codex Multi-Agent V2 支援 | Codex app-server 傳入帶 threadId 的通知。 | 收到子 Agent 呼叫開始事件。 | 工作活動顯示子 Agent 呼叫正在執行。 | CASE-17 |
| Codex Multi-Agent V2 支援 | Codex app-server 傳入帶 threadId 的通知。 | 收到 subAgentActivity 完成事件。 | 工作活動顯示事件種類及完成狀態。 | CASE-18 |
| Codex Multi-Agent V2 支援 | Codex app-server 傳入帶 threadId 的通知。 | 收到未核實的 child-thread event type。 | 不把它冒充成受支援的子 Agent 活動。 | CASE-19 |
| Codex Multi-Agent V2 支援 | Codex app-server 傳入帶 threadId 的通知。 | 收到主 thread 的一般 commandExecution。 | 沿用原本主任務活動處理。 | CASE-20 |
| Codex Multi-Agent V2 支援 | 工作區安裝某一個宣告支援版本的 Codex CLI。 | 在宣告支援的 CLI 版本上檢查所有輸出的 multi-agent 設定（既有開關、V2 開關與子 Agent 上限），再觀測受控的獨立唯讀派工。 | 只有 strict-config 和實際子 Agent 生命週期事件都已證實的 CLI 版本才列為支援；若不支援，回報版本與拒絕原因且不可靜默降級。 | CASE-21 |
| Codex Multi-Agent V2 支援 | 開發者開啟一般 Codex 執行環境設定。 | A string value "2" reaches settings parsing from TOML or a direct configuration caller. | Reject the value before CLI validation and do not persist this settings change. | CASE-22 |
| Codex Multi-Agent V2 支援 | The developer edits the child-agent limit in the visible Codex preferences form. | Enter 2 in the child-agent limit number control. | Save numeric integer 2 and read it back unchanged. | CASE-23 |
| Codex Multi-Agent V2 支援 | The developer edits the child-agent limit in the visible Codex preferences form. | Clear the child-agent limit field. | Remove this scope override and leave the CLI default in effect. | CASE-24 |
| Codex Multi-Agent V2 支援 | The developer edits the child-agent limit in the visible Codex preferences form. | Enter 0 in the child-agent limit field. | Keep the entered text visible and do not save the settings. | CASE-25 |
| Codex Multi-Agent V2 支援 | The developer edits the child-agent limit in the visible Codex preferences form. | Enter -1 in the child-agent limit field. | Keep the entered text visible and do not save the settings. | CASE-26 |
| Codex Multi-Agent V2 支援 | The developer edits the child-agent limit in the visible Codex preferences form. | Enter 0.5. The browser reports valueAsNumber as 0.5, which must not be truncated into an integer. | Keep the entered value visible and do not save the settings. | CASE-27 |
| Codex Multi-Agent V2 支援 | The developer edits the child-agent limit in the visible Codex preferences form. | Enter 1 in the child-agent limit field. | Save numeric integer 1 and read it back unchanged. | CASE-28 |
| Codex Multi-Agent V2 支援 | The developer edits the child-agent limit in the visible Codex preferences form. | The form value is 2 but the normalized integer supplied to save is 1. | Reject the mismatched value and leave the existing setting unchanged. | CASE-29 |
| Codex Multi-Agent V2 支援 | The developer edits the child-agent limit in the visible Codex preferences form. | Enter Number.MAX_SAFE_INTEGER in the child-agent limit field. | Save the exact integer value and read it back unchanged. | CASE-30 |
| Codex Multi-Agent V2 支援 | The developer edits the child-agent limit in the visible Codex preferences form. | Enter the first integer above Number.MAX_SAFE_INTEGER. | Keep the entered value visible and do not save the settings. | CASE-31 |
| Codex Multi-Agent V2 支援 | The developer edits the child-agent limit in the visible Codex preferences form. | Enter 2.0 in the step-one child-agent limit control; valueAsNumber is 2. | Save numeric integer 2 and read it back unchanged. | CASE-32 |
| Codex Multi-Agent V2 支援 | The developer edits the child-agent limit in the visible Codex preferences form. | Enter 2.0000000000000001; the browser reports valueAsNumber as 2.0 after numeric precision rounding. | Reject the exact text/value mismatch, preserve the previous setting, and do not save. | CASE-33 |
| Codex Multi-Agent V2 支援 | Codex app-server 傳入帶 threadId 的通知。 | Receive a verified subAgentActivity event for a child thread, then reopen the task history. | Show the same concise child-agent activity kind and status in the live stream and history replay. | CASE-34 |
| Codex Multi-Agent V2 支援 | 開發者開啟一般 Codex 執行環境設定。 | Advanced TOML explicitly sets features.multi_agent_v2=true and agents.enabled=false. | Reject the incompatible configuration before CLI startup; agents.enabled remains false and child-agent tools are not automatically enabled. The product assertion separately compares the original Advanced TOML string before and after rejection and requires byte-for-byte equality. | CASE-35 |

## 4. C1 系統情境

保存每個工作區／專案的 Codex CLI 設定，提供有界主任務提示，並將 CLI 活動呈現給開發者。

箭頭由發起端指向接收端。以下描述預期設計，實作結果另見同版追溯報告。

~~~mermaid
flowchart LR
  n0["使用者 · SymphonyADE 開發者"]
  n1["外部系統 · Codex CLI app-server"]
  n2["系統 · SymphonyADE Codex CLI 工作階段支援"]
  n0 -->|"開發者維護這個工作區或專案的 Codex CLI 設定"| n2
  n2 -->|"設定 CLI V2 與 CLI 工作階段子 Agent 上限"| n1
  n2 -->|"交付經 scope 合併與 CLI 驗證的主任務提示"| n1
  n1 -->|"讓主任務活動可識別 CLI 子 Agent 生命週期"| n2
~~~

| 發起端 | 互動 | 接收端 | 關係與依據 |
| --- | --- | --- | --- |
| 使用者 · SymphonyADE 開發者 | 開發者維護這個工作區或專案的 Codex CLI 設定 | 系統 · SymphonyADE Codex CLI 工作階段支援 | LINK-01 · CLAIM-01、CLAIM-02、CLAIM-07 |
| 系統 · SymphonyADE Codex CLI 工作階段支援 | 設定 CLI V2 與 CLI 工作階段子 Agent 上限 | 外部系統 · Codex CLI app-server | LINK-02 · CLAIM-01、CLAIM-02、CLAIM-06、CLAIM-07 |
| 系統 · SymphonyADE Codex CLI 工作階段支援 | 交付經 scope 合併與 CLI 驗證的主任務提示 | 外部系統 · Codex CLI app-server | LINK-03 · CLAIM-03、CLAIM-04 |
| 外部系統 · Codex CLI app-server | 讓主任務活動可識別 CLI 子 Agent 生命週期 | 系統 · SymphonyADE Codex CLI 工作階段支援 | LINK-04 · CLAIM-05、CLAIM-06 |

- SymphonyADE 開發者　調整 Codex 執行環境設定並檢視工作進度。
- Codex CLI app-server　驗證設定、執行主 Agent、派生子 Agent 並送出活動事件。

## 5. C2 容器與資料流

~~~mermaid
flowchart LR
  n0["使用者 · SymphonyADE 開發者"]
  n1["外部系統 · Codex CLI app-server"]
  subgraph scope["SymphonyADE Codex CLI 工作階段支援"]
    n2["容器 · SymphonyADE 桌面應用程式（.NET、WebView2、SQLite）"]
  end
  n0 -->|"讀取、編輯及儲存 Codex 執行環境設定 · WebView2 preferences.js / configurationDraft, configurationSave"| n2
  n2 -->|"傳送作用域合併後的 TOML 設定並要求嚴格驗證 · codex app-server --strict-config"| n1
  n2 -->|"傳送依設定分流的主任務提示 · Codex CLI turn/start prompt"| n1
  n1 -->|"送出主任務及子 Agent 活動事件 · app-server JSON-RPC notification stream"| n2
~~~

| 發起端 | 互動 | 接收端 | 關係與依據 |
| --- | --- | --- | --- |
| 使用者 · SymphonyADE 開發者 | 讀取、編輯及儲存 Codex 執行環境設定 · WebView2 preferences.js / configurationDraft, configurationSave | 容器 · SymphonyADE 桌面應用程式（.NET、WebView2、SQLite） | LINK-01 · CLAIM-01、CLAIM-02、CLAIM-07 |
| 容器 · SymphonyADE 桌面應用程式（.NET、WebView2、SQLite） | 傳送作用域合併後的 TOML 設定並要求嚴格驗證 · codex app-server --strict-config | 外部系統 · Codex CLI app-server | LINK-02 · CLAIM-01、CLAIM-02、CLAIM-06、CLAIM-07 |
| 容器 · SymphonyADE 桌面應用程式（.NET、WebView2、SQLite） | 傳送依設定分流的主任務提示 · Codex CLI turn/start prompt | 外部系統 · Codex CLI app-server | LINK-03 · CLAIM-03、CLAIM-04 |
| 外部系統 · Codex CLI app-server | 送出主任務及子 Agent 活動事件 · app-server JSON-RPC notification stream | 容器 · SymphonyADE 桌面應用程式（.NET、WebView2、SQLite） | LINK-04 · CLAIM-05、CLAIM-06 |

| 容器 | 技術 | 責任 |
| --- | --- | --- |
| SymphonyADE 桌面應用程式 | .NET、WebView2、SQLite | 呈現設定與工作活動，產生主任務提示並保存活動紀錄。 |

## 6. C3 元件與變更

### SymphonyADE 桌面應用程式

呈現設定與工作活動，產生主任務提示並保存活動紀錄。

~~~mermaid
flowchart LR
  n0["使用者 · SymphonyADE 開發者"]
  n1["外部系統 · Codex CLI app-server"]
  subgraph scope["SymphonyADE 桌面應用程式"]
    n2["元件 · 執行環境設定"]
    n3["元件 · 工作提示組成器"]
    n4["元件 · Codex 活動接收器與工作台"]
  end
  n0 -->|"讀取、編輯及儲存 Codex 執行環境設定 · WebView2 preferences.js / configurationDraft, configurationSave"| n2
  n2 -->|"傳送作用域合併後的 TOML 設定並要求嚴格驗證 · codex app-server --strict-config"| n1
  n3 -->|"傳送依設定分流的主任務提示 · Codex CLI turn/start prompt"| n1
  n1 -->|"送出主任務及子 Agent 活動事件 · app-server JSON-RPC notification stream"| n4
~~~

| 發起端 | 互動 | 接收端 | 關係與依據 |
| --- | --- | --- | --- |
| 使用者 · SymphonyADE 開發者 | 讀取、編輯及儲存 Codex 執行環境設定 · WebView2 preferences.js / configurationDraft, configurationSave | 元件 · 執行環境設定 | LINK-01 · CLAIM-01、CLAIM-02、CLAIM-07 |
| 元件 · 執行環境設定 | 傳送作用域合併後的 TOML 設定並要求嚴格驗證 · codex app-server --strict-config | 外部系統 · Codex CLI app-server | LINK-02 · CLAIM-01、CLAIM-02、CLAIM-06、CLAIM-07 |
| 元件 · 工作提示組成器 | 傳送依設定分流的主任務提示 · Codex CLI turn/start prompt | 外部系統 · Codex CLI app-server | LINK-03 · CLAIM-03、CLAIM-04 |
| 外部系統 · Codex CLI app-server | 送出主任務及子 Agent 活動事件 · app-server JSON-RPC notification stream | 元件 · Codex 活動接收器與工作台 | LINK-04 · CLAIM-05、CLAIM-06 |

**CMP-01　執行環境設定**　編輯 V2 opt-in 與可留白的正整數子 Agent 上限，並將 UI 數字轉成設定型別。

| 設計 | 位置 | 變更或保留依據 | 任務 | 代表案例 | 驗收與測試 |
| --- | --- | --- | --- | --- | --- |
| [FE-01](FRONTEND.md) · 修改 | app/src/SymphonyADE.Desktop/Web/preferences.js · normalizePositiveSafeInteger | 補上一般偏好設定中的 V2 opt-in 與子 Agent 上限；明確把 HTML number-control valueAsNumber 正規化和 TOML integer 型別分開，沿用 workspace/project scope。 | TASK-02 | CASE-01、CASE-02、CASE-03、CASE-04、CASE-05、CASE-06、CASE-07、CASE-08、CASE-21、CASE-22、CASE-23、CASE-24、CASE-25、CASE-26、CASE-27、CASE-28、CASE-29、CASE-30、CASE-31、CASE-32、CASE-33、CASE-35 | AC-01、AC-04、AC-05、TEST-01、TEST-04、TEST-05、TEST-07、TEST-08 |
| [BE-01](BACKEND.md) · 修改 | app/src/SymphonyADE.Agents.Codex/CodexConfiguration.cs · CodexSession | 沿用現有 scope-aware TOML draft/save，提供正整數設定與 strict-config 相容性診斷。 | TASK-02 | CASE-01、CASE-02、CASE-03、CASE-04、CASE-05、CASE-06、CASE-07、CASE-08、CASE-21、CASE-22、CASE-23、CASE-24、CASE-25、CASE-26、CASE-27、CASE-28、CASE-29、CASE-30、CASE-31、CASE-32、CASE-33、CASE-35 | AC-01、AC-04、AC-05、TEST-01、TEST-04、TEST-05、TEST-07、TEST-08 |
| [BE-04](BACKEND.md) · 修改 | app/src/SymphonyADE.Core/RunSettings.cs · RunSettings | 在 CLI adapter 使用設定前驗證合併後的 V2／子 Agent 設定，避免無效型別或互斥選項進入工作階段。 | TASK-02 | CASE-01、CASE-02、CASE-03、CASE-04、CASE-05、CASE-06、CASE-07、CASE-08、CASE-22、CASE-35 | AC-01、TEST-01 |

**CMP-02　工作提示組成器**　依 V2 設定加入符合官方建議的分工規則。

| 設計 | 位置 | 變更或保留依據 | 任務 | 代表案例 | 驗收與測試 |
| --- | --- | --- | --- | --- | --- |
| [BE-02](BACKEND.md) · 修改 | app/src/SymphonyADE.Infrastructure/WorkflowLoader.cs · Resolve | 將已核定的獨立有界派工規則綁定到有效 V2 設定，保持 V2 關閉時既有明確要求行為。 | TASK-03 | CASE-09、CASE-10、CASE-11、CASE-12、CASE-13、CASE-14、CASE-15、CASE-16 | AC-02、TEST-02 |

**CMP-04　Codex 活動接收器與工作台**　保留辨識到的子 Agent 生命週期事件並即時／歷史顯示。

| 設計 | 位置 | 變更或保留依據 | 任務 | 代表案例 | 驗收與測試 |
| --- | --- | --- | --- | --- | --- |
| [BE-03](BACKEND.md) · 修改 | app/src/SymphonyADE.Agents.Codex/CodexSession.cs · CodexSession | 避免 primary thread filter 丟棄已核實 child event，並轉成既有精簡 AgentEvent。 | TASK-04 | CASE-17、CASE-18、CASE-19、CASE-20、CASE-21、CASE-34 | AC-03、AC-04、TEST-03、TEST-04、TEST-06、TEST-07、TEST-08 |

## 7. 介面與資料契約

維持 V2 opt-in；普通設定新增可留白的 CLI 原生正整數上限；提示政策條件式依 V2 設定；對 app-server child event 調整 thread 過濾和 Activity 格式。 UI numeric control 的 DOM string、valueAsNumber 和後端 TOML integer 為不同型別邊界；空欄先映射為無 override。

沿用 WebView2 preferences.js → ConfigurationCommands → Codex CLI TOML；WorkflowLoader 組成主任務提示；Codex app-server 事件由 CodexSession 轉成 Activity，沿用 Engine、SQLite events.body 和工作台即時／歷史顯示。

### 現況依據與影響範圍

- 原始依據　[request.json](<request.json>)
- 原始依據　[context.md](<context.md>)
- 原始依據　[../../../README.md](<../../../README.md>)
- 原始依據　[../../../docs/User-Guide.zh-TW.md](<../../../docs/User-Guide.zh-TW.md>)
- 原始依據　[../../../docs/Codex.example.toml](<../../../docs/Codex.example.toml>)
- 原始依據　[../../../src/SymphonyADE.Core/RunSettings.cs](<../../../src/SymphonyADE.Core/RunSettings.cs>)
- 原始依據　[../../../src/SymphonyADE.Core/Contracts.cs](<../../../src/SymphonyADE.Core/Contracts.cs>)
- 原始依據　[../../../src/SymphonyADE.Agents.Codex/CodexConfiguration.cs](<../../../src/SymphonyADE.Agents.Codex/CodexConfiguration.cs>)
- 原始依據　[../../../src/SymphonyADE.Agents.Codex/CodexSession.cs](<../../../src/SymphonyADE.Agents.Codex/CodexSession.cs>)
- 原始依據　[../../../src/SymphonyADE.Orchestration/Engine.cs](<../../../src/SymphonyADE.Orchestration/Engine.cs>)
- 原始依據　[../../../src/SymphonyADE.Infrastructure/Store.cs](<../../../src/SymphonyADE.Infrastructure/Store.cs>)
- 原始依據　[../../../src/SymphonyADE.Desktop/Web/preferences.js](<../../../src/SymphonyADE.Desktop/Web/preferences.js>)
- 原始依據　[../../../src/SymphonyADE.Desktop/Web/main.js](<../../../src/SymphonyADE.Desktop/Web/main.js>)
- 原始依據　[../../../tests/SymphonyADE.UnitTests/SettingsTests.cs](<../../../tests/SymphonyADE.UnitTests/SettingsTests.cs>)
- 原始依據　[../../../tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs](<../../../tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs>)
- 原始依據　[../../../tests/SymphonyADE.IntegrationTests/CodexTests.cs](<../../../tests/SymphonyADE.IntegrationTests/CodexTests.cs>)
- 原始依據　[../../../tests/SymphonyADE.DesktopTests/DesktopTests.cs](<../../../tests/SymphonyADE.DesktopTests/DesktopTests.cs>)
- 原始依據　[../../../src/SymphonyADE.Infrastructure/WorkflowLoader.cs](<../../../src/SymphonyADE.Infrastructure/WorkflowLoader.cs>)
- 原始依據　[evidence/baseline-app.md](<evidence/baseline-app.md>)
- app（.，修改及驗證）　一般設定、工作提示、Codex CLI 子 Agent 事件及既有活動顯示。

### 重新規劃影響

原始開工版本 e6132c1451477a157972dea91266cb6c0fc1f652ce340705bf5d525a5e8eb03f　前次開工版本 6a6a8cfdd86bcddb5f650d499a344e6f436f0205a10a04ff547e7878c2713c41
- app 新增範圍　無
- 已在原範圍修改　docs/User-Guide.zh-TW.md, src/SymphonyADE.Agents.Codex/CodexConfiguration.cs, src/SymphonyADE.Agents.Codex/CodexSession.cs, src/SymphonyADE.Core/RunSettings.cs, src/SymphonyADE.Desktop/Web/preferences.js, src/SymphonyADE.Infrastructure/WorkflowLoader.cs, tests/SymphonyADE.DesktopTests/DesktopTests.cs, tests/SymphonyADE.IntegrationTests/CodexTests.cs, tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs, tests/SymphonyADE.UnitTests/EngineTests.cs, tests/SymphonyADE.UnitTests/SettingsTests.cs
- 本版納入的既有差異　無
- 舊快照排除的建置產物共 0 件
- 影響項目　TASK-01, TASK-02, TASK-03, TASK-04, AC-01, AC-02, AC-03, AC-04, AC-05, TEST-01, TEST-02, TEST-03, TEST-04, TEST-05, TEST-06, TEST-07, TEST-08

### 規則與不變條件

- **REQ-1**　SymphonyADE 完善 Codex CLI Multi-Agent V2 支援，並將子 Agent 並行控制與 SymphonyADE 主任務並行限制清楚區分。（SRC-2）　TERM-001, TERM-002
- **REQ-2**　完整開發模式保持 V2 關閉，使用者明確 opt-in 後才啟用 V2。（DEC-01）　TERM-001
- **REQ-3**　V2 開啟後，只提示主 Agent 分派獨立、有界且非小型工作；避免相依或共享寫入，並由主 Agent 整合結果。（DEC-02）　TERM-001
- **REQ-4**　一般設定提供子 Agent 並行上限；留白沿用 Codex CLI 預設，填寫只接受正整數。（DEC-03）　TERM-002

### 三層開發文件

[前端](FRONTEND.md) · [後端](BACKEND.md) · [資料表](DB-TABLES.md) · [需求快照](request.json)

- FE-01　PASS　修改，核對 2 個欄位，src/SymphonyADE.Desktop/Web/preferences.js · normalizePositiveSafeInteger
- BE-01　PASS　修改，核對 2 個欄位，src/SymphonyADE.Agents.Codex/CodexConfiguration.cs · CodexSession
- BE-04　PASS　修改，核對 0 個欄位，src/SymphonyADE.Core/RunSettings.cs · RunSettings
- BE-02　PASS　修改，核對 0 個欄位，src/SymphonyADE.Infrastructure/WorkflowLoader.cs · Resolve
- BE-03　PASS　修改，核對 0 個欄位，src/SymphonyADE.Agents.Codex/CodexSession.cs · CodexSession
- DB-01　PASS　子 Agent 活動沿用現有 Activity kind/text 和 events.body JSON；此工作不新增或更改資料表、欄位、索引或 migration，活動寫入／重播屬於既有介面回歸。

## 8. 開發順序與交付

### TASK-01　先針對每個預定支援的 Codex CLI 版本，確認本專案既有 features.multi_agent、V2 flag 與 agents.max_concurrent_threads_per_session 的 strict-config 接受行為及版本化設定對映；留白與正整數各測一次。再用兩項獨立唯讀工作取得去識別化的 app-server 子 Agent 開始／完成事件樣本。若 key、語意或事件不受支援，先停止宣稱支援並記錄可辨識錯誤，不做靜默降級。

- 修改　app　tests/SymphonyADE.IntegrationTests/CodexTests.cs, docs/User-Guide.zh-TW.md
- 前置任務　無
- 交付　具 CLI 版本、公開設定對照、strict-config 結果、實際事件欄位及限制的相容性證據。（AC-04）

### TASK-02　在一般 Codex 執行環境偏好設定增加 V2 opt-in 與 agents.max_concurrent_threads_per_session 整數欄位；將 number input 的 valueAsNumber 正規化為數值 TOML，留白移除本層覆寫，只接受正 safe integer；無效值保留畫面輸入且拒絕儲存。沿用 workspace/project scope，不改變 SymphonyADE 主任務並行欄位；未支援 CLI 版本須明確回報。

- 修改　app　src/SymphonyADE.Core/RunSettings.cs, src/SymphonyADE.Desktop/ConfigurationCommands.cs, src/SymphonyADE.Desktop/Web/preferences.js, src/SymphonyADE.Agents.Codex/CodexConfiguration.cs, tests/SymphonyADE.UnitTests/SettingsTests.cs, tests/SymphonyADE.IntegrationTests/CodexTests.cs, tests/SymphonyADE.DesktopTests/DesktopTests.cs
- 前置任務　TASK-01
- 交付　可持久化、經 UI/設定回歸驗證並由 CLI strict-config 閘門核對的設定介面。（AC-01, AC-04, AC-05）

### TASK-03　依有效 V2 設定調整 WorkflowLoader 的內建主任務提示。V2 關閉時保留明確要求才派工；V2 開啟時只提示主 Agent 將獨立、有界的工作分派給 CLI 子 Agent，避開小型、相依和共享寫入，等待結果並由主 Agent 整合。

- 修改　app　src/SymphonyADE.Infrastructure/WorkflowLoader.cs, tests/SymphonyADE.UnitTests/SettingsTests.cs, docs/User-Guide.zh-TW.md
- 前置任務　TASK-01, TASK-02
- 交付　可由設定控制且有明確安全界線的提示及單元回歸。（AC-02）

### TASK-04　依已驗證事件樣本解析 collabAgentToolCall 和 subAgentActivity；調整 child thread 過濾順序，保留可取得的子 Agent 名稱、活動種類與開始／完成狀態，送入既有 Activity kind/text。確認即時和歷史顯示同值，不保存完整子 Agent 對話。

- 修改　app　src/SymphonyADE.Agents.Codex/CodexSession.cs, src/SymphonyADE.Orchestration/Engine.cs, src/SymphonyADE.Infrastructure/Store.cs, src/SymphonyADE.Desktop/Web/main.js, tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs, tests/SymphonyADE.UnitTests/EngineTests.cs, tests/SymphonyADE.DesktopTests/DesktopTests.cs
- 前置任務　TASK-01, TASK-02
- 交付　不遺失 child thread 事件、可重播的精簡活動紀錄，且不需 SQLite schema migration。（AC-03, AC-04）

## 9. 產品驗收

### AC-01　V2 預設關閉且可 opt-in；上限留白時不寫入此層 key，正整數原值寫入，零、負數及非整數拒絕；SymphonyADE 主任務並行值不變。V2=true 且 agents.enabled=false 時，在啟動 CLI 前拒絕並保留使用者設定，不自動啟用子 Agent 工具。

- 前提　開發者開啟一般 Codex 執行環境設定。
- 操作　未覆寫 V2 或子 Agent 上限、明確啟用 V2、留白或輸入上限值；或進階 TOML 明確停用 agents.enabled。
- 獨立依據　已核定 Q-01、Q-03；CLI config reference 對 agents.max_concurrent_threads_per_session 的未設定語意與不含 primary thread 說明。V2 flag 需另做 CLI 相容閘門。
- [None, None] → 預期 ['valid', False, None, None]
- [True, None] → 預期 ['valid', True, None, None]
- [True, 2] → 預期 ['valid', True, 2, None]
- [False, 1] → 預期 ['valid', False, 1, None]
- [True, 0] → 預期 ['reject', False, None, None]
- [True, -1] → 預期 ['reject', False, None, None]
- [True, 0.5] → 預期 ['reject', False, None, None]
- [False, None] → 預期 ['valid', False, None, None]
- [True, '2'] → 預期 ['reject', False, None, None]
- [True, None, False] → 預期 ['reject', False, None, False]

### AC-02　V2 開啟且工作獨立、有界、非小型、無相依且無共享寫入時可分派；不合條件時主 Agent 自行處理；分派後主 Agent 等待並整合結果。V2 關閉時維持明確要求才分工。

- 前提　主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。
- 操作　主 Agent 判斷任務是否交給 Codex CLI 子 Agent。
- 獨立依據　已核定 Q-02 A；Codex Subagents guide 的獨立 read-heavy 工作、謹慎平行寫入及清楚分工／等待／摘要建議。
- [False, True, True, False, False, False, False] → 預期 False
- [True, True, True, False, False, False, False] → 預期 True
- [True, True, True, True, False, False, False] → 預期 False
- [True, True, True, False, True, False, False] → 預期 False
- [True, True, True, False, False, True, False] → 預期 False
- [True, True, False, False, False, False, False] → 預期 False
- [False, True, True, False, False, False, True] → 預期 True
- [False, True, True, True, False, False, True] → 預期 False

### AC-03　已核實的 collabAgentToolCall 與 subAgentActivity 不因非主 thread 被略過；名稱／種類及開始或完成狀態可用時進入 Activity；未知 child event 不洩漏為主 Agent 活動。即時及歷史顯示一致，不保存完整子 Agent 對話。

- 前提　Codex app-server 傳入帶 threadId 的通知。
- 操作　事件為已核實的子 Agent 類型，或是未知 child-thread 事件。
- 獨立依據　現行 CodexSession 已辨認兩種 item type，但 child-thread filter 在 switch 前；實際 payload 以 AC-04 手動證據核對。
- ['collabAgentToolCall', True] → 預期 ['agent', 'collabAgentToolCall']
- ['subAgentActivity', True] → 預期 ['agent', 'subAgentActivity']
- ['unknownChildEvent', True] → 預期 ['ignore']
- ['commandExecution', False] → 預期 ['primary', 'commandExecution']
- ['subAgentActivity', True] → 預期 ['agent', 'subAgentActivity']

### AC-04　只有 strict-config 和實際子 Agent 生命週期事件都已證實的 CLI 版本才列為支援；若不支援，回報版本與拒絕原因且不可靜默降級。

- 前提　工作區安裝某一個宣告支援版本的 Codex CLI。
- 操作　在宣告支援的 CLI 版本上檢查所有輸出的 multi-agent 設定（既有開關、V2 開關與子 Agent 上限），再觀測受控的獨立唯讀派工。
- 獨立依據　現行公開 Codex config reference 列 features.multi_agent（stable、預設開啟）、agents.enabled 與 agents.max_concurrent_threads_per_session，但未列本專案使用的 features.multi_agent_v2；V2 支援及 child event payload 需由每個實際 CLI 版本證明。
- 實測原因與方法　每個宣告支援的 CLI 版本，確認 strict-config 接受及實際 app-server 子 Agent event payload；保存版本、隔離設定結果、開始／完成 JSON 和 threadId 對應，並核對不支援版本會明確阻擋。

### AC-05　An empty control removes the current-scope override; a positive safe integer matching the displayed numeric input is saved as a numeric TOML value; mismatched, fractional or unsafe values remain visible and are rejected without saving.

- 前提　The developer edits the child-agent limit in the visible Codex preferences form.
- 操作　The HTML number control is blank or contains a positive integer, zero, a negative number, or a fraction.
- 獨立依據　Q-03 A establishes the visible blank-or-positive-integer field. HTMLInputElement.valueAsNumber can be a number or NaN; the UI model independently checks that the numeric value corresponds to the visible text, is a positive safe integer, and is persisted as a TOML integer.
- ['2', 2] → 預期 ['valid', 2]
- ['', None] → 預期 ['valid', None]
- ['0', 0] → 預期 ['reject', None]
- ['-1', -1] → 預期 ['reject', None]
- ['0.5', 0.5] → 預期 ['reject', None]
- ['1', 1] → 預期 ['valid', 1]
- ['2', 1] → 預期 ['reject', None]
- ['9007199254740991', 9007199254740991] → 預期 ['valid', 9007199254740991]
- ['9007199254740992', 9007199254740992] → 預期 ['reject', None]
- ['2.0', 2.0] → 預期 ['valid', 2]
- ['2.0000000000000001', 2.0] → 預期 ['reject', None]

**TEST-01**　app · 自動 · AC-01

- 操作　執行 SettingsTests 單元測試，逐例檢查預設、opt-in、留白、正整數（包含高於 JavaScript MAX_SAFE_INTEGER 的 Advanced TOML 整數）、零／負數／非整數與 TOML 型別拒絕，並確認主任務併行設定不變；另以 CASE-35 檢查 V2 開啟時明確停用 agents.enabled 會在 CLI 啟動前被拒絕。產品測試先保存 Advanced TOML 原字串，再呼叫 Effective，並比較拒絕前後原字串。
- 通過門檻　所有列名案例通過；Advanced TOML 允許正整數原值（包括高於 JavaScript MAX_SAFE_INTEGER 的整數），並在啟動工作前拒絕零、負數、非整數與字串型別；無效設定不改寫 CLI 預設。JavaScript MAX_SAFE_INTEGER 僅是 WebView 輸入型別邊界。CASE-35 的模型只驗證 agents.enabled=false 的語意值在拒絕後仍為 false；產品斷言另以字串逐字比較驗證 Advanced TOML 拒絕前後 byte-for-byte 相同。
- 留證　SettingsTests TRX、agents.enabled 語意模型結果，以及 Advanced TOML 拒絕前後原字串逐字比較結果。
- 執行參數　['dotnet', 'test', 'tests/SymphonyADE.UnitTests/SymphonyADE.UnitTests.csproj', '--results-directory', '{results}', '--logger', 'trx']
- CASE-01　SymphonyADE.Tests.SettingsTests.MultiAgentV2DefaultsToOptIn
- CASE-02　SymphonyADE.Tests.SettingsTests.MultiAgentV2CanBeEnabledWithoutChildLimitOverride, SymphonyADE.Tests.SettingsTests.MultiAgentV2PreservesTheExistingFeatureFlag
- CASE-03　SymphonyADE.Tests.SettingsTests.ChildAgentLimitAcceptsPositiveIntegers
- CASE-04　SymphonyADE.Tests.SettingsTests.ChildAgentLimitIsIndependentWhenV2Disabled
- CASE-05　SymphonyADE.Tests.SettingsTests.ChildAgentLimitRejectsZero
- CASE-06　SymphonyADE.Tests.SettingsTests.ChildAgentLimitRejectsNegativeValues
- CASE-07　SymphonyADE.Tests.SettingsTests.ChildAgentLimitRejectsNonIntegerInput
- CASE-08　SymphonyADE.Tests.SettingsTests.ChildAgentLimitDoesNotChangeTaskParallelism
- CASE-22　SymphonyADE.Tests.SettingsTests.ChildAgentLimitRejectsNumericStringInput
- CASE-35　SymphonyADE.Tests.SettingsTests.MultiAgentV2RejectsExplicitlyDisabledAgentTools

**TEST-02**　app · 自動 · AC-02

- 操作　檢查 WorkflowLoader 產生提示內容與有效設定的組合；具名測試核對主 Agent 等待子 Agent 完成、審閱結果並整合的責任。
- 通過門檻　全部列名案例通過；V2 開啟也不得提示派發小型、相依或共享寫入工作，並須明確提示主 Agent 等待、審閱及整合委派結果。
- 留證　SettingsTests 工作提示測試的具名輸出及對應提示片段。
- 執行參數　['dotnet', 'test', 'tests/SymphonyADE.UnitTests/SymphonyADE.UnitTests.csproj', '--filter', 'FullyQualifiedName~SettingsTests', '--results-directory', '{results}', '--logger', 'trx']
- CASE-09　SymphonyADE.Tests.SettingsTests.MultiAgentV2KeepsExplicitOnlyDispatchWhenDisabled
- CASE-10　SymphonyADE.Tests.SettingsTests.MultiAgentV2PromptsIndependentBoundedDelegation
- CASE-11　SymphonyADE.Tests.SettingsTests.MultiAgentV2AvoidsSharedWrites
- CASE-12　SymphonyADE.Tests.SettingsTests.MultiAgentV2AvoidsDependentTasks
- CASE-13　SymphonyADE.Tests.SettingsTests.MultiAgentV2KeepsSmallTasksOnMainAgent
- CASE-14　SymphonyADE.Tests.SettingsTests.MultiAgentV2RequiresBoundedWork
- CASE-15　SymphonyADE.Tests.SettingsTests.ExplicitSafeDelegationRemainsAvailableWhenV2IsDisabled
- CASE-16　SymphonyADE.Tests.SettingsTests.ExplicitSharedWriteTaskStaysOnMainAgent

**TEST-03**　app · 自動 · AC-03

- 操作　以 app-server event fixture 驗證 child thread routing、開始／完成文字及 SQLite Activity JSON 寫入／重播；只核對 CodexSession 與 Engine/Store 邊界，不涵蓋 WebView 呈現。
- 通過門檻　已核實的 child start/completion 均存為精簡 Activity 並能讀回；unknown child event 忽略；primary event 保持既有路由；無 schema migration。
- 留證　CodexCompatibilityTests、EngineTests 的逐例 TRX 與 sanitized app-server event fixture。
- 執行參數　['dotnet', 'test', 'tests/SymphonyADE.UnitTests/SymphonyADE.UnitTests.csproj', '--filter', 'FullyQualifiedName~CodexCompatibilityTests|FullyQualifiedName~EngineTests', '--results-directory', '{results}', '--logger', 'trx']
- CASE-17　SymphonyADE.Tests.CodexCompatibilityTests.V2CollabAgentStartEventIsVisible
- CASE-18　SymphonyADE.Tests.CodexCompatibilityTests.V2SubAgentCompletionEventIsVisible, SymphonyADE.Tests.CodexCompatibilityTests.UnknownV2LifecycleValuesRemainVisibleWithoutExposingPayloads
- CASE-19　SymphonyADE.Tests.CodexCompatibilityTests.V2ChildThreadEventsSurvivePrimaryThreadFilter
- CASE-20　SymphonyADE.Tests.EngineTests.ChildAgentActivityPersistsAndReplays

**TEST-04**　app · 人工 · AC-04

- 操作　對每個宣告支援的 codex --version，在隔離工作目錄中檢查既有 features.multi_agent、V2 flag、agents.max_concurrent_threads_per_session 的 TOML 組合（留白／正整數），並執行含兩個獨立唯讀工作的受控回合；保存 sanitized 開始／完成事件 JSON、threadId 關聯及版本。遇到不支援的 key 或事件時，確認有明確版本診斷且不靜默移除設定或把主任務標成 V2 成功。
- 通過門檻　每個宣告支援版本均接受其版本化設定對映並產生可解析 child lifecycle receipt；至少一個不支援版本被明確阻擋，設定不被靜默移除。
- 留證　verification/evidence/CASE-21.md：CLI 版本、官方欄位對照、strict-config 結果、去識別化事件、觀察結果和測試人員。

**TEST-05**　app · 自動 · AC-05

- 操作　以 DesktopTests 的 WebView 偏好設定表單輸入數字，核對 DOM 字串和值的正規化、configurationSave、TOML integer 型別與讀回；涵蓋空白、零、負數、小數、錯誤解析配對及安全整數上界。
- 通過門檻　輸入 2、2.0 及最大安全整數後均以相同 numeric integer 讀回；空白移除本層 key；0、負數、小數、不配對（含高精度小數被 IEEE-754 舍入的情況）或超出安全上界的數值不得儲存，且舊設定不變。
- 留證　DesktopTests TRX、configurationSave numeric 值及設定 TOML 讀回。
- 執行參數　['dotnet', 'test', 'tests/SymphonyADE.DesktopTests/SymphonyADE.DesktopTests.csproj', '--filter', 'FullyQualifiedName~SubAgentLimit', '--results-directory', '{results}', '--logger', 'trx']
- CASE-23　SymphonyADE.Tests.DesktopTests.SubAgentLimitInputConvertsToInteger
- CASE-24　SymphonyADE.Tests.DesktopTests.SubAgentLimitBlankRemovesOverride
- CASE-25　SymphonyADE.Tests.DesktopTests.SubAgentLimitZeroIsRejectedWithoutSaving
- CASE-26　SymphonyADE.Tests.DesktopTests.SubAgentLimitNegativeIsRejectedWithoutSaving
- CASE-27　SymphonyADE.Tests.DesktopTests.SubAgentLimitFractionIsRejectedWithoutSaving
- CASE-28　SymphonyADE.Tests.DesktopTests.SubAgentLimitOneIsAccepted
- CASE-29　SymphonyADE.Tests.DesktopTests.SubAgentLimitMismatchedNormalizationIsRejected
- CASE-30　SymphonyADE.Tests.DesktopTests.SubAgentLimitMaxSafeIntegerIsAccepted
- CASE-31　SymphonyADE.Tests.DesktopTests.SubAgentLimitUnsafeIntegerIsRejected
- CASE-32　SymphonyADE.Tests.DesktopTests.SubAgentLimitIntegralDecimalIsAccepted
- CASE-33　SymphonyADE.Tests.DesktopTests.SubAgentLimitRoundedFractionIsRejectedWithoutSaving

**TEST-06**　app · 自動 · AC-03

- 操作　在 DesktopTests 的實際 WebView2 harness 中，透過 mocked history bridge 載入子 Agent Activity，再送入同一內容的 live event；核對兩處畫面顯示相同種類、標籤和狀態。
- 通過門檻　子 Agent Activity 在 live stream 和重新開啟的 task history 都可見，文字／種類／狀態一致，不重複或遺失。
- 留證　DesktopTests TRX 與 fixture event 的 UI 斷言。
- 執行參數　['dotnet', 'test', 'tests/SymphonyADE.DesktopTests/SymphonyADE.DesktopTests.csproj', '--filter', 'FullyQualifiedName~ChildAgentActivityRendersLiveAndFromHistory', '--results-directory', '{results}', '--logger', 'trx']
- CASE-34　SymphonyADE.Tests.DesktopTests.ChildAgentActivityRendersLiveAndFromHistory

**TEST-07**　app · 自動 · AC-04

- 操作　以 strict-config refusal 與版本 fixture 核對未知設定診斷的版本、欄位名稱與遮蔽，並固定 V2 只允許已有 child lifecycle receipt 的 0.179.0。
- 通過門檻　診斷包含 CLI 版本與可辨識拒絕原因；unknown field 只回報欄位名；0.179.0 通過版本閘門、0.180.0 被拒絕。
- 留證　CodexCompatibilityTests.StrictConfigFailureNamesCliVersionAndReadableReasonWithoutRawPayload 的 TRX。
- 執行參數　['dotnet', 'test', 'tests/SymphonyADE.UnitTests/SymphonyADE.UnitTests.csproj', '--filter', 'FullyQualifiedName~CodexCompatibilityTests.StrictConfigFailureNamesCliVersionAndReadableReasonWithoutRawPayload', '--results-directory', '{results}', '--logger', 'trx']
- CASE-21　SymphonyADE.Tests.CodexCompatibilityTests.StrictConfigFailureNamesCliVersionAndReadableReasonWithoutRawPayload

**TEST-08**　app · 自動 · AC-04

- 操作　先設定 ADE_TEST_CODEX=1，再用 installed Codex CLI 直接呼叫 CodexSession.Validate；檢查 V2=true／legacy=false／limit=2、V2=false／limit=2 及 unknown-field refusal。Start 對 ValidateMultiAgentSettingsForRun 的呼叫由 C4 code review 核對。
- 通過門檻　CLI 0.179.0 strict-config 接受 V2 與 cap-only 組合；unknown field 拒絕訊息含 CLI 版本與欄位名。此項實測 validation helper，實際 Start 呼叫由 C4 code review 核對。
- 留證　在 ADE_TEST_CODEX=1 下執行 CodexTests.InstalledCliValidatesPresetsAndV2OverridesAndRejectsUnknownOptions 的 TRX。
- 執行參數　['dotnet', 'test', 'tests/SymphonyADE.IntegrationTests/SymphonyADE.IntegrationTests.csproj', '--filter', 'FullyQualifiedName~CodexTests.InstalledCliValidatesPresetsAndV2OverridesAndRejectsUnknownOptions', '--results-directory', '{results}', '--logger', 'trx']
- CASE-21　SymphonyADE.Tests.CodexTests.InstalledCliValidatesPresetsAndV2OverridesAndRejectsUnknownOptions

## 10. 風險與復原

Codex 公開設定參考列 features.multi_agent（stable、預設開啟）、agents.enabled 與 agents.max_concurrent_threads_per_session，但未列 features.multi_agent_v2；CLI 版本可能拒絕 V2 key 或改變 app-server child-event shape。CLI 子 Agent 共用工作目錄，平行寫入可能互相覆蓋；額外 Agent 增加 token 用量。

若 CLI 相容性閘門不通過，保留 V2 opt-in 並顯示不支援診斷；可撤回新增的普通設定欄位和提示規則，保留 advanced TOML、原有活動 JSON 及主任務併行控制。SQLite schema 不變。

## 11. 決策及未決事項

- DEC-01　V2 維持 opt-in，完整開發模式預設關閉。　CASE-01
- DEC-02　V2 開啟後只對獨立有界工作分派，避開相依／共享寫入並由主 Agent 整合。　CASE-11
- DEC-03　一般設定新增子 Agent 上限欄位；留白沿用 CLI 預設。　CASE-03

## 12. 雙向對帳與規格證據

| 需求 | 驗收 | 角色 | 開發任務 | 產品檢查 | 規格證據 |
|---|---|---|---|---|---|
| REQ-1, REQ-2, REQ-4 | AC-01 | target | TASK-02 | TEST-01 | z3 PASS / hypothesis PASS / crosshair PASS |
| REQ-3 | AC-02 | target | TASK-03 | TEST-02 | z3 PASS / hypothesis PASS / crosshair PASS |
| REQ-1 | AC-03 | target | TASK-04 | TEST-03, TEST-06 | z3 PASS / hypothesis PASS / crosshair PASS |
| REQ-1 | AC-04 | target | TASK-01, TASK-02, TASK-04 | TEST-04, TEST-07, TEST-08 | manual PASS |
| REQ-4 | AC-05 | target | TASK-02 | TEST-05 | z3 PASS / hypothesis PASS / crosshair PASS |

### 逐項承諾

| 承諾及來源 | 條件 → 預期 | 禁止的副作用 | 風險與驗法 | 案例 | 設計與任務 | 檢查 |
|---|---|---|---|---|---|---|
| CLAIM-01, TERM-001, TERM-002, REQ-1, REQ-2, AC-01 | 載入或編輯完整開發模式設定 → multi_agent_v2 預設 false 且只有明確啟用才設 true；若明確 agents.enabled=false 與 V2=true 衝突，啟動 CLI 前拒絕且不改寫使用者設定 | 範本預設啟用 V2，或靜默啟用明確停用的 agents.enabled | standard · 讀回設定 TOML 與一般設定控制項 | CASE-01, CASE-02, CASE-35 | FE-01, BE-01, BE-04, TASK-02 | TEST-01 |
| CLAIM-02, TERM-001, TERM-002, REQ-1, REQ-4, AC-01 | 設定單一 Codex CLI 工作階段子 Agent 上限 → 留白沿用 CLI default、正整數原值寫入 | 0、負數、非整數寫入；改變 SymphonyADE task concurrency | standard · 核對一般設定 draft/save、TOML 及 global/project task parallelism | CASE-01, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22 | FE-01, BE-01, BE-04, TASK-02 | TEST-01 |
| CLAIM-03, TERM-001, REQ-3, AC-02 | 主 Agent 判斷工作是否平行分派 → V2 可主動分派獨立有界且值得平行的工作；未開啟則不主動分派 | 派發相依或共享寫入工作 | write · 讀取有效提示並以反例核對工作分派條件 | CASE-09, CASE-10, CASE-11, CASE-12, CASE-13, CASE-14, CASE-15, CASE-16 | BE-02, TASK-03 | TEST-02 |
| CLAIM-04, TERM-001, REQ-3, AC-02 | 子 Agent 已受派工作 → 主 Agent 等待必要結果、審閱並整合後再回覆 | 把未整合的子 Agent 結果當成最終交付 | standard · 提示內容斷言與多路任務完成流程 | CASE-10, CASE-15 | BE-02, TASK-03 | TEST-02 |
| CLAIM-05, TERM-001, TERM-002, REQ-1, AC-03 | Codex CLI 傳送 app-server activity event → 核實 child event 可見且沿用 Activity JSON 持久化／重播 | 丟棄已核實 child event、誤標未知 child event或保存完整子 Agent 對話 | standard · 事件 fixture、Store 回讀與工作台即時／歷史畫面 | CASE-17, CASE-18, CASE-19, CASE-20, CASE-34 | BE-03, TASK-04 | TEST-03, TEST-06 |
| CLAIM-06, TERM-001, TERM-002, REQ-1, AC-04 | 宣告某 Codex CLI 版本支援 V2 → 該版本接受實際設定組合且產生可解讀的 child event receipt，才列為支援；未知或拒絕的 key/payload 必須回報版本和原因，不得靜默降級。 | 在設定或事件不支援時靜默降級或宣稱成功 | standard · 版本化 CLI 相容性矩陣與 sanitized runtime evidence | CASE-21 | FE-01, BE-01, BE-03, TASK-01, TASK-02, TASK-04 | TEST-04, TEST-07, TEST-08 |
| CLAIM-07, TERM-002, REQ-4, AC-05 | 開發者在 Codex 偏好設定編輯子 Agent 上限欄位 → Blank removes the current-scope override; the browser numeric value must correspond to the visible input, normalize to a positive safe integer, and persist as a numeric TOML integer. Mismatched, fractional or unsafe values are rejected while preserving the prior setting. | 把 DOM 字串直接寫成 TOML 字串或在無效輸入時覆寫既有設定 | standard · 以 DesktopTests 的真實 WebView 表單檢查 valueAsNumber、configurationSave 與設定讀回 | CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33 | FE-01, BE-01, TASK-02 | TEST-05 |


### 原話逐段對照

| 來源 | 原文 | 對應需求、排除決議或待決問題 |
|---|---|---|
| SRC-1 · 1 · 輸入文字 L1 | 請幫我根據 Codex Multi-Agent V2 的官方最佳實踐來建立開發計畫書  | 授權範圍是建立開發計畫書，未授權產品實作。 |
| SRC-2 · 1 · 輸入文字 L2 | 在 SymphonyADE 中完善 Codex CLI Multi-Agent V2 支援  | REQ-1 |

### 規則、探索與決議

- RULE-01　TERM-001, TERM-002　在 SymphonyADE 中完善 Codex CLI Multi-Agent V2 支援 → 可選擇啟用 V2、設定子 Agent 上限並辨識子 Agent 活動（CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CLAIM-05, CLAIM-06）
- RULE-02　TERM-001, TERM-002　V2 維持 opt-in，完整開發模式預設關閉。 → multi_agent_v2=false（CLAIM-01）
- RULE-03　TERM-001　V2 開啟後只對獨立有界工作分派，避開相依／共享寫入並由主 Agent 整合。 → 只並行安全且有界的工作，主 Agent 整合子 Agent 結果（CLAIM-03, CLAIM-04）
- RULE-04　TERM-001, TERM-002　一般設定新增子 Agent 上限欄位；留白沿用 CLI 預設。 → 留白省略 override、正整數設定原值（CLAIM-02）
- RULE-05　TERM-002　一般設定新增子 Agent 上限欄位；留白沿用 CLI 預設。 → 空欄移除目前設定 scope 的 override；非空值經 UI numeric normalization 後才交給 integer TOML 設定（CLAIM-07）
- PROBE-01　default → CASE-01　對照 CASE-02
- PROBE-02　sharing → CASE-11　對照 CASE-10
- PROBE-03　max_length → CASE-03　對照 CASE-01
- PROBE-04　thread_filter → CASE-19　對照 CASE-20
- PROBE-05　missing → CASE-01　對照 CASE-02
- PROBE-06　null → CASE-01　對照 CASE-02
- PROBE-07　range → CASE-06　對照 CASE-03
- PROBE-08　ui_type_boundary → CASE-27　對照 CASE-23
- DEC-01　V2 維持 opt-in，完整開發模式預設關閉。 → CASE-01
- DEC-02　V2 開啟後只對獨立有界工作分派，避開相依／共享寫入並由主 Agent 整合。 → CASE-11
- DEC-03　一般設定新增子 Agent 上限欄位；留白沿用 CLI 預設。 → CASE-03

### 開工基準

- app · record　以同一工作區快照逐段查核 RunSettings、一般設定、CodexConfiguration、CodexSession、Activity/Store 與使用指南；本次不執行產品測試。　完整開發模式的 multi_agent_v2=false；UI 有 V2 開關、尚無子 Agent 上限欄位；adapter 尚無上限 key 對映；child-thread notification 先經主 thread filter；Activity JSON/SQLite history 可沿用。（未本機重跑，本次授權是建立計畫且沒有同版 Codex CLI V2 runtime receipt；此基準只記錄來源可見現況，CLI strict-config 與實際 child event 仍由 AC-04 閘門取得。）　版本 `26e7f5493287dff89b9bb2ff8496655c3cb6d09f4a689843c96ebb032edc2c6c`　[基準證據](<evidence/baseline-app.md>)

### BDD／TDD 情境

[結構化算例](scenarios.json) · [Gherkin](scenarios.feature)

| CASE | 需求／AC | 風險與情境 | 輸入 JSON | 預期 JSON／觀測 | 能辨認的錯誤 | 任務 | 產品檢查 |
|---|---|---|---|---|---|---|---|
| CASE-01 | REQ-1, REQ-2, REQ-4, AC-01, CLAIM-01, CLAIM-02 | Codex Multi-Agent V2 支援 ／ V2 預設意外開啟或留白寫成固定數字。 ／ 開發者開啟一般 Codex 執行環境設定。 ／ 使用完整開發範本並留白子 Agent 上限。 ／ multi_agent_v2=false，並無本層 concurrency key。 | [null,null] | ["valid",false,null,null] | MUT-01 | TASK-02 | TEST-01 |
| CASE-02 | REQ-1, REQ-2, AC-01, CLAIM-01 | Codex Multi-Agent V2 支援 ／ opt-in 勾選後被吞掉。 ／ 開發者開啟一般 Codex 執行環境設定。 ／ 啟用 V2 並留白上限。 ／ V2 設為 true，CLI 上限沿用預設。 | [true,null] | ["valid",true,null,null] | — | TASK-02 | TEST-01 |
| CASE-03 | REQ-1, REQ-4, AC-01, CLAIM-02 | Codex Multi-Agent V2 支援 ／ 正整數值未被保留。 ／ 開發者開啟一般 Codex 執行環境設定。 ／ 啟用 V2 並輸入 2。 ／ CLI 上限為 2；SymphonyADE 任務並行值不變。 | [true,2] | ["valid",true,2,null] | MUT-02 | TASK-02 | TEST-01 |
| CASE-04 | REQ-1, REQ-4, AC-01, CLAIM-02 | Codex Multi-Agent V2 支援 ／ 兩種並行限制被錯誤綁定。 ／ 開發者開啟一般 Codex 執行環境設定。 ／ V2 關閉但填入 CLI 子 Agent 上限 1。 ／ V2 保持關閉，子 Agent 上限獨立保留。 | [false,1] | ["valid",false,1,null] | MUT-02 | TASK-02 | TEST-01 |
| CASE-05 | REQ-1, REQ-4, AC-01, CLAIM-02 | Codex Multi-Agent V2 支援 ／ 零被序列化為有效上限。 ／ 開發者開啟一般 Codex 執行環境設定。 ／ 填入 0。 ／ 在執行前拒絕且不保存本次設定。 | [true,0] | ["reject",false,null,null] | MUT-03 | TASK-02 | TEST-01 |
| CASE-06 | REQ-1, REQ-4, AC-01, CLAIM-02 | Codex Multi-Agent V2 支援 ／ 負數被接受。 ／ 開發者開啟一般 Codex 執行環境設定。 ／ 填入 -1。 ／ 在執行前拒絕且不保存本次設定。 | [true,-1] | ["reject",false,null,null] | — | TASK-02 | TEST-01 |
| CASE-07 | REQ-1, REQ-4, AC-01, CLAIM-02 | Codex Multi-Agent V2 支援 ／ 文字數字被隱式轉換造成介面／TOML 差異。 ／ 開發者開啟一般 Codex 執行環境設定。 ／ 直接送入非整數型別。 ／ 拒絕輸入，無 TOML 寫入。 | [true,0.5] | ["reject",false,null,null] | — | TASK-02 | TEST-01 |
| CASE-08 | REQ-1, REQ-4, AC-01, CLAIM-02 | Codex Multi-Agent V2 支援 ／ 一般設定意外改變主任務併行數。 ／ 開發者開啟一般 Codex 執行環境設定。 ／ V2 關閉且 child limit 留白。 ／ V2 關閉、CLI 上限沿用預設、SymphonyADE 主任務並行設定完全不變。 | [false,null] | ["valid",false,null,null] | — | TASK-02 | TEST-01 |
| CASE-22 | REQ-1, REQ-4, AC-01, CLAIM-02 | Codex Multi-Agent V2 支援 ／ A TOML/domain string may be silently coerced even though the stored setting contract requires an integer. ／ 開發者開啟一般 Codex 執行環境設定。 ／ A string value "2" reaches settings parsing from TOML or a direct configuration caller. ／ Reject the value before CLI validation and do not persist this settings change. | [true,"2"] | ["reject",false,null,null] | MUT-04 | TASK-02 | TEST-01 |
| CASE-35 | REQ-1, REQ-2, AC-01, CLAIM-01 | Codex Multi-Agent V2 支援 ／ V2 may silently override an explicit agents.enabled=false setting or start without usable child-agent tools. ／ 開發者開啟一般 Codex 執行環境設定。 ／ Advanced TOML explicitly sets features.multi_agent_v2=true and agents.enabled=false. ／ Reject the incompatible configuration before CLI startup; agents.enabled remains false and child-agent tools are not automatically enabled. The product assertion separately compares the original Advanced TOML string before and after rejection and requires byte-for-byte equality. | [true,null,false] | ["reject",false,null,false] | MUT-18, MUT-19 | TASK-02 | TEST-01 |
| CASE-09 | REQ-3, AC-02, CLAIM-03 | Codex Multi-Agent V2 支援 ／ V2 關閉時意外主動派工。 ／ 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 ／ 工作適合平行但 V2 關閉且未明確要求。 ／ 主 Agent 自行完成。 | [false,true,true,false,false,false,false] | false | MUT-07 | TASK-03 | TEST-02 |
| CASE-10 | REQ-3, AC-02, CLAIM-03, CLAIM-04 | Codex Multi-Agent V2 支援 ／ 合格的獨立工作未被分派。 ／ 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 ／ V2 開啟，兩項獨立有界工作。 ／ 可分派子 Agent，主任務等待並整合結果。 | [true,true,true,false,false,false,false] | true | — | TASK-03 | TEST-02 |
| CASE-11 | REQ-3, AC-02, CLAIM-03 | Codex Multi-Agent V2 支援 ／ 共享寫入競爭及檔案覆蓋。 ／ 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 ／ 兩項工作會寫入同一共享檔案。 ／ 不分派，留給主 Agent 協調寫入。 | [true,true,true,true,false,false,false] | false | MUT-05 | TASK-03 | TEST-02 |
| CASE-12 | REQ-3, AC-02, CLAIM-03 | Codex Multi-Agent V2 支援 ／ 相依步驟被同時啟動。 ／ 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 ／ 後續工作需等待前項輸出。 ／ 按相依順序由主 Agent 處理。 | [true,true,true,false,true,false,false] | false | MUT-06 | TASK-03 | TEST-02 |
| CASE-13 | REQ-3, AC-02, CLAIM-03 | Codex Multi-Agent V2 支援 ／ 小型工作額外耗費 token 和協調時間。 ／ 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 ／ 工作很短且分派成本不成比例。 ／ 由主 Agent 直接完成。 | [true,true,true,false,false,true,false] | false | MUT-08 | TASK-03 | TEST-02 |
| CASE-14 | REQ-3, AC-02, CLAIM-03 | Codex Multi-Agent V2 支援 ／ 範圍不清的工作造成重疊探索。 ／ 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 ／ 子工作沒有清楚交付邊界。 ／ 不分派，先由主 Agent 澄清或拆界。 | [true,true,false,false,false,false,false] | false | — | TASK-03 | TEST-02 |
| CASE-15 | REQ-3, AC-02, CLAIM-03, CLAIM-04 | Codex Multi-Agent V2 支援 ／ V2 關閉時明確且安全的要求被忽略。 ／ 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 ／ 使用者明確要求對獨立唯讀工作分工但 V2 關閉。 ／ 保留原明確要求分工行為。 | [false,true,true,false,false,false,true] | true | — | TASK-03 | TEST-02 |
| CASE-16 | REQ-3, AC-02, CLAIM-03 | Codex Multi-Agent V2 支援 ／ 明確要求仍造成共享寫入競爭。 ／ 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 ／ 明確要求分工但子工作寫入同一檔案。 ／ 維持主 Agent 協調，不平行寫入。 | [false,true,true,true,false,false,true] | false | MUT-05 | TASK-03 | TEST-02 |
| CASE-17 | REQ-1, AC-03, CLAIM-05 | Codex Multi-Agent V2 支援 ／ child thread start event 被過濾。 ／ Codex app-server 傳入帶 threadId 的通知。 ／ 收到子 Agent 呼叫開始事件。 ／ 工作活動顯示子 Agent 呼叫正在執行。 | ["collabAgentToolCall",true] | ["agent","collabAgentToolCall"] | MUT-09 | TASK-04 | TEST-03 |
| CASE-18 | REQ-1, AC-03, CLAIM-05 | Codex Multi-Agent V2 支援 ／ 子 Agent 完成狀態無法追查。 ／ Codex app-server 傳入帶 threadId 的通知。 ／ 收到 subAgentActivity 完成事件。 ／ 工作活動顯示事件種類及完成狀態。 | ["subAgentActivity",true] | ["agent","subAgentActivity"] | MUT-09 | TASK-04 | TEST-03 |
| CASE-19 | REQ-1, AC-03, CLAIM-05 | Codex Multi-Agent V2 支援 ／ 任意 child event 被誤顯示成已知活動。 ／ Codex app-server 傳入帶 threadId 的通知。 ／ 收到未核實的 child-thread event type。 ／ 不把它冒充成受支援的子 Agent 活動。 | ["unknownChildEvent",true] | ["ignore"] | MUT-10 | TASK-04 | TEST-03 |
| CASE-20 | REQ-1, AC-03, CLAIM-05 | Codex Multi-Agent V2 支援 ／ 既有主任務活動遭破壞。 ／ Codex app-server 傳入帶 threadId 的通知。 ／ 收到主 thread 的一般 commandExecution。 ／ 沿用原本主任務活動處理。 | ["commandExecution",false] | ["primary","commandExecution"] | — | TASK-04 | TEST-03 |
| CASE-34 | REQ-1, AC-03, CLAIM-05 | Codex Multi-Agent V2 支援 ／ A child activity is persisted but omitted from the live workbench or differs after the history is reopened. ／ Codex app-server 傳入帶 threadId 的通知。 ／ Receive a verified subAgentActivity event for a child thread, then reopen the task history. ／ Show the same concise child-agent activity kind and status in the live stream and history replay. | ["subAgentActivity",true] | ["agent","subAgentActivity"] | MUT-09 | TASK-04 | TEST-06 |
| CASE-21 | REQ-1, AC-04, CLAIM-06 | Codex Multi-Agent V2 支援 ／ standard ／ 工作區安裝某一個宣告支援版本的 Codex CLI。 ／ 在宣告支援的 CLI 版本上檢查所有輸出的 multi-agent 設定（既有開關、V2 開關與子 Agent 上限），再觀測受控的獨立唯讀派工。 ／ 只有 strict-config 和實際子 Agent 生命週期事件都已證實的 CLI 版本才列為支援；若不支援，回報版本與拒絕原因且不可靜默降級。 | 人工 | 每個宣告支援的 CLI 版本，確認 strict-config 接受及實際 app-server 子 Agent event payload；保存版本、隔離設定結果、開始／完成 JSON 和 threadId 對應，並核對不支援版本會明確阻擋。 | — | TASK-01, TASK-02, TASK-04 | TEST-04, TEST-07, TEST-08 |
| CASE-23 | REQ-4, AC-05, CLAIM-07 | Codex Multi-Agent V2 支援 ／ The visible number text is passed through as a string instead of an integer. ／ The developer edits the child-agent limit in the visible Codex preferences form. ／ Enter 2 in the child-agent limit number control. ／ Save numeric integer 2 and read it back unchanged. | ["2",2] | ["valid",2] | MUT-11 | TASK-02 | TEST-05 |
| CASE-24 | REQ-4, AC-05, CLAIM-07 | Codex Multi-Agent V2 支援 ／ Blank input becomes zero or a fixed limit instead of inheriting the CLI default. ／ The developer edits the child-agent limit in the visible Codex preferences form. ／ Clear the child-agent limit field. ／ Remove this scope override and leave the CLI default in effect. | ["",null] | ["valid",null] | MUT-12 | TASK-02 | TEST-05 |
| CASE-25 | REQ-4, AC-05, CLAIM-07 | Codex Multi-Agent V2 支援 ／ Zero is stored as a usable limit. ／ The developer edits the child-agent limit in the visible Codex preferences form. ／ Enter 0 in the child-agent limit field. ／ Keep the entered text visible and do not save the settings. | ["0",0] | ["reject",null] | — | TASK-02 | TEST-05 |
| CASE-26 | REQ-4, AC-05, CLAIM-07 | Codex Multi-Agent V2 支援 ／ A negative child-agent limit is stored. ／ The developer edits the child-agent limit in the visible Codex preferences form. ／ Enter -1 in the child-agent limit field. ／ Keep the entered text visible and do not save the settings. | ["-1",-1] | ["reject",null] | — | TASK-02 | TEST-05 |
| CASE-27 | REQ-4, AC-05, CLAIM-07 | Codex Multi-Agent V2 支援 ／ A fractional UI number is rounded or truncated into a valid limit. ／ The developer edits the child-agent limit in the visible Codex preferences form. ／ Enter 0.5. The browser reports valueAsNumber as 0.5, which must not be truncated into an integer. ／ Keep the entered value visible and do not save the settings. | ["0.5",0.5] | ["reject",null] | MUT-13 | TASK-02 | TEST-05 |
| CASE-28 | REQ-4, AC-05, CLAIM-07 | Codex Multi-Agent V2 支援 ／ The smallest positive integer is rejected at the lower boundary. ／ The developer edits the child-agent limit in the visible Codex preferences form. ／ Enter 1 in the child-agent limit field. ／ Save numeric integer 1 and read it back unchanged. | ["1",1] | ["valid",1] | MUT-11 | TASK-02 | TEST-05 |
| CASE-29 | REQ-4, AC-05, CLAIM-07 | Codex Multi-Agent V2 支援 ／ A stale or incorrect parser result is saved even though it does not match the displayed numeric input. ／ The developer edits the child-agent limit in the visible Codex preferences form. ／ The form value is 2 but the normalized integer supplied to save is 1. ／ Reject the mismatched value and leave the existing setting unchanged. | ["2",1] | ["reject",null] | MUT-14 | TASK-02 | TEST-05 |
| CASE-30 | REQ-4, AC-05, CLAIM-07 | Codex Multi-Agent V2 支援 ／ The largest JavaScript safe integer is incorrectly rejected. ／ The developer edits the child-agent limit in the visible Codex preferences form. ／ Enter Number.MAX_SAFE_INTEGER in the child-agent limit field. ／ Save the exact integer value and read it back unchanged. | ["9007199254740991",9007199254740991] | ["valid",9007199254740991] | MUT-11 | TASK-02 | TEST-05 |
| CASE-31 | REQ-4, AC-05, CLAIM-07 | Codex Multi-Agent V2 支援 ／ A value beyond JavaScript safe-integer precision is rounded or stored inaccurately. ／ The developer edits the child-agent limit in the visible Codex preferences form. ／ Enter the first integer above Number.MAX_SAFE_INTEGER. ／ Keep the entered value visible and do not save the settings. | ["9007199254740992",9007199254740992] | ["reject",null] | MUT-14, MUT-15 | TASK-02 | TEST-05 |
| CASE-32 | REQ-4, AC-05, CLAIM-07 | Codex Multi-Agent V2 支援 ／ A browser-valid whole-number representation is rejected even though the normalized value is exactly 2. ／ The developer edits the child-agent limit in the visible Codex preferences form. ／ Enter 2.0 in the step-one child-agent limit control; valueAsNumber is 2. ／ Save numeric integer 2 and read it back unchanged. | ["2.0",2.0] | ["valid",2] | MUT-11, MUT-16 | TASK-02 | TEST-05 |
| CASE-33 | REQ-4, AC-05, CLAIM-07 | Codex Multi-Agent V2 支援 ／ IEEE-754 rounds a fractional DOM lexeme to 2, so parsed-number-only validation can silently accept the wrong value. ／ The developer edits the child-agent limit in the visible Codex preferences form. ／ Enter 2.0000000000000001; the browser reports valueAsNumber as 2.0 after numeric precision rounding. ／ Reject the exact text/value mismatch, preserve the previous setting, and do not save. | ["2.0000000000000001",2.0] | ["reject",null] | MUT-14, MUT-17 | TASK-02 | TEST-05 |
### 模型驗證與限制

規格工具回報 **VERIFIED**。產品驗收另依實際版本判定。

features.multi_agent_v2 未列於現行公開 Codex 設定參考。實作前須驗證每個支援 CLI 版本的 strict-config 與實際事件 payload；未支援時明確阻擋，不自動映射或靜默移除。若 V2=true 且進階 TOML 明確設定 agents.enabled=false，設定在啟動 CLI 前拒絕，不自動啟用子 Agent 工具。事件只保留必要名稱、類型和狀態，不保存子 Agent 完整對話。 AC-05 覆蓋前端數字欄位正規化；實際 CLI key/payload 仍只由 AC-04 的版本化 runtime 證據決定。

- ledger · reconcile · PASS　需求與驗收雙向連結完整
- FE-01 · contract · PASS　修改，核對 2 個欄位，src/SymphonyADE.Desktop/Web/preferences.js · normalizePositiveSafeInteger
- BE-01 · contract · PASS　修改，核對 2 個欄位，src/SymphonyADE.Agents.Codex/CodexConfiguration.cs · CodexSession
- BE-04 · contract · PASS　修改，核對 0 個欄位，src/SymphonyADE.Core/RunSettings.cs · RunSettings
- BE-02 · contract · PASS　修改，核對 0 個欄位，src/SymphonyADE.Infrastructure/WorkflowLoader.cs · Resolve
- BE-03 · contract · PASS　修改，核對 0 個欄位，src/SymphonyADE.Agents.Codex/CodexSession.cs · CodexSession
- DB-01 · contract · PASS　子 Agent 活動沿用現有 Activity kind/text 和 events.body JSON；此工作不新增或更改資料表、欄位、索引或 migration，活動寫入／重播屬於既有介面回歸。
- ARCH-CASES · architecture · PASS　35 個代表情境，涵蓋各驗收、功能及承諾
- ARCH-C1 · architecture · PASS　SymphonyADE Codex CLI 工作階段支援 與 2 個角色或外部系統
- ARCH-C2 · architecture · PASS　1 個應用程式或資料儲存
- ARCH-C3 · architecture · PASS　3 個元件、4 條關係、5 項開發設計
- AC-01 · z3 · PASS　blank_inherits_cli_default 前提可滿足，否定性質無解。positive_integer_is_written 前提可滿足，否定性質無解。zero_is_rejected 前提可滿足，否定性質無解。negative_is_rejected 前提可滿足，否定性質無解。default_v2_stays_off 前提可滿足，否定性質無解。v2_with_explicitly_disabled_agent_tools_is_rejected 前提可滿足，否定性質無解
- AC-02 · z3 · PASS　v2_enabled_safe_work_can_dispatch 前提可滿足，否定性質無解。v2_disabled_without_request_stays_single 前提可滿足，否定性質無解。shared_write_never_dispatches 前提可滿足，否定性質無解。dependent_work_never_dispatches 前提可滿足，否定性質無解。small_work_never_dispatches 前提可滿足，否定性質無解。unbounded_work_never_dispatches 前提可滿足，否定性質無解
- AC-03 · z3 · PASS　recognized_child_event_survives_filter 前提可滿足，否定性質無解。unknown_child_event_is_not_promoted 前提可滿足，否定性質無解。primary_event_keeps_existing_route 前提可滿足，否定性質無解
- AC-05 · z3 · PASS　blank_removes_scope_override 前提可滿足，否定性質無解。positive_ui_integer_is_written 前提可滿足，否定性質無解。zero_ui_value_is_rejected 前提可滿足，否定性質無解。negative_ui_value_is_rejected 前提可滿足，否定性質無解。fractional_or_unparseable_ui_value_is_rejected 前提可滿足，否定性質無解
- AC-01 · hypothesis · PASS　target 固定算例 10 組，性質測試 100 次
- AC-02 · hypothesis · PASS　target 固定算例 8 組，性質測試 100 次
- AC-03 · hypothesis · PASS　target 固定算例 5 組，性質測試 100 次
- AC-05 · hypothesis · PASS　target 固定算例 11 組，性質測試 100 次
- AC-01 · crosshair · PASS　settings L9 Confirmed over all paths.
- AC-02 · crosshair · PASS　delegation L31 Confirmed over all paths.
- AC-03 · crosshair · PASS　event_route L38 Confirmed over all paths.
- AC-05 · crosshair · PASS　ui_limit L71 Confirmed over all paths.
- MUT-01 · mutation · PASS　V2 未 opt-in 即開啟。，辨認案例 CASE-01
- MUT-02 · mutation · PASS　拒絕合法正整數上限。，辨認案例 CASE-03, CASE-04
- MUT-03 · mutation · PASS　將 0 當成留白。，辨認案例 CASE-05
- MUT-04 · mutation · PASS　將字串數字靜默轉型。，辨認案例 CASE-22
- MUT-18 · mutation · PASS　V2 proceeds with agents.enabled=false instead of rejecting the incompatible settings.，辨認案例 CASE-35
- MUT-19 · mutation · PASS　The settings are rejected after changing the modeled agents.enabled value from false to true.，辨認案例 CASE-35
- MUT-05 · mutation · PASS　共享檔案仍被多個子 Agent 同時修改。，辨認案例 CASE-11, CASE-16
- MUT-06 · mutation · PASS　相依工作被並行分派。，辨認案例 CASE-12
- MUT-07 · mutation · PASS　V2 關閉時主動分工。，辨認案例 CASE-09
- MUT-08 · mutation · PASS　短工作承受不必要派工成本。，辨認案例 CASE-13
- MUT-09 · mutation · PASS　child thread event 在 route 前被丟棄。，辨認案例 CASE-17, CASE-18, CASE-34
- MUT-10 · mutation · PASS　未知事件被冒充為子 Agent 活動。，辨認案例 CASE-19
- MUT-11 · mutation · PASS　Reject the valid integer typed into the visible number control.，辨認案例 CASE-23, CASE-28, CASE-30, CASE-32
- MUT-12 · mutation · PASS　Turn a blank UI value into a fixed child-agent limit.，辨認案例 CASE-24
- MUT-13 · mutation · PASS　Silently truncate a fractional UI number into an integer.，辨認案例 CASE-27
- MUT-14 · mutation · PASS　Persist a normalized integer that does not match the visible input text.，辨認案例 CASE-29, CASE-31, CASE-33
- MUT-15 · mutation · PASS　Accept a value beyond JavaScript safe-integer precision.，辨認案例 CASE-31
- MUT-16 · mutation · PASS　Reject a browser-valid whole-number decimal representation such as 2.0.，辨認案例 CASE-32
- MUT-17 · mutation · PASS　Trust a rounded valueAsNumber and accept a high-precision fractional input as integer 2.，辨認案例 CASE-33
- AC-04 · manual · PASS　Codex implementation agent · 2026-12-25　CLI 0.179.0 接受 multi_agent=false、V2=true、上限 2，唯讀回合完成並出現三個 child thread；CLI 0.136.0 在 strict-config 階段拒絕啟動參數。（verification/evidence/CASE-21.md）
- semantics · semantics · PASS　核對 5 條規則，8 組固定探索

[完整紀錄](verification/results.json) · [反例](verification/counterexamples.json) · [需求與驗收帳](verification/ledger.json)

重跑規格驗證時，在專案根目錄執行下列指令。

~~~sh
python -I -B .agents/skills/harness/scripts/bootstrap.py --timeout 90 .harness/specs/codex-multi-agent-v2
~~~


### 計畫審查與交接

本版審查　PASS

[Independent plan reviewer 的審查紀錄](reviews/414d4a1d180db1acbbfbd3400cbedf725b8730b5b3fed710287498ec03b95bbf.json)　independent　PASS：126 項完整 coverage 已核對。TECH-008/BE-04 現在把 RunSettings.cs 對應到 CMP-01；Advanced TOML 正整數可高於 JavaScript MAX_SAFE_INTEGER，而這個值已納入 TEST-01 的正整數案例和明確觀察。V2 runtime 支援範圍仍限定為已有事件 receipt 的 CLI 0.179.0。
- 從原話推導　我從原始請求和已核定 Q-01/02/03 推導預期：V2 opt-in、只建議對獨立有界工作派工且由主 Agent 整合、CLI 子 Agent thread 上限與 SymphonyADE 任務併行分離。接著逐項檢查 126 個 checklist IDs、三層契約、任務依賴、代表案例、模型/變異證據、TEST-01..08 與 C1-C3。新增 TECH-008 的 RunSettings 名稱已核定，BE-04 的 repo/path/symbol 對應實際 RunSettings.cs，CMP-01 列有 FE-01/BE-01/BE-04。前版疑點已解除：BE-04 只拒絕非正 TOML 整數/衝突設定；TEST-01 的 positive-integer assertion 在 CASE-03 的具名測試內精確讀回 9007199254740992，超過 JS MAX_SAFE_INTEGER，且測試 method/threshold/assertion 都說明此邊界。
- 反例查核　我特別對照了兩種整數界線：WebView raw DOM lexeme 必須與 valueAsNumber 精確一致且不得超過 MAX_SAFE_INTEGER；進階 TOML/domain 不套用瀏覽器精度上限，並以大於該值的正整數讀回作測試。CASE-35 分開驗證 agents.enabled=false 語意值和 Advanced TOML 原字串不被改寫。TEST-02 的 `var observed = new[]` 斷言與 prompt runtime channel 一致；TEST-03 的 filter 是 CodexCompatibilityTests|EngineTests，不含 SettingsTests runtime writer，並映射 child routing 和 Activity persistence。C1/C2/C3 分別描述 SymphonyADE/角色、單一桌面容器與 4 條關係/5 項設計；BE-04 納入 CMP-01，DB-01 仍沿用 Activity JSON，未宣稱 schema migration。AC-04 只把有 strict-config 與 child lifecycle receipt 的 0.179.0 列為已支援。
- 審查限制　這是只讀計畫審查。我沒有執行產品測試、Codex CLI、bootstrap 或 workflow review-plan；我檢查的是本版 artifacts 及留存的模型/測試/CASE-21 證據。未對沒有 receipt 的 CLI 版本推定相容。

取得實作指示後，按任務順序開發，保留測試及差異，逐項驗證同一候選版本。所有必要檢查及實作審查通過後才能驗收。

[統一領域語言](GLOSSARY.md) · [上下文](context.md) · [計畫資料](plan.json) · [工作紀錄](progress.jsonl)
