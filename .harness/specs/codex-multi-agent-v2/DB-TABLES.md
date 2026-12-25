# Codex Multi-Agent V2 支援｜資料表開發文件

**正式版**　計畫審查 PASS　規格驗證 VERIFIED

內容版本 `673b58ac5f7084881fc531e0c3a538980b33490291827835e124a44ddfafddec`

[統一領域語言](GLOSSARY.md) · [開發計畫](PLAN.md) · [需求快照](request.json) · [情境](scenarios.json) · [驗證結果](verification/results.json) · [反例](verification/counterexamples.json)

[本版審查紀錄](reviews/414d4a1d180db1acbbfbd3400cbedf725b8730b5b3fed710287498ec03b95bbf.json)

## DB-01　既有 SQLite 活動紀錄（不適用）

子 Agent 活動沿用現有 Activity kind/text 和 events.body JSON；此工作不新增或更改資料表、欄位、索引或 migration，活動寫入／重播屬於既有介面回歸。

契約核對 **PASS**　子 Agent 活動沿用現有 Activity kind/text 和 events.body JSON；此工作不新增或更改資料表、欄位、索引或 migration，活動寫入／重播屬於既有介面回歸。

## 驗證範圍

features.multi_agent_v2 未列於現行公開 Codex 設定參考。實作前須驗證每個支援 CLI 版本的 strict-config 與實際事件 payload；未支援時明確阻擋，不自動映射或靜默移除。若 V2=true 且進階 TOML 明確設定 agents.enabled=false，設定在啟動 CLI 前拒絕，不自動啟用子 Agent 工具。事件只保留必要名稱、類型和狀態，不保存子 Agent 完整對話。 AC-05 覆蓋前端數字欄位正規化；實際 CLI key/payload 仍只由 AC-04 的版本化 runtime 證據決定。

本版以需求與固定的現況證據為依據。產品行為仍須在實作後依 CASE 實測。
