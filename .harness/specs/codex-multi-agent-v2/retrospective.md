# Codex CLI Multi-Agent V2 回顧

## 結果

本次實作在產品 subject `66c7ee34f517c08fc1daed29a8bcaa2178f2473b5eb54f1b19bae59bd2544c50` 通過驗收。V2 維持 opt-in；一般設定提供子 Agent 並行上限，留白沿用 CLI 預設；V2 提示只鼓勵派發獨立、有界工作，並要求主 Agent 等待、檢查及整合結果。子 Agent 活動可沿既有 Activity 儲存和歷史顯示流程呈現。

同版 TEST-01 至 TEST-08 皆 PASS。CASE-21 觀測確認 CLI 0.179.0 接受嚴格 V2／並行設定並產生兩個不同 child thread 的 lifecycle events；CLI 0.136.0 在開始 turn 前拒絕 `--print-startup-config`。這次證據只覆蓋觀測到的版本和事件形狀，不外推至其他 CLI 版本。

## 保留的做法

- 在開發前先核定 opt-in、派工邊界和上限介面，讓提示、設定與測試都使用同一組決策。
- UI 對使用者輸入保留 JavaScript safe-integer 檢查，避免浮點解析失真；Advanced TOML／`RunSettings` 則接受 CLI 可表示的正整數，不套用 JavaScript 上限。TEST-01 以 `9007199254740992` 精確讀回驗證兩個資料邊界。
- 先取得 CLI strict-config 和實際 app-server child event 證據，再宣告相容性；CASE-21 同時記錄可用版本和明確拒絕的舊版。

## 預期、實際發生與影響

- **C4 設計對應：** 初始審查發現 `RunSettings.Effective` 的設定合併與衝突驗證沒有獨立設計項。新增 BE-04，將 `RunSettings` 核定為程式符號並連到 CLAIM-01／02；修訂後計畫審查與實作審查均通過。這讓正整數 TOML 行為、V2 與 `agents.enabled=false` 衝突處理有明確責任位置。
- **測試 runtime 檔案：** TEST-02 與 TEST-03 曾共用 runtime evidence 檔，完整測試範圍可能互相覆寫。將 TEST-03 篩選到 CodexCompatibilityTests 與 EngineTests，並以 CallerMemberName 形成唯一測試名稱，使兩個動態 channel 可獨立核對。未來仍應移除共享輸出檔的競爭條件。
- **審查資料：** 重用舊 change rows 曾帶入過時的 TASK／CLAIM／CASE 關聯；一筆來源引文也只列了 SRC-2 編號。以目前 review template 重建 42 筆 change rows，補上實際來源引文，並在登錄前通過 review 與 change validators。這次流程保留了可追溯審查結果，但早期執行可減少修正往返。

## 後續改善

1. **P2｜Codex adapter 維護者｜擴充 CLI 相容性矩陣。** 下次調整支援版本時，對每個宣告支援版本驗證 strict-config、V2 key、並行上限與 child lifecycle event shape；保留至少一個明確拒絕案例。以版本化 CLI 收據和去識別化事件 JSON 驗證，檢查時機是下一次 Codex CLI 相容性更新前。
2. **P2｜測試維護者｜隔離 runtime evidence 輸出。** 將 TEST-02／03 的 runtime channel 寫入不同檔案或測試專屬暫存路徑，之後在同一測試流程同時執行兩者，確認收據不互相覆寫。檢查時機是下一次調整動態事件測試時。
3. **P3｜Harness 審查負責人｜先驗證生成的 review JSON。** 從當前 review template 產生完整審查紀錄，登錄前執行 reviewing 與 change review validators，並核對來源引文是原文、change IDs 與關聯仍對應目前計畫。檢查時機是下一個 Harness implementation review。

## 可重用知識

- 回歸測試應分開驗證 WebView safe integer 邊界與 Advanced TOML 正整數原值，不能以 JavaScript 數值限制縮小 CLI 設定範圍。
- C4 每個新增的設定行為都要有對應設計符號、具名程式位置與同版測試收據；`RunSettings`／BE-04 可作為之後設定合併功能的追溯範例。
- 對子 Agent lifecycle 顯示的相容性主張應綁定 CLI 版本、事件樣本和同版 runtime receipt。
