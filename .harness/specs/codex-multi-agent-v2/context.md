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
