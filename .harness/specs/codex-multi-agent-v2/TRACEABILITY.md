<!-- harness-v6 ca414c8c3b0eaedf6198680752a557b52a52d09aa627ecd4f8a1c7c196e6ff55 -->
# codex-multi-agent-v2｜雙向一致性報告

**COMPLETE** · retrospective　此份快照只適用於下列版本。即時結果請執行 trace。

計畫版本 673b58ac5f7084881fc531e0c3a538980b33490291827835e124a44ddfafddec

產品版本 66c7ee34f517c08fc1daed29a8bcaa2178f2473b5eb54f1b19bae59bd2544c50

[開發計畫](PLAN.md) · [驗收情境](scenarios.json)

- [計畫審查](reviews/414d4a1d180db1acbbfbd3400cbedf725b8730b5b3fed710287498ec03b95bbf.json)　independent PASS　
- [實作審查](reviews/ebb8beb887442ec3dffda840f27614a1fbb3eb4868b959986ef0ec74be0a81b3.json)　independent PASS　

| 項目 | 完成 | 必要 |
|---|---:|---:|
| 原話審查 | 2 | 2 |
| 實作審查 | 7 | 7 |
| 差異反查 | 42 | 42 |
| 承諾實證 | 7 | 7 |
| 產品反例 | 1 | 1 |
| 代表情境與 C1～C3 | 4 | 4 |
| C4 元件與直接相依 | 7 | 7 |
| 執行期觀測 | 3 | 3 |
| 詞彙核定 | 12 | 12 |
| 決議回歸 | 3 | 3 |

## 待處理事項

無未結項目

## C4 程式碼與實測對照

箭頭標示已核對的入口或直接相依。靜態關係的測試證明可觀察的行為，動態關係另附執行期依據。

### CMP-01　執行環境設定

~~~mermaid
flowchart LR
  n0["SymphonyADE 開發者"]
  n1["Codex CLI app-server"]
  subgraph scope["執行環境設定"]
    n2["FE-01 · normalizePositiveSafeInteger"]
    n3["BE-01 · CodexSession"]
    n4["BE-04 · RunSettings"]
  end
  n0 -->|"LINK-01"| n2
  n3 -->|"LINK-02"| n1
~~~

**FE-01 · normalizePositiveSafeInteger**　app/src/SymphonyADE.Desktop/Web/preferences.js L7

preferences.js 正規化 helper 先按 raw DOM 字串解析整數/指數文字，再以 BigInt 精確縮放，限制 1..MAX_SAFE_INTEGER 並要求轉成 Number 後與 valueAsNumber 完全相等；flush 在 configurationSave 前執行，空白清除此 scope override。WebView TEST-05 覆蓋 numeric TOML readback 與拒絕保存。

承諾　CLAIM-01、CLAIM-02、CLAIM-06、CLAIM-07
差異　CHANGE-ad90864607e5c6894be69937、CHANGE-68be3c9da437738c87a32998、CHANGE-67b712ce6b5b20ce572ea7c4、CHANGE-13045d37338f1e06df6266ad、CHANGE-6bfbe181e6c9a7e8764992f6、CHANGE-c6642de269e453948001068b、CHANGE-476e92421a257fc31399523f、CHANGE-0ac0e6ece568018dce354af6

**BE-01 · CodexSession**　app/src/SymphonyADE.Agents.Codex/CodexConfiguration.cs L10

CodexConfiguration.cs strict-startup validation checks CLI requirements and the exact V2 0.179.0 allowlist, then returns safe version/field diagnostics on refusal. CodexSession.Start calls ValidateMultiAgentSettingsForRun before Connect; TEST-08 and CASE-21 cover the accepted and refused configurations.

承諾　CLAIM-01、CLAIM-02、CLAIM-06、CLAIM-07
差異　CHANGE-eb1cacc91cb170d8b8b4e570、CHANGE-ee406bbbf0933cbcbf189740、CHANGE-3d4c0f55034238aa789dbbd0、CHANGE-01cb2d8c6dbfbcce8151a591、CHANGE-249c976ca956ac26281ccc98、CHANGE-67d22ab3b9d9b6496b83262d

**BE-04 · RunSettings**　app/src/SymphonyADE.Core/RunSettings.cs L14

RunSettings.Effective merges the existing TOML scopes and rejects V2=true with explicit agents.enabled=false before CLI startup. It accepts positive TOML integers supported by the CLI, including values above JavaScript MAX_SAFE_INTEGER; the browser-only safe-number bound remains in FE-01. TEST-01 reads back 9007199254740992 exactly and checks the conflict rejection.

承諾　CLAIM-01、CLAIM-02
差異　CHANGE-ba5d56aabcdd1418cac746cf

| 關係 | 入口或呼叫位置 | 審查判斷 | 案例與依據 | 實測收據 |
| --- | --- | --- | --- | --- |
| LINK-01 | FE-01 L7 | 設定輸入透過此 helper 轉成 numeric save；同版 WebView receipt 覆蓋 numeric TOML readback。 | CLAIM-07 · CASE-23 · 原始碼審查與具名測試 | [TEST-05](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) · SymphonyADE.Tests.DesktopTests.SubAgentLimitInputConvertsToInteger |
| LINK-02 | BE-01 L42 | BE-01 將作用域設定以 strict-config 傳給 app-server 並在 Connect 前重驗；CASE-21 receipt 核對支援/拒絕版本。 | CLAIM-06 · CASE-21 · 原始碼審查與具名測試 | [TEST-08](evidence/0133aa43752b524c64928c8b6c1dc1d116e6a6f72a5e4e8303f0ba8431e1e097.json) · SymphonyADE.Tests.CodexTests.InstalledCliValidatesPresetsAndV2OverridesAndRejectsUnknownOptions |

### CMP-02　工作提示組成器

~~~mermaid
flowchart LR
  n0["Codex CLI app-server"]
  subgraph scope["工作提示組成器"]
    n1["BE-02 · Resolve"]
  end
  n1 -->|"LINK-03"| n0
~~~

**BE-02 · Resolve**　app/src/SymphonyADE.Infrastructure/WorkflowLoader.cs L40

WorkflowLoader.Resolve 依 effective features.multi_agent_v2 選擇主 Agent prompt，關閉時保留明確要求才派工；開啟時提示只分派獨立有界工作並等待、審閱、整合。

承諾　CLAIM-03、CLAIM-04
差異　CHANGE-1ce17d7c04028120c348333b、CHANGE-146e79fa38e6c61834f0fb9b

| 關係 | 入口或呼叫位置 | 審查判斷 | 案例與依據 | 實測收據 |
| --- | --- | --- | --- | --- |
| LINK-03 | BE-02 L103 | Resolve 的 V2 條件決定對外 turn/start prompt；同版 runtime channel 確認提示實際生成。 | CLAIM-03 · CASE-10 · 執行期觀測 · v2_delegation_prompt_present | [TEST-02](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) · SymphonyADE.Tests.SettingsTests.MultiAgentV2PromptsIndependentBoundedDelegation |

### CMP-04　Codex 活動接收器與工作台

~~~mermaid
flowchart LR
  n0["Codex CLI app-server"]
  subgraph scope["Codex 活動接收器與工作台"]
    n1["BE-03 · CodexSession"]
  end
  n0 -->|"LINK-04"| n1
~~~

**BE-03 · CodexSession**　app/src/SymphonyADE.Agents.Codex/CodexSession.cs L9

CodexSession.ReadAgentActivity 對核實的 collabAgentToolCall/subAgentActivity 採白名單短標籤，TryRouteChildActivity 先於 primary filter 接收 child thread，之後走既有 Engine/Activity JSON/歷史 UI。未知欄位安全遮蔽，完整 prompt/path 不寫入 Activity。

承諾　CLAIM-05、CLAIM-06
差異　CHANGE-b9b62fea7e4a3ba1f2cddddf、CHANGE-b36c42fc2d3ff25e6a7826d4、CHANGE-9dff5fb61dd77ddf585ef37f、CHANGE-64d8ecdbcc170225f07514be、CHANGE-29f88f540ed035c04a1be4db、CHANGE-83b1cee69f02102b6f505aac

| 關係 | 入口或呼叫位置 | 審查判斷 | 案例與依據 | 實測收據 |
| --- | --- | --- | --- | --- |
| LINK-04 | BE-03 L277 | 收到 app-server event 時先依 threadId 路由 child activity；同版 runtime receipt 確認 child event 穿過 primary filter。 | CLAIM-05 · CASE-19 · 執行期觀測 · child_activity_routed | [TEST-03](evidence/32fdb0e13c14bb706e6aad9b8ab31d50f43d51bf5513218a6f53a55d5470822b.json) · SymphonyADE.Tests.CodexCompatibilityTests.V2ChildThreadEventsSurvivePrimaryThreadFilter |


## 使用者功能地圖

| 功能與 CASE | 前提與使用者操作 | 預期結果 | 本版觀測 | 檢查收據 | 需求與承諾 |
|---|---|---|---|---|---|
| Codex Multi-Agent V2 支援 · CASE-01 | 開發者開啟一般 Codex 執行環境設定。 → 使用完整開發範本並留白子 Agent 上限。 | multi_agent_v2=false，並無本層 concurrency key。 | 具名測試通過 1/1，未指定讀值 | [TEST-01 PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) | REQ-1、REQ-2、REQ-4、AC-01、CLAIM-01、CLAIM-02 |
| Codex Multi-Agent V2 支援 · CASE-02 | 開發者開啟一般 Codex 執行環境設定。 → 啟用 V2 並留白上限。 | V2 設為 true，CLI 上限沿用預設。 | 具名測試通過 2/2，未指定讀值 | [TEST-01 PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) | REQ-1、REQ-2、AC-01、CLAIM-01 |
| Codex Multi-Agent V2 支援 · CASE-03 | 開發者開啟一般 Codex 執行環境設定。 → 啟用 V2 並輸入 2。 | CLI 上限為 2；SymphonyADE 任務並行值不變。 | 具名測試通過 1/1，未指定讀值 | [TEST-01 PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) | REQ-1、REQ-4、AC-01、CLAIM-02 |
| Codex Multi-Agent V2 支援 · CASE-04 | 開發者開啟一般 Codex 執行環境設定。 → V2 關閉但填入 CLI 子 Agent 上限 1。 | V2 保持關閉，子 Agent 上限獨立保留。 | 具名測試通過 1/1，未指定讀值 | [TEST-01 PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) | REQ-1、REQ-4、AC-01、CLAIM-02 |
| Codex Multi-Agent V2 支援 · CASE-05 | 開發者開啟一般 Codex 執行環境設定。 → 填入 0。 | 在執行前拒絕且不保存本次設定。 | 具名測試通過 1/1，未指定讀值 | [TEST-01 PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) | REQ-1、REQ-4、AC-01、CLAIM-02 |
| Codex Multi-Agent V2 支援 · CASE-06 | 開發者開啟一般 Codex 執行環境設定。 → 填入 -1。 | 在執行前拒絕且不保存本次設定。 | 具名測試通過 1/1，未指定讀值 | [TEST-01 PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) | REQ-1、REQ-4、AC-01、CLAIM-02 |
| Codex Multi-Agent V2 支援 · CASE-07 | 開發者開啟一般 Codex 執行環境設定。 → 直接送入非整數型別。 | 拒絕輸入，無 TOML 寫入。 | 具名測試通過 1/1，未指定讀值 | [TEST-01 PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) | REQ-1、REQ-4、AC-01、CLAIM-02 |
| Codex Multi-Agent V2 支援 · CASE-08 | 開發者開啟一般 Codex 執行環境設定。 → V2 關閉且 child limit 留白。 | V2 關閉、CLI 上限沿用預設、SymphonyADE 主任務並行設定完全不變。 | 具名測試通過 1/1，未指定讀值 | [TEST-01 PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) | REQ-1、REQ-4、AC-01、CLAIM-02 |
| Codex Multi-Agent V2 支援 · CASE-22 | 開發者開啟一般 Codex 執行環境設定。 → A string value "2" reaches settings parsing from TOML or a direct configuration caller. | Reject the value before CLI validation and do not persist this settings change. | 具名測試通過 1/1，未指定讀值 | [TEST-01 PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) | REQ-1、REQ-4、AC-01、CLAIM-02 |
| Codex Multi-Agent V2 支援 · CASE-35 | 開發者開啟一般 Codex 執行環境設定。 → Advanced TOML explicitly sets features.multi_agent_v2=true and agents.enabled=false. | Reject the incompatible configuration before CLI startup; agents.enabled remains false and child-agent tools are not automatically enabled. The product assertion separately compares the original Advanced TOML string before and after rejection and requires byte-for-byte equality. | 具名測試通過 1/1，未指定讀值 | [TEST-01 PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) | REQ-1、REQ-2、AC-01、CLAIM-01 |
| Codex Multi-Agent V2 支援 · CASE-09 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 → 工作適合平行但 V2 關閉且未明確要求。 | 主 Agent 自行完成。 | 具名測試通過 1/1，未指定讀值 | [TEST-02 PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) | REQ-3、AC-02、CLAIM-03 |
| Codex Multi-Agent V2 支援 · CASE-10 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 → V2 開啟，兩項獨立有界工作。 | 可分派子 Agent，主任務等待並整合結果。 | 具名測試通過 1/1、TEST-02 v2_delegation_prompt_present True PASS | [TEST-02 PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) | REQ-3、AC-02、CLAIM-03、CLAIM-04 |
| Codex Multi-Agent V2 支援 · CASE-11 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 → 兩項工作會寫入同一共享檔案。 | 不分派，留給主 Agent 協調寫入。 | 具名測試通過 1/1，未指定讀值 | [TEST-02 PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) | REQ-3、AC-02、CLAIM-03 |
| Codex Multi-Agent V2 支援 · CASE-12 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 → 後續工作需等待前項輸出。 | 按相依順序由主 Agent 處理。 | 具名測試通過 1/1，未指定讀值 | [TEST-02 PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) | REQ-3、AC-02、CLAIM-03 |
| Codex Multi-Agent V2 支援 · CASE-13 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 → 工作很短且分派成本不成比例。 | 由主 Agent 直接完成。 | 具名測試通過 1/1，未指定讀值 | [TEST-02 PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) | REQ-3、AC-02、CLAIM-03 |
| Codex Multi-Agent V2 支援 · CASE-14 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 → 子工作沒有清楚交付邊界。 | 不分派，先由主 Agent 澄清或拆界。 | 具名測試通過 1/1，未指定讀值 | [TEST-02 PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) | REQ-3、AC-02、CLAIM-03 |
| Codex Multi-Agent V2 支援 · CASE-15 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 → 使用者明確要求對獨立唯讀工作分工但 V2 關閉。 | 保留原明確要求分工行為。 | 具名測試通過 1/1，未指定讀值 | [TEST-02 PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) | REQ-3、AC-02、CLAIM-03、CLAIM-04 |
| Codex Multi-Agent V2 支援 · CASE-16 | 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。 → 明確要求分工但子工作寫入同一檔案。 | 維持主 Agent 協調，不平行寫入。 | 具名測試通過 1/1，未指定讀值 | [TEST-02 PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) | REQ-3、AC-02、CLAIM-03 |
| Codex Multi-Agent V2 支援 · CASE-17 | Codex app-server 傳入帶 threadId 的通知。 → 收到子 Agent 呼叫開始事件。 | 工作活動顯示子 Agent 呼叫正在執行。 | 具名測試通過 1/1，未指定讀值 | [TEST-03 PASS](evidence/32fdb0e13c14bb706e6aad9b8ab31d50f43d51bf5513218a6f53a55d5470822b.json) | REQ-1、AC-03、CLAIM-05 |
| Codex Multi-Agent V2 支援 · CASE-18 | Codex app-server 傳入帶 threadId 的通知。 → 收到 subAgentActivity 完成事件。 | 工作活動顯示事件種類及完成狀態。 | 具名測試通過 2/2，未指定讀值 | [TEST-03 PASS](evidence/32fdb0e13c14bb706e6aad9b8ab31d50f43d51bf5513218a6f53a55d5470822b.json) | REQ-1、AC-03、CLAIM-05 |
| Codex Multi-Agent V2 支援 · CASE-19 | Codex app-server 傳入帶 threadId 的通知。 → 收到未核實的 child-thread event type。 | 不把它冒充成受支援的子 Agent 活動。 | 具名測試通過 1/1、TEST-03 child_activity_routed True PASS | [TEST-03 PASS](evidence/32fdb0e13c14bb706e6aad9b8ab31d50f43d51bf5513218a6f53a55d5470822b.json) | REQ-1、AC-03、CLAIM-05 |
| Codex Multi-Agent V2 支援 · CASE-20 | Codex app-server 傳入帶 threadId 的通知。 → 收到主 thread 的一般 commandExecution。 | 沿用原本主任務活動處理。 | 具名測試通過 1/1，未指定讀值 | [TEST-03 PASS](evidence/32fdb0e13c14bb706e6aad9b8ab31d50f43d51bf5513218a6f53a55d5470822b.json) | REQ-1、AC-03、CLAIM-05 |
| Codex Multi-Agent V2 支援 · CASE-34 | Codex app-server 傳入帶 threadId 的通知。 → Receive a verified subAgentActivity event for a child thread, then reopen the task history. | Show the same concise child-agent activity kind and status in the live stream and history replay. | 具名測試通過 1/1，未指定讀值 | [TEST-06 PASS](evidence/54c74252ca1731fa050d5c1522d74539032b34747ee33dee0d6d7d4f52358770.json) | REQ-1、AC-03、CLAIM-05 |
| Codex Multi-Agent V2 支援 · CASE-21 | 工作區安裝某一個宣告支援版本的 Codex CLI。 → 在宣告支援的 CLI 版本上檢查所有輸出的 multi-agent 設定（既有開關、V2 開關與子 Agent 上限），再觀測受控的獨立唯讀派工。 | 只有 strict-config 和實際子 Agent 生命週期事件都已證實的 CLI 版本才列為支援；若不支援，回報版本與拒絕原因且不可靜默降級。 | 具名測試通過 2/2、TEST-04 CLAIM-06 CLI 0.179.0 accepted the strict V2 and concurrency configuration and completed an ephemeral read-only app-server turn with two distinct child threads and subAgentActivity/collabAgentToolCall lifecycle events. CLI 0.136.0 exited before any turn because it rejected the required --print-startup-config argument. IDs, paths, and prompt content were excluded. PASS | [TEST-04 PASS](evidence/f7fe8dfca230f0a0b7aadf743a9075f939973b87b948c894bb68d02e30edd934.json) [原件](verification/evidence/CASE-21.md)、[TEST-07 PASS](evidence/75fcec7cc1bea527321f0c7e2432bf0fad1e2a79b5c7affd956933044b6abc2a.json)、[TEST-08 PASS](evidence/0133aa43752b524c64928c8b6c1dc1d116e6a6f72a5e4e8303f0ba8431e1e097.json) | REQ-1、AC-04、CLAIM-06 |
| Codex Multi-Agent V2 支援 · CASE-23 | The developer edits the child-agent limit in the visible Codex preferences form. → Enter 2 in the child-agent limit number control. | Save numeric integer 2 and read it back unchanged. | 具名測試通過 1/1，未指定讀值 | [TEST-05 PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) | REQ-4、AC-05、CLAIM-07 |
| Codex Multi-Agent V2 支援 · CASE-24 | The developer edits the child-agent limit in the visible Codex preferences form. → Clear the child-agent limit field. | Remove this scope override and leave the CLI default in effect. | 具名測試通過 1/1，未指定讀值 | [TEST-05 PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) | REQ-4、AC-05、CLAIM-07 |
| Codex Multi-Agent V2 支援 · CASE-25 | The developer edits the child-agent limit in the visible Codex preferences form. → Enter 0 in the child-agent limit field. | Keep the entered text visible and do not save the settings. | 具名測試通過 1/1，未指定讀值 | [TEST-05 PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) | REQ-4、AC-05、CLAIM-07 |
| Codex Multi-Agent V2 支援 · CASE-26 | The developer edits the child-agent limit in the visible Codex preferences form. → Enter -1 in the child-agent limit field. | Keep the entered text visible and do not save the settings. | 具名測試通過 1/1，未指定讀值 | [TEST-05 PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) | REQ-4、AC-05、CLAIM-07 |
| Codex Multi-Agent V2 支援 · CASE-27 | The developer edits the child-agent limit in the visible Codex preferences form. → Enter 0.5. The browser reports valueAsNumber as 0.5, which must not be truncated into an integer. | Keep the entered value visible and do not save the settings. | 具名測試通過 1/1，未指定讀值 | [TEST-05 PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) | REQ-4、AC-05、CLAIM-07 |
| Codex Multi-Agent V2 支援 · CASE-28 | The developer edits the child-agent limit in the visible Codex preferences form. → Enter 1 in the child-agent limit field. | Save numeric integer 1 and read it back unchanged. | 具名測試通過 1/1，未指定讀值 | [TEST-05 PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) | REQ-4、AC-05、CLAIM-07 |
| Codex Multi-Agent V2 支援 · CASE-29 | The developer edits the child-agent limit in the visible Codex preferences form. → The form value is 2 but the normalized integer supplied to save is 1. | Reject the mismatched value and leave the existing setting unchanged. | 具名測試通過 1/1，未指定讀值 | [TEST-05 PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) | REQ-4、AC-05、CLAIM-07 |
| Codex Multi-Agent V2 支援 · CASE-30 | The developer edits the child-agent limit in the visible Codex preferences form. → Enter Number.MAX_SAFE_INTEGER in the child-agent limit field. | Save the exact integer value and read it back unchanged. | 具名測試通過 1/1，未指定讀值 | [TEST-05 PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) | REQ-4、AC-05、CLAIM-07 |
| Codex Multi-Agent V2 支援 · CASE-31 | The developer edits the child-agent limit in the visible Codex preferences form. → Enter the first integer above Number.MAX_SAFE_INTEGER. | Keep the entered value visible and do not save the settings. | 具名測試通過 1/1，未指定讀值 | [TEST-05 PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) | REQ-4、AC-05、CLAIM-07 |
| Codex Multi-Agent V2 支援 · CASE-32 | The developer edits the child-agent limit in the visible Codex preferences form. → Enter 2.0 in the step-one child-agent limit control; valueAsNumber is 2. | Save numeric integer 2 and read it back unchanged. | 具名測試通過 1/1，未指定讀值 | [TEST-05 PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) | REQ-4、AC-05、CLAIM-07 |
| Codex Multi-Agent V2 支援 · CASE-33 | The developer edits the child-agent limit in the visible Codex preferences form. → Enter 2.0000000000000001; the browser reports valueAsNumber as 2.0 after numeric precision rounding. | Reject the exact text/value mismatch, preserve the previous setting, and do not save. | 具名測試通過 1/1，未指定讀值 | [TEST-05 PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) | REQ-4、AC-05、CLAIM-07 |

## 靜態檢查

掃描 11 個檔案，結果 PASS。

## 統一領域語言

[工作詞彙表](GLOSSARY.md)

- TERM-001　Codex CLI Multi-Agent V2 → CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CLAIM-05, CLAIM-06
- ALIAS-001　Multi-Agent v2 → CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CLAIM-05, CLAIM-06
- ALIAS-002　Codex Multi-Agent V2 → CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CLAIM-05, CLAIM-06
- TERM-002　子 Agent 並行上限 → CLAIM-01, CLAIM-02, CLAIM-05, CLAIM-06, CLAIM-07
- TECH-001　features.multi_agent_v2 → CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CLAIM-05, CLAIM-06
- TECH-002　agents.max_concurrent_threads_per_session → CLAIM-01, CLAIM-02, CLAIM-05, CLAIM-06, CLAIM-07
- TECH-003　Multi-Agent v2 → CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CLAIM-05, CLAIM-06
- TECH-004　子 Agent 並行上限 → CLAIM-01, CLAIM-02, CLAIM-05, CLAIM-06, CLAIM-07
- TECH-005　CodexSession → CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CLAIM-05, CLAIM-06
- TECH-006　Resolve → CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CLAIM-05, CLAIM-06
- TECH-007　normalizePositiveSafeInteger → CLAIM-01, CLAIM-02, CLAIM-05, CLAIM-06, CLAIM-07
- TECH-008　RunSettings → CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CLAIM-05, CLAIM-06

## 語意規則與探索

- RULE-01 · SRC-2　在 SymphonyADE 中完善 Codex CLI Multi-Agent V2 支援 → CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CLAIM-05, CLAIM-06
- RULE-02 · DEC-01　V2 維持 opt-in，完整開發模式預設關閉。 → CLAIM-01
- RULE-03 · DEC-02　V2 開啟後只對獨立有界工作分派，避開相依／共享寫入並由主 Agent 整合。 → CLAIM-03, CLAIM-04
- RULE-04 · DEC-03　一般設定新增子 Agent 上限欄位；留白沿用 CLI 預設。 → CLAIM-02
- RULE-05 · DEC-03　一般設定新增子 Agent 上限欄位；留白沿用 CLI 預設。 → CLAIM-07
- PROBE-01 · default → CASE-01
- PROBE-02 · sharing → CASE-11
- PROBE-03 · max_length → CASE-03
- PROBE-04 · thread_filter → CASE-19
- PROBE-05 · missing → CASE-01
- PROBE-06 · null → CASE-01
- PROBE-07 · range → CASE-06
- PROBE-08 · ui_type_boundary → CASE-27

## 決議與回歸案例

- DEC-01 · Q-01　V2 維持 opt-in，完整開發模式預設關閉。 → CASE-01 PASS
- DEC-02 · Q-02　V2 開啟後只對獨立有界工作分派，避開相依／共享寫入並由主 Agent 整合。 → CASE-11 PASS
- DEC-03 · Q-03　一般設定新增子 Agent 上限欄位；留白沿用 CLI 預設。 → CASE-03 PASS

## CLAIM-01　multi_agent_v2 預設 false 且只有明確啟用才設 true；若明確 agents.enabled=false 與 V2=true 衝突，啟動 CLI 前拒絕且不改寫使用者設定

載入或編輯完整開發模式設定。禁止 範本預設啟用 V2，或靜默啟用明確停用的 agents.enabled。

風險 standard　驗法 讀回設定 TOML 與一般設定控制項

SRC-2 → REQ-1, REQ-2 → AC-01 → FE-01, BE-01, BE-04 → TASK-02

對應差異　CHANGE-eb1cacc91cb170d8b8b4e570, CHANGE-ee406bbbf0933cbcbf189740, CHANGE-3d4c0f55034238aa789dbbd0, CHANGE-01cb2d8c6dbfbcce8151a591, CHANGE-249c976ca956ac26281ccc98, CHANGE-67d22ab3b9d9b6496b83262d, CHANGE-ba5d56aabcdd1418cac746cf, CHANGE-ad90864607e5c6894be69937, CHANGE-68be3c9da437738c87a32998, CHANGE-67b712ce6b5b20ce572ea7c4, CHANGE-13045d37338f1e06df6266ad, CHANGE-6bfbe181e6c9a7e8764992f6, CHANGE-c6642de269e453948001068b, CHANGE-476e92421a257fc31399523f, CHANGE-0ac0e6ece568018dce354af6, CHANGE-869d796469e314ea6996f877, CHANGE-6b015dcaa483c8a38bfb0424

| 案例與測試 | 斷言或觀測 | 位置 | 實證 |
|---|---|---|
| CASE-01 · TEST-01 · SymphonyADE.Tests.SettingsTests.MultiAgentV2DefaultsToOptIn | 完整開發模式預設 features.multi_agent_v2=false，勾選後只改 V2 欄位；受限模式仍關閉。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L26 | [PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) |
| CASE-02 · TEST-01 · SymphonyADE.Tests.SettingsTests.MultiAgentV2CanBeEnabledWithoutChildLimitOverride | 完整開發模式預設 features.multi_agent_v2=false，勾選後只改 V2 欄位；受限模式仍關閉。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L26 | [PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) |
| CASE-02 · TEST-01 · SymphonyADE.Tests.SettingsTests.MultiAgentV2PreservesTheExistingFeatureFlag | 完整開發模式預設 features.multi_agent_v2=false，勾選後只改 V2 欄位；受限模式仍關閉。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L26 | [PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) |
| CASE-35 · TEST-01 · SymphonyADE.Tests.SettingsTests.MultiAgentV2RejectsExplicitlyDisabledAgentTools | 模型檢查 V2=true 與明確 agents.enabled=false 衝突時拒絕且語意值仍為 false；產品測試另先保存 Advanced TOML 原字串、呼叫 Effective，並斷言拒絕前後原字串逐字相同。模型不表示原始 TOML 字串。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L44 | [PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) |

## CLAIM-02　留白沿用 CLI default、正整數原值寫入

設定單一 Codex CLI 工作階段子 Agent 上限。禁止 0、負數、非整數寫入；改變 SymphonyADE task concurrency。

風險 standard　驗法 核對一般設定 draft/save、TOML 及 global/project task parallelism

SRC-2 → REQ-1, REQ-4 → AC-01 → FE-01, BE-01, BE-04 → TASK-02

對應差異　CHANGE-eb1cacc91cb170d8b8b4e570, CHANGE-ee406bbbf0933cbcbf189740, CHANGE-3d4c0f55034238aa789dbbd0, CHANGE-01cb2d8c6dbfbcce8151a591, CHANGE-249c976ca956ac26281ccc98, CHANGE-67d22ab3b9d9b6496b83262d, CHANGE-ba5d56aabcdd1418cac746cf, CHANGE-ad90864607e5c6894be69937, CHANGE-68be3c9da437738c87a32998, CHANGE-67b712ce6b5b20ce572ea7c4, CHANGE-13045d37338f1e06df6266ad, CHANGE-6bfbe181e6c9a7e8764992f6, CHANGE-c6642de269e453948001068b, CHANGE-476e92421a257fc31399523f, CHANGE-0ac0e6ece568018dce354af6, CHANGE-869d796469e314ea6996f877, CHANGE-6b015dcaa483c8a38bfb0424

| 案例與測試 | 斷言或觀測 | 位置 | 實證 |
|---|---|---|
| CASE-01 · TEST-01 · SymphonyADE.Tests.SettingsTests.MultiAgentV2DefaultsToOptIn | TOML 留白時無本層 key 覆寫；正整數原值（包含高於 JavaScript MAX_SAFE_INTEGER 的 Advanced TOML 整數）round-trip；0、負數、小數及字串型別拒絕；global/per-project task concurrency 原值不變。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L74 | [PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) |
| CASE-03 · TEST-01 · SymphonyADE.Tests.SettingsTests.ChildAgentLimitAcceptsPositiveIntegers | TOML 留白時無本層 key 覆寫；正整數原值（包含高於 JavaScript MAX_SAFE_INTEGER 的 Advanced TOML 整數）round-trip；0、負數、小數及字串型別拒絕；global/per-project task concurrency 原值不變。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L74 | [PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) |
| CASE-04 · TEST-01 · SymphonyADE.Tests.SettingsTests.ChildAgentLimitIsIndependentWhenV2Disabled | TOML 留白時無本層 key 覆寫；正整數原值（包含高於 JavaScript MAX_SAFE_INTEGER 的 Advanced TOML 整數）round-trip；0、負數、小數及字串型別拒絕；global/per-project task concurrency 原值不變。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L74 | [PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) |
| CASE-05 · TEST-01 · SymphonyADE.Tests.SettingsTests.ChildAgentLimitRejectsZero | TOML 留白時無本層 key 覆寫；正整數原值（包含高於 JavaScript MAX_SAFE_INTEGER 的 Advanced TOML 整數）round-trip；0、負數、小數及字串型別拒絕；global/per-project task concurrency 原值不變。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L74 | [PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) |
| CASE-06 · TEST-01 · SymphonyADE.Tests.SettingsTests.ChildAgentLimitRejectsNegativeValues | TOML 留白時無本層 key 覆寫；正整數原值（包含高於 JavaScript MAX_SAFE_INTEGER 的 Advanced TOML 整數）round-trip；0、負數、小數及字串型別拒絕；global/per-project task concurrency 原值不變。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L74 | [PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) |
| CASE-07 · TEST-01 · SymphonyADE.Tests.SettingsTests.ChildAgentLimitRejectsNonIntegerInput | TOML 留白時無本層 key 覆寫；正整數原值（包含高於 JavaScript MAX_SAFE_INTEGER 的 Advanced TOML 整數）round-trip；0、負數、小數及字串型別拒絕；global/per-project task concurrency 原值不變。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L74 | [PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) |
| CASE-08 · TEST-01 · SymphonyADE.Tests.SettingsTests.ChildAgentLimitDoesNotChangeTaskParallelism | TOML 留白時無本層 key 覆寫；正整數原值（包含高於 JavaScript MAX_SAFE_INTEGER 的 Advanced TOML 整數）round-trip；0、負數、小數及字串型別拒絕；global/per-project task concurrency 原值不變。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L74 | [PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) |
| CASE-22 · TEST-01 · SymphonyADE.Tests.SettingsTests.ChildAgentLimitRejectsNumericStringInput | TOML 留白時無本層 key 覆寫；正整數原值（包含高於 JavaScript MAX_SAFE_INTEGER 的 Advanced TOML 整數）round-trip；0、負數、小數及字串型別拒絕；global/per-project task concurrency 原值不變。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L74 | [PASS](evidence/d50ee9c4b10957ffd95cb1c7c1960aa6dfa67dac4057ec7b0814b12d98f3ccfe.json) |

## CLAIM-03　V2 可主動分派獨立有界且值得平行的工作；未開啟則不主動分派

主 Agent 判斷工作是否平行分派。禁止 派發相依或共享寫入工作。

風險 write　驗法 讀取有效提示並以反例核對工作分派條件

DEC-02 → REQ-3 → AC-02 → BE-02 → TASK-03

對應差異　CHANGE-1b49acaf547b9516d65d02f2, CHANGE-1ce17d7c04028120c348333b, CHANGE-146e79fa38e6c61834f0fb9b, CHANGE-869d796469e314ea6996f877, CHANGE-6b015dcaa483c8a38bfb0424

| 案例與測試 | 斷言或觀測 | 位置 | 實證 |
|---|---|---|
| CASE-09 · TEST-02 · SymphonyADE.Tests.SettingsTests.MultiAgentV2KeepsExplicitOnlyDispatchWhenDisabled | V2 關閉且未明確要求時不主動分工；V2 開啟的合格工作才提示分工；主 Agent 需等待子 Agent 結果並負責整合。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L122 | [PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) |
| CASE-10 · TEST-02 · SymphonyADE.Tests.SettingsTests.MultiAgentV2PromptsIndependentBoundedDelegation | V2 關閉且未明確要求時不主動分工；V2 開啟的合格工作才提示分工；主 Agent 需等待子 Agent 結果並負責整合。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L122 | [PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) |
| CASE-11 · TEST-02 · SymphonyADE.Tests.SettingsTests.MultiAgentV2AvoidsSharedWrites | V2 關閉且未明確要求時不主動分工；V2 開啟的合格工作才提示分工；主 Agent 需等待子 Agent 結果並負責整合。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L122 | [PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) |
| CASE-12 · TEST-02 · SymphonyADE.Tests.SettingsTests.MultiAgentV2AvoidsDependentTasks | V2 關閉且未明確要求時不主動分工；V2 開啟的合格工作才提示分工；主 Agent 需等待子 Agent 結果並負責整合。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L122 | [PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) |
| CASE-13 · TEST-02 · SymphonyADE.Tests.SettingsTests.MultiAgentV2KeepsSmallTasksOnMainAgent | V2 關閉且未明確要求時不主動分工；V2 開啟的合格工作才提示分工；主 Agent 需等待子 Agent 結果並負責整合。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L122 | [PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) |
| CASE-14 · TEST-02 · SymphonyADE.Tests.SettingsTests.MultiAgentV2RequiresBoundedWork | V2 關閉且未明確要求時不主動分工；V2 開啟的合格工作才提示分工；主 Agent 需等待子 Agent 結果並負責整合。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L122 | [PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) |
| CASE-15 · TEST-02 · SymphonyADE.Tests.SettingsTests.ExplicitSafeDelegationRemainsAvailableWhenV2IsDisabled | V2 關閉且未明確要求時不主動分工；V2 開啟的合格工作才提示分工；主 Agent 需等待子 Agent 結果並負責整合。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L122 | [PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) |
| CASE-16 · TEST-02 · SymphonyADE.Tests.SettingsTests.ExplicitSharedWriteTaskStaysOnMainAgent | V2 關閉且未明確要求時不主動分工；V2 開啟的合格工作才提示分工；主 Agent 需等待子 Agent 結果並負責整合。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L122 | [PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) |

- FAULT-03　[PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json)　src/SymphonyADE.Infrastructure/WorkflowLoader.cs → SymphonyADE.Tests.SettingsTests.MultiAgentV2AvoidsSharedWrites　預期失敗訊息「涉及共享寫入」

## CLAIM-04　主 Agent 等待必要結果、審閱並整合後再回覆

子 Agent 已受派工作。禁止 把未整合的子 Agent 結果當成最終交付。

風險 standard　驗法 提示內容斷言與多路任務完成流程

DEC-02 → REQ-3 → AC-02 → BE-02 → TASK-03

對應差異　CHANGE-1b49acaf547b9516d65d02f2, CHANGE-1ce17d7c04028120c348333b, CHANGE-146e79fa38e6c61834f0fb9b, CHANGE-869d796469e314ea6996f877, CHANGE-6b015dcaa483c8a38bfb0424

| 案例與測試 | 斷言或觀測 | 位置 | 實證 |
|---|---|---|
| CASE-10 · TEST-02 · SymphonyADE.Tests.SettingsTests.MultiAgentV2PromptsIndependentBoundedDelegation | 主 Agent 等待合格子 Agent 結果、審閱並整合後才回覆。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L129 | [PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) |
| CASE-15 · TEST-02 · SymphonyADE.Tests.SettingsTests.ExplicitSafeDelegationRemainsAvailableWhenV2IsDisabled | 主 Agent 等待合格子 Agent 結果、審閱並整合後才回覆。 | app/tests/SymphonyADE.UnitTests/SettingsTests.cs L129 | [PASS](evidence/4df4d51b77631a37013391eb625d91a49c2fac437f8a6223cd39e17df4f93dc1.json) |

## CLAIM-05　核實 child event 可見且沿用 Activity JSON 持久化／重播

Codex CLI 傳送 app-server activity event。禁止 丟棄已核實 child event、誤標未知 child event或保存完整子 Agent 對話。

風險 standard　驗法 事件 fixture、Store 回讀與工作台即時／歷史畫面

SRC-2 → REQ-1 → AC-03 → BE-03 → TASK-04

對應差異　CHANGE-b9b62fea7e4a3ba1f2cddddf, CHANGE-b36c42fc2d3ff25e6a7826d4, CHANGE-9dff5fb61dd77ddf585ef37f, CHANGE-64d8ecdbcc170225f07514be, CHANGE-29f88f540ed035c04a1be4db, CHANGE-83b1cee69f02102b6f505aac, CHANGE-563ee682907c66c8dfef75c4, CHANGE-1aaebed3b94432399afbf89d, CHANGE-d169a31e47e32b5676c38e06, CHANGE-04ac531a6604fd7c686efefb, CHANGE-c561c82c500ad42e175c38df, CHANGE-5c4743bf47536a38511adef3, CHANGE-a6112aa94d31be1419541fe8, CHANGE-23ffb47dd25a4ed1c4f357ea, CHANGE-da197a32e9d5e1a52bd125b5, CHANGE-1fd622990ae4d8ce1dc2541d, CHANGE-4393b29360ea2aa735e73941, CHANGE-b075f8508aa5a32df0127c5c, CHANGE-ea9269ebdc611fdcf93167ea, CHANGE-1814165e5c22577461f423ca

| 案例與測試 | 斷言或觀測 | 位置 | 實證 |
|---|---|---|
| CASE-17 · TEST-03 · SymphonyADE.Tests.CodexCompatibilityTests.V2CollabAgentStartEventIsVisible | child thread 開始／完成事件不被過濾；Activity text 保留已核實名稱／種類與狀態。 | app/tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs L253 | [PASS](evidence/32fdb0e13c14bb706e6aad9b8ab31d50f43d51bf5513218a6f53a55d5470822b.json) |
| CASE-18 · TEST-03 · SymphonyADE.Tests.CodexCompatibilityTests.V2SubAgentCompletionEventIsVisible | child thread 開始／完成事件不被過濾；Activity text 保留已核實名稱／種類與狀態。 | app/tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs L253 | [PASS](evidence/32fdb0e13c14bb706e6aad9b8ab31d50f43d51bf5513218a6f53a55d5470822b.json) |
| CASE-19 · TEST-03 · SymphonyADE.Tests.CodexCompatibilityTests.V2ChildThreadEventsSurvivePrimaryThreadFilter | child thread 開始／完成事件不被過濾；Activity text 保留已核實名稱／種類與狀態。 | app/tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs L253 | [PASS](evidence/32fdb0e13c14bb706e6aad9b8ab31d50f43d51bf5513218a6f53a55d5470822b.json) |
| CASE-18 · TEST-03 · SymphonyADE.Tests.CodexCompatibilityTests.UnknownV2LifecycleValuesRemainVisibleWithoutExposingPayloads | child thread 開始／完成事件不被過濾；Activity text 保留已核實名稱／種類與狀態。 | app/tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs L253 | [PASS](evidence/32fdb0e13c14bb706e6aad9b8ab31d50f43d51bf5513218a6f53a55d5470822b.json) |
| CASE-20 · TEST-03 · SymphonyADE.Tests.EngineTests.ChildAgentActivityPersistsAndReplays | 同一 Activity JSON 經 Store 寫入和歷史讀回後文字、種類一致。 | app/tests/SymphonyADE.UnitTests/EngineTests.cs L201 | [PASS](evidence/32fdb0e13c14bb706e6aad9b8ab31d50f43d51bf5513218a6f53a55d5470822b.json) |
| CASE-34 · TEST-06 · SymphonyADE.Tests.DesktopTests.ChildAgentActivityRendersLiveAndFromHistory | mocked history bridge 與 live WebView event 顯示相同子 Agent Activity 種類、簡短標籤和狀態。 | app/tests/SymphonyADE.DesktopTests/DesktopTests.cs L51 | [PASS](evidence/54c74252ca1731fa050d5c1522d74539032b34747ee33dee0d6d7d4f52358770.json) |

## CLAIM-06　該版本接受實際設定組合且產生可解讀的 child event receipt，才列為支援；未知或拒絕的 key/payload 必須回報版本和原因，不得靜默降級。

宣告某 Codex CLI 版本支援 V2。禁止 在設定或事件不支援時靜默降級或宣稱成功。

風險 standard　驗法 版本化 CLI 相容性矩陣與 sanitized runtime evidence

SRC-2 → REQ-1 → AC-04 → FE-01, BE-01, BE-03 → TASK-01, TASK-02, TASK-04

對應差異　CHANGE-1b49acaf547b9516d65d02f2, CHANGE-eb1cacc91cb170d8b8b4e570, CHANGE-ee406bbbf0933cbcbf189740, CHANGE-3d4c0f55034238aa789dbbd0, CHANGE-01cb2d8c6dbfbcce8151a591, CHANGE-249c976ca956ac26281ccc98, CHANGE-67d22ab3b9d9b6496b83262d, CHANGE-b9b62fea7e4a3ba1f2cddddf, CHANGE-b36c42fc2d3ff25e6a7826d4, CHANGE-9dff5fb61dd77ddf585ef37f, CHANGE-64d8ecdbcc170225f07514be, CHANGE-29f88f540ed035c04a1be4db, CHANGE-83b1cee69f02102b6f505aac, CHANGE-ad90864607e5c6894be69937, CHANGE-68be3c9da437738c87a32998, CHANGE-67b712ce6b5b20ce572ea7c4, CHANGE-13045d37338f1e06df6266ad, CHANGE-6bfbe181e6c9a7e8764992f6, CHANGE-c6642de269e453948001068b, CHANGE-476e92421a257fc31399523f, CHANGE-0ac0e6ece568018dce354af6, CHANGE-ae84e0913abf0d49e5fa70c6, CHANGE-9c7b7e4b2dbc32d752ab7842, CHANGE-da197a32e9d5e1a52bd125b5, CHANGE-1fd622990ae4d8ce1dc2541d, CHANGE-4393b29360ea2aa735e73941

| 案例與測試 | 斷言或觀測 | 位置 | 實證 |
|---|---|---|
| CASE-21 · TEST-04 · CASE-21 | CLI version、既有／V2 feature key 與 concurrency key 接受結果、版本化對映、child event 欄位、拒絕時的阻擋行為。 · 實測 CLI 0.179.0 accepted the strict V2 and concurrency configuration and completed an ephemeral read-only app-server turn with two distinct child threads and subAgentActivity/collabAgentToolCall lifecycle events. CLI 0.136.0 exited before any turn because it rejected the required --print-startup-config argument. IDs, paths, and prompt content were excluded. | app/verification/evidence/CASE-21.md | [PASS](evidence/f7fe8dfca230f0a0b7aadf743a9075f939973b87b948c894bb68d02e30edd934.json) |
| CASE-21 · TEST-07 · SymphonyADE.Tests.CodexCompatibilityTests.StrictConfigFailureNamesCliVersionAndReadableReasonWithoutRawPayload | strict-config refusal diagnostics identify the CLI version and safe reason without raw config values or paths. | app/tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs L288 | [PASS](evidence/75fcec7cc1bea527321f0c7e2432bf0fad1e2a79b5c7affd956933044b6abc2a.json) |
| CASE-21 · TEST-08 · SymphonyADE.Tests.CodexTests.InstalledCliValidatesPresetsAndV2OverridesAndRejectsUnknownOptions | 安裝中的 CLI 接受獨立 legacy/V2 flags 與子 Agent 上限；未知欄位回傳版本化拒絕原因。 | app/tests/SymphonyADE.IntegrationTests/CodexTests.cs L90 | [PASS](evidence/0133aa43752b524c64928c8b6c1dc1d116e6a6f72a5e4e8303f0ba8431e1e097.json) |

## CLAIM-07　Blank removes the current-scope override; the browser numeric value must correspond to the visible input, normalize to a positive safe integer, and persist as a numeric TOML integer. Mismatched, fractional or unsafe values are rejected while preserving the prior setting.

開發者在 Codex 偏好設定編輯子 Agent 上限欄位。禁止 把 DOM 字串直接寫成 TOML 字串或在無效輸入時覆寫既有設定。

風險 standard　驗法 以 DesktopTests 的真實 WebView 表單檢查 valueAsNumber、configurationSave 與設定讀回

DEC-03 → REQ-4 → AC-05 → FE-01, BE-01 → TASK-02

對應差異　CHANGE-eb1cacc91cb170d8b8b4e570, CHANGE-ee406bbbf0933cbcbf189740, CHANGE-3d4c0f55034238aa789dbbd0, CHANGE-01cb2d8c6dbfbcce8151a591, CHANGE-249c976ca956ac26281ccc98, CHANGE-67d22ab3b9d9b6496b83262d, CHANGE-ad90864607e5c6894be69937, CHANGE-68be3c9da437738c87a32998, CHANGE-67b712ce6b5b20ce572ea7c4, CHANGE-13045d37338f1e06df6266ad, CHANGE-6bfbe181e6c9a7e8764992f6, CHANGE-c6642de269e453948001068b, CHANGE-476e92421a257fc31399523f, CHANGE-0ac0e6ece568018dce354af6, CHANGE-563ee682907c66c8dfef75c4, CHANGE-1aaebed3b94432399afbf89d, CHANGE-d169a31e47e32b5676c38e06, CHANGE-04ac531a6604fd7c686efefb, CHANGE-c561c82c500ad42e175c38df, CHANGE-5c4743bf47536a38511adef3, CHANGE-a6112aa94d31be1419541fe8, CHANGE-23ffb47dd25a4ed1c4f357ea

| 案例與測試 | 斷言或觀測 | 位置 | 實證 |
|---|---|---|
| CASE-23 · TEST-05 · SymphonyADE.Tests.DesktopTests.SubAgentLimitInputConvertsToInteger | Desktop WebView 以原始 DOM 字串和 valueAsNumber 的精確十進位等值檢查，避免 IEEE-754 把高精度小數捨入為整數；核對 configurationSave、numeric TOML integer 讀回、空白清除及拒絕後保留。 | app/tests/SymphonyADE.DesktopTests/DesktopTests.cs L54 | [PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) |
| CASE-24 · TEST-05 · SymphonyADE.Tests.DesktopTests.SubAgentLimitBlankRemovesOverride | Desktop WebView 以原始 DOM 字串和 valueAsNumber 的精確十進位等值檢查，避免 IEEE-754 把高精度小數捨入為整數；核對 configurationSave、numeric TOML integer 讀回、空白清除及拒絕後保留。 | app/tests/SymphonyADE.DesktopTests/DesktopTests.cs L54 | [PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) |
| CASE-25 · TEST-05 · SymphonyADE.Tests.DesktopTests.SubAgentLimitZeroIsRejectedWithoutSaving | Desktop WebView 以原始 DOM 字串和 valueAsNumber 的精確十進位等值檢查，避免 IEEE-754 把高精度小數捨入為整數；核對 configurationSave、numeric TOML integer 讀回、空白清除及拒絕後保留。 | app/tests/SymphonyADE.DesktopTests/DesktopTests.cs L54 | [PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) |
| CASE-26 · TEST-05 · SymphonyADE.Tests.DesktopTests.SubAgentLimitNegativeIsRejectedWithoutSaving | Desktop WebView 以原始 DOM 字串和 valueAsNumber 的精確十進位等值檢查，避免 IEEE-754 把高精度小數捨入為整數；核對 configurationSave、numeric TOML integer 讀回、空白清除及拒絕後保留。 | app/tests/SymphonyADE.DesktopTests/DesktopTests.cs L54 | [PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) |
| CASE-27 · TEST-05 · SymphonyADE.Tests.DesktopTests.SubAgentLimitFractionIsRejectedWithoutSaving | Desktop WebView 以原始 DOM 字串和 valueAsNumber 的精確十進位等值檢查，避免 IEEE-754 把高精度小數捨入為整數；核對 configurationSave、numeric TOML integer 讀回、空白清除及拒絕後保留。 | app/tests/SymphonyADE.DesktopTests/DesktopTests.cs L54 | [PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) |
| CASE-28 · TEST-05 · SymphonyADE.Tests.DesktopTests.SubAgentLimitOneIsAccepted | Desktop WebView 以原始 DOM 字串和 valueAsNumber 的精確十進位等值檢查，避免 IEEE-754 把高精度小數捨入為整數；核對 configurationSave、numeric TOML integer 讀回、空白清除及拒絕後保留。 | app/tests/SymphonyADE.DesktopTests/DesktopTests.cs L54 | [PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) |
| CASE-29 · TEST-05 · SymphonyADE.Tests.DesktopTests.SubAgentLimitMismatchedNormalizationIsRejected | Desktop WebView 以原始 DOM 字串和 valueAsNumber 的精確十進位等值檢查，避免 IEEE-754 把高精度小數捨入為整數；核對 configurationSave、numeric TOML integer 讀回、空白清除及拒絕後保留。 | app/tests/SymphonyADE.DesktopTests/DesktopTests.cs L54 | [PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) |
| CASE-30 · TEST-05 · SymphonyADE.Tests.DesktopTests.SubAgentLimitMaxSafeIntegerIsAccepted | Desktop WebView 以原始 DOM 字串和 valueAsNumber 的精確十進位等值檢查，避免 IEEE-754 把高精度小數捨入為整數；核對 configurationSave、numeric TOML integer 讀回、空白清除及拒絕後保留。 | app/tests/SymphonyADE.DesktopTests/DesktopTests.cs L54 | [PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) |
| CASE-31 · TEST-05 · SymphonyADE.Tests.DesktopTests.SubAgentLimitUnsafeIntegerIsRejected | Desktop WebView 以原始 DOM 字串和 valueAsNumber 的精確十進位等值檢查，避免 IEEE-754 把高精度小數捨入為整數；核對 configurationSave、numeric TOML integer 讀回、空白清除及拒絕後保留。 | app/tests/SymphonyADE.DesktopTests/DesktopTests.cs L54 | [PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) |
| CASE-32 · TEST-05 · SymphonyADE.Tests.DesktopTests.SubAgentLimitIntegralDecimalIsAccepted | Desktop WebView 以原始 DOM 字串和 valueAsNumber 的精確十進位等值檢查，避免 IEEE-754 把高精度小數捨入為整數；核對 configurationSave、numeric TOML integer 讀回、空白清除及拒絕後保留。 | app/tests/SymphonyADE.DesktopTests/DesktopTests.cs L54 | [PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) |
| CASE-33 · TEST-05 · SymphonyADE.Tests.DesktopTests.SubAgentLimitRoundedFractionIsRejectedWithoutSaving | Desktop WebView 以原始 DOM 字串和 valueAsNumber 的精確十進位等值檢查，避免 IEEE-754 把高精度小數捨入為整數；核對 configurationSave、numeric TOML integer 讀回、空白清除及拒絕後保留。 | app/tests/SymphonyADE.DesktopTests/DesktopTests.cs L54 | [PASS](evidence/47b5a677c5df9c5ba7f05a7e760a9da6f7150f14de0190b4571bce7ce8aede47.json) |

## 差異反查

| 編號與位置 | 類別 | 依據 | 理由及影響 |
|---|---|---|---|
| CHANGE-1b49acaf547b9516d65d02f2 · app/docs/User-Guide.zh-TW.md -[226, 0] +[226, 6] | technical | TASK-01, TASK-03, CLAIM-03, CLAIM-04, CLAIM-06, CASE-10, CASE-21 | User Guide hunk at new lines 226-231 explains the V2 opt-in, supported CLI version and delegation safeguards. The written operating guidance matches current implementation and CASE-21 scope; this documentation span does not alter runtime behavior (226-231). |
| CHANGE-eb1cacc91cb170d8b8b4e570 · app/src/SymphonyADE.Agents.Codex/CodexConfiguration.cs -[12, 0] +[12, 1] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, BE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-35, CASE-21 | src/SymphonyADE.Agents.Codex/CodexConfiguration.cs hunk at new lines 12-12 implements the scope-aware strict-config validation and safe CLI diagnostics path under BE-01. The same-file product behavior changes at lines 12-12; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-ee406bbbf0933cbcbf189740 · app/src/SymphonyADE.Agents.Codex/CodexConfiguration.cs -[47, 1] +[48, 1] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, BE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-35, CASE-21 | src/SymphonyADE.Agents.Codex/CodexConfiguration.cs hunk at new lines 48-48 implements the scope-aware strict-config validation and safe CLI diagnostics path under BE-01. The same-file product behavior changes at lines 48-48; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-3d4c0f55034238aa789dbbd0 · app/src/SymphonyADE.Agents.Codex/CodexConfiguration.cs -[52, 1] +[53, 4] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, BE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-35, CASE-21 | src/SymphonyADE.Agents.Codex/CodexConfiguration.cs hunk at new lines 53-56 implements the scope-aware strict-config validation and safe CLI diagnostics path under BE-01. The same-file product behavior changes at lines 53-56; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-01cb2d8c6dbfbcce8151a591 · app/src/SymphonyADE.Agents.Codex/CodexConfiguration.cs -[55, 2] +[59, 29] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, BE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-35, CASE-21 | src/SymphonyADE.Agents.Codex/CodexConfiguration.cs hunk at new lines 59-87 implements the scope-aware strict-config validation and safe CLI diagnostics path under BE-01. The same-file product behavior changes at lines 59-87; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-249c976ca956ac26281ccc98 · app/src/SymphonyADE.Agents.Codex/CodexConfiguration.cs -[59, 3] +[90, 5] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, BE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-35, CASE-21 | src/SymphonyADE.Agents.Codex/CodexConfiguration.cs hunk at new lines 90-94 implements the scope-aware strict-config validation and safe CLI diagnostics path under BE-01. The same-file product behavior changes at lines 90-94; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-67d22ab3b9d9b6496b83262d · app/src/SymphonyADE.Agents.Codex/CodexConfiguration.cs -[64, 1] +[97, 14] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, BE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-35, CASE-21 | src/SymphonyADE.Agents.Codex/CodexConfiguration.cs hunk at new lines 97-110 implements the scope-aware strict-config validation and safe CLI diagnostics path under BE-01. The same-file product behavior changes at lines 97-110; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-b9b62fea7e4a3ba1f2cddddf · app/src/SymphonyADE.Agents.Codex/CodexSession.cs -[21, 0] +[21, 44] | behavior | TASK-04, CLAIM-05, CLAIM-06, BE-03, CASE-17, CASE-18, CASE-19, CASE-20, CASE-21, CASE-34 | src/SymphonyADE.Agents.Codex/CodexSession.cs hunk at new lines 21-64 implements the child event parsing and pre-filter routing path under BE-03. The same-file product behavior changes at lines 21-64; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-b36c42fc2d3ff25e6a7826d4 · app/src/SymphonyADE.Agents.Codex/CodexSession.cs -[105, 0] +[149, 1] | behavior | TASK-04, CLAIM-05, CLAIM-06, BE-03, CASE-17, CASE-18, CASE-19, CASE-20, CASE-21, CASE-34 | src/SymphonyADE.Agents.Codex/CodexSession.cs hunk at new lines 149-149 implements the child event parsing and pre-filter routing path under BE-03. The same-file product behavior changes at lines 149-149; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-9dff5fb61dd77ddf585ef37f · app/src/SymphonyADE.Agents.Codex/CodexSession.cs -[232, 0] +[277, 4] | behavior | TASK-04, CLAIM-05, CLAIM-06, BE-03, CASE-17, CASE-18, CASE-19, CASE-20, CASE-21, CASE-34 | src/SymphonyADE.Agents.Codex/CodexSession.cs hunk at new lines 277-280 implements the child event parsing and pre-filter routing path under BE-03. The same-file product behavior changes at lines 277-280; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-64d8ecdbcc170225f07514be · app/src/SymphonyADE.Agents.Codex/CodexSession.cs -[239, 1] +[288, 5] | behavior | TASK-04, CLAIM-05, CLAIM-06, BE-03, CASE-17, CASE-18, CASE-19, CASE-20, CASE-21, CASE-34 | src/SymphonyADE.Agents.Codex/CodexSession.cs hunk at new lines 288-292 implements the child event parsing and pre-filter routing path under BE-03. The same-file product behavior changes at lines 288-292; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-29f88f540ed035c04a1be4db · app/src/SymphonyADE.Agents.Codex/CodexSession.cs -[245, 10] +[298, 0] | behavior | TASK-04, CLAIM-05, CLAIM-06, BE-03, CASE-17, CASE-18, CASE-19, CASE-20, CASE-21, CASE-34 | src/SymphonyADE.Agents.Codex/CodexSession.cs hunk at new lines 298-298 implements the child event parsing and pre-filter routing path under BE-03. The same-file product behavior changes at lines 298-298; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-83b1cee69f02102b6f505aac · app/src/SymphonyADE.Agents.Codex/CodexSession.cs -[288, 0] +[331, 9] | behavior | TASK-04, CLAIM-05, CLAIM-06, BE-03, CASE-17, CASE-18, CASE-19, CASE-20, CASE-21, CASE-34 | src/SymphonyADE.Agents.Codex/CodexSession.cs hunk at new lines 331-339 implements the child event parsing and pre-filter routing path under BE-03. The same-file product behavior changes at lines 331-339; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-ba5d56aabcdd1418cac746cf · app/src/SymphonyADE.Core/RunSettings.cs -[114, 0] +[114, 10] | behavior | TASK-02, CLAIM-01, CLAIM-02, BE-04, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-09, CASE-10, CASE-11, CASE-12, CASE-13, CASE-14, CASE-15, CASE-16, CASE-22, CASE-35 | src/SymphonyADE.Core/RunSettings.cs hunk at new lines 114-123 implements the merged TOML type and explicit agent-enable conflict checks path under BE-04. The same-file product behavior changes at lines 114-123; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-ad90864607e5c6894be69937 · app/src/SymphonyADE.Desktop/Web/preferences.js -[3, 0] +[3, 22] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, FE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-35, CASE-21 | src/SymphonyADE.Desktop/Web/preferences.js hunk at new lines 3-24 implements the browser input normalization and scope-preserving save path under FE-01. The same-file product behavior changes at lines 3-24; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-68be3c9da437738c87a32998 · app/src/SymphonyADE.Desktop/Web/preferences.js -[52, 1] +[74, 2] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, FE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-35, CASE-21 | src/SymphonyADE.Desktop/Web/preferences.js hunk at new lines 74-75 implements the browser input normalization and scope-preserving save path under FE-01. The same-file product behavior changes at lines 74-75; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-67b712ce6b5b20ce572ea7c4 · app/src/SymphonyADE.Desktop/Web/preferences.js -[293, 0] +[316, 9] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, FE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-35, CASE-21 | src/SymphonyADE.Desktop/Web/preferences.js hunk at new lines 316-324 implements the browser input normalization and scope-preserving save path under FE-01. The same-file product behavior changes at lines 316-324; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-13045d37338f1e06df6266ad · app/src/SymphonyADE.Desktop/Web/preferences.js -[431, 0] +[463, 1] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, FE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-35, CASE-21 | src/SymphonyADE.Desktop/Web/preferences.js hunk at new lines 463-463 implements the browser input normalization and scope-preserving save path under FE-01. The same-file product behavior changes at lines 463-463; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-6bfbe181e6c9a7e8764992f6 · app/src/SymphonyADE.Desktop/Web/preferences.js -[434, 0] +[467, 1] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, FE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-35, CASE-21 | src/SymphonyADE.Desktop/Web/preferences.js hunk at new lines 467-467 implements the browser input normalization and scope-preserving save path under FE-01. The same-file product behavior changes at lines 467-467; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-c6642de269e453948001068b · app/src/SymphonyADE.Desktop/Web/preferences.js -[470, 2] +[504, 13] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, FE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-35, CASE-21 | src/SymphonyADE.Desktop/Web/preferences.js hunk at new lines 504-516 implements the browser input normalization and scope-preserving save path under FE-01. The same-file product behavior changes at lines 504-516; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-476e92421a257fc31399523f · app/src/SymphonyADE.Desktop/Web/preferences.js -[536, 0] +[581, 5] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, FE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-35, CASE-21 | src/SymphonyADE.Desktop/Web/preferences.js hunk at new lines 581-585 implements the browser input normalization and scope-preserving save path under FE-01. The same-file product behavior changes at lines 581-585; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-0ac0e6ece568018dce354af6 · app/src/SymphonyADE.Desktop/Web/preferences.js -[584, 0] +[634, 3] | behavior | TASK-02, CLAIM-01, CLAIM-02, CLAIM-06, CLAIM-07, FE-01, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-22, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-35, CASE-21 | src/SymphonyADE.Desktop/Web/preferences.js hunk at new lines 634-636 implements the browser input normalization and scope-preserving save path under FE-01. The same-file product behavior changes at lines 634-636; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-1ce17d7c04028120c348333b · app/src/SymphonyADE.Infrastructure/WorkflowLoader.cs -[103, 0] +[103, 3] | behavior | TASK-03, CLAIM-03, CLAIM-04, BE-02, CASE-09, CASE-10, CASE-11, CASE-12, CASE-13, CASE-14, CASE-15, CASE-16 | src/SymphonyADE.Infrastructure/WorkflowLoader.cs hunk at new lines 103-105 implements the V2-aware independent bounded delegation prompt path under BE-02. The same-file product behavior changes at lines 103-105; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-146e79fa38e6c61834f0fb9b · app/src/SymphonyADE.Infrastructure/WorkflowLoader.cs -[106, 1] +[109, 1] | behavior | TASK-03, CLAIM-03, CLAIM-04, BE-02, CASE-09, CASE-10, CASE-11, CASE-12, CASE-13, CASE-14, CASE-15, CASE-16 | src/SymphonyADE.Infrastructure/WorkflowLoader.cs hunk at new lines 109-109 implements the V2-aware independent bounded delegation prompt path under BE-02. The same-file product behavior changes at lines 109-109; the listed commitments and acceptance cases cover the observable settings, prompt, or event effect. |
| CHANGE-563ee682907c66c8dfef75c4 · app/tests/SymphonyADE.DesktopTests/DesktopTests.cs -[17, 0] +[17, 2] | test | TASK-02, TASK-04, CLAIM-05, CLAIM-07, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 | tests/SymphonyADE.DesktopTests/DesktopTests.cs test hunk at new lines 17-18 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 and claims CLAIM-05, CLAIM-07; this span changes test code only (17-18). |
| CHANGE-1aaebed3b94432399afbf89d · app/tests/SymphonyADE.DesktopTests/DesktopTests.cs -[42, 1] +[44, 33] | test | TASK-02, TASK-04, CLAIM-05, CLAIM-07, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 | tests/SymphonyADE.DesktopTests/DesktopTests.cs test hunk at new lines 44-76 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 and claims CLAIM-05, CLAIM-07; this span changes test code only (44-76). |
| CHANGE-d169a31e47e32b5676c38e06 · app/tests/SymphonyADE.DesktopTests/DesktopTests.cs -[65, 2] +[99, 1] | test | TASK-02, TASK-04, CLAIM-05, CLAIM-07, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 | tests/SymphonyADE.DesktopTests/DesktopTests.cs test hunk at new lines 99-99 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 and claims CLAIM-05, CLAIM-07; this span changes test code only (99-99). |
| CHANGE-04ac531a6604fd7c686efefb · app/tests/SymphonyADE.DesktopTests/DesktopTests.cs -[108, 1] +[141, 1] | test | TASK-02, TASK-04, CLAIM-05, CLAIM-07, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 | tests/SymphonyADE.DesktopTests/DesktopTests.cs test hunk at new lines 141-141 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 and claims CLAIM-05, CLAIM-07; this span changes test code only (141-141). |
| CHANGE-c561c82c500ad42e175c38df · app/tests/SymphonyADE.DesktopTests/DesktopTests.cs -[170, 1] +[203, 1] | test | TASK-02, TASK-04, CLAIM-05, CLAIM-07, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 | tests/SymphonyADE.DesktopTests/DesktopTests.cs test hunk at new lines 203-203 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 and claims CLAIM-05, CLAIM-07; this span changes test code only (203-203). |
| CHANGE-5c4743bf47536a38511adef3 · app/tests/SymphonyADE.DesktopTests/DesktopTests.cs -[274, 0] +[307, 1] | test | TASK-02, TASK-04, CLAIM-05, CLAIM-07, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 | tests/SymphonyADE.DesktopTests/DesktopTests.cs test hunk at new lines 307-307 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 and claims CLAIM-05, CLAIM-07; this span changes test code only (307-307). |
| CHANGE-a6112aa94d31be1419541fe8 · app/tests/SymphonyADE.DesktopTests/DesktopTests.cs -[294, 1] +[328, 2] | test | TASK-02, TASK-04, CLAIM-05, CLAIM-07, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 | tests/SymphonyADE.DesktopTests/DesktopTests.cs test hunk at new lines 328-329 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 and claims CLAIM-05, CLAIM-07; this span changes test code only (328-329). |
| CHANGE-23ffb47dd25a4ed1c4f357ea · app/tests/SymphonyADE.DesktopTests/DesktopTests.cs -[422, 0] +[457, 70] | test | TASK-02, TASK-04, CLAIM-05, CLAIM-07, CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 | tests/SymphonyADE.DesktopTests/DesktopTests.cs test hunk at new lines 457-526 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-23, CASE-24, CASE-25, CASE-26, CASE-27, CASE-28, CASE-29, CASE-30, CASE-31, CASE-32, CASE-33, CASE-34 and claims CLAIM-05, CLAIM-07; this span changes test code only (457-526). |
| CHANGE-ae84e0913abf0d49e5fa70c6 · app/tests/SymphonyADE.IntegrationTests/CodexTests.cs -[90, 1] +[90, 1] | test | TASK-01, TASK-02, CLAIM-06, CASE-21 | tests/SymphonyADE.IntegrationTests/CodexTests.cs test hunk at new lines 90-90 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-21 and claims CLAIM-06; this span changes test code only (90-90). |
| CHANGE-9c7b7e4b2dbc32d752ab7842 · app/tests/SymphonyADE.IntegrationTests/CodexTests.cs -[96, 6] +[96, 21] | test | TASK-01, TASK-02, CLAIM-06, CASE-21 | tests/SymphonyADE.IntegrationTests/CodexTests.cs test hunk at new lines 96-116 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-21 and claims CLAIM-06; this span changes test code only (96-116). |
| CHANGE-da197a32e9d5e1a52bd125b5 · app/tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs -[3, 0] +[3, 1] | test | TASK-04, CLAIM-05, CLAIM-06, CASE-17, CASE-18, CASE-19, CASE-21 | tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs test hunk at new lines 3-3 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-17, CASE-18, CASE-19, CASE-21 and claims CLAIM-05, CLAIM-06; this span changes test code only (3-3). |
| CHANGE-1fd622990ae4d8ce1dc2541d · app/tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs -[12, 0] +[13, 11] | test | TASK-04, CLAIM-05, CLAIM-06, CASE-17, CASE-18, CASE-19, CASE-21 | tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs test hunk at new lines 13-23 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-17, CASE-18, CASE-19, CASE-21 and claims CLAIM-05, CLAIM-06; this span changes test code only (13-23). |
| CHANGE-4393b29360ea2aa735e73941 · app/tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs -[210, 0] +[222, 87] | test | TASK-04, CLAIM-05, CLAIM-06, CASE-17, CASE-18, CASE-19, CASE-21 | tests/SymphonyADE.UnitTests/CodexCompatibilityTests.cs test hunk at new lines 222-308 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-17, CASE-18, CASE-19, CASE-21 and claims CLAIM-05, CLAIM-06; this span changes test code only (222-308). |
| CHANGE-b075f8508aa5a32df0127c5c · app/tests/SymphonyADE.UnitTests/EngineTests.cs -[34, 0] +[34, 1] | test | TASK-04, CLAIM-05, CASE-20 | tests/SymphonyADE.UnitTests/EngineTests.cs test hunk at new lines 34-34 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-20 and claims CLAIM-05; this span changes test code only (34-34). |
| CHANGE-ea9269ebdc611fdcf93167ea · app/tests/SymphonyADE.UnitTests/EngineTests.cs -[118, 0] +[119, 1] | test | TASK-04, CLAIM-05, CASE-20 | tests/SymphonyADE.UnitTests/EngineTests.cs test hunk at new lines 119-119 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-20 and claims CLAIM-05; this span changes test code only (119-119). |
| CHANGE-1814165e5c22577461f423ca · app/tests/SymphonyADE.UnitTests/EngineTests.cs -[196, 0] +[198, 28] | test | TASK-04, CLAIM-05, CASE-20 | tests/SymphonyADE.UnitTests/EngineTests.cs test hunk at new lines 198-225 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-20 and claims CLAIM-05; this span changes test code only (198-225). |
| CHANGE-869d796469e314ea6996f877 · app/tests/SymphonyADE.UnitTests/SettingsTests.cs -[11, 0] +[11, 153] | test | TASK-02, TASK-03, CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-09, CASE-10, CASE-11, CASE-12, CASE-13, CASE-14, CASE-15, CASE-16, CASE-22, CASE-35 | tests/SymphonyADE.UnitTests/SettingsTests.cs test hunk at new lines 11-163 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-09, CASE-10, CASE-11, CASE-12, CASE-13, CASE-14, CASE-15, CASE-16, CASE-22, CASE-35 and claims CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04; this span changes test code only (11-163). |
| CHANGE-6b015dcaa483c8a38bfb0424 · app/tests/SymphonyADE.UnitTests/SettingsTests.cs -[106, 1] +[259, 1] | test | TASK-02, TASK-03, CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04, CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-09, CASE-10, CASE-11, CASE-12, CASE-13, CASE-14, CASE-15, CASE-16, CASE-22, CASE-35 | tests/SymphonyADE.UnitTests/SettingsTests.cs test hunk at new lines 259-259 adds or adjusts assertions/fixtures in the mapped suite. The named current-subject receipts map this suite to CASE-01, CASE-02, CASE-03, CASE-04, CASE-05, CASE-06, CASE-07, CASE-08, CASE-09, CASE-10, CASE-11, CASE-12, CASE-13, CASE-14, CASE-15, CASE-16, CASE-22, CASE-35 and claims CLAIM-01, CLAIM-02, CLAIM-03, CLAIM-04; this span changes test code only (259-259). |
