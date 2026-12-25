<!-- harness-v6 23a0f3fd3e887f9e2df9502d5790a21bb975a868c481929e276d26f183cb232d -->
# codex-multi-agent-v2 需求確認單

工作版本 `f8adb2e8f4b95d03f9c5f6acb553763cc95bb524cd7b064198be83f93d166df2`

可分次回答。請保留題號及原文，提供選項或補件位置。填答後仍須重驗和審查。

詞彙核定 0 / 6。可一次回覆多項，每題保留題號與選擇。A 核定，B 退回修正後再確認。只需回答尚未核定或已變更的項目。

- 請完成業務及技術詞彙盤點

## 業務詞彙

### Q-UL-TERM-001-cd67ccad　TERM-001　業務定義「Codex CLI Multi-Agent V2」是否核定為「Codex CLI 工作階段／Codex CLI Multi-Agent V2」的用語？

- 依據　request.json　Codex Multi-Agent V2
- 定義及適用範圍　Codex CLI 工作階段／Codex CLI Multi-Agent V2　英文名「Codex CLI Multi-Agent V2」。Codex CLI 的多代理協作模式；主控 Agent 將邊界清楚的工作交給子 Agent，並負責整合結果。
- 目前觀測　候選定義，尚未核定。
- 影響　核定後供本次需求、設計、實作及驗收使用。
- 選項 A　核定此項
- 選項 B　退回修正或分開定義
- 建議 A　請對照來源與上下文判斷，語意不符時選 B 並說明差異。
- **我的回覆**　A

### Q-UL-TERM-002-5aa8843c　TERM-002　業務定義「子 Agent 並行上限」是否核定為「Codex CLI 工作階段設定／子 Agent 並行上限」的用語？

- 依據　context.md　agents.max_concurrent_threads_per_session
- 定義及適用範圍　Codex CLI 工作階段設定／子 Agent 並行上限　英文名「Concurrent subagent thread limit」。Codex CLI 單一工作階段同時開啟的子 Agent thread 數量，不計主 thread；未設定時由 Codex 選預設值。
- 目前觀測　候選定義，尚未核定。
- 影響　核定後供本次需求、設計、實作及驗收使用。
- 選項 A　核定此項
- 選項 B　退回修正或分開定義
- 建議 A　請對照來源與上下文判斷，語意不符時選 B 並說明差異。
- **我的回覆**　A

## 業務別名

### Q-UL-ALIAS-001-004bc46d　ALIAS-001　別名「Multi-Agent v2」是否核定為「Codex CLI 工作階段／Codex CLI Multi-Agent V2」的用語？

- 依據　../../../src/SymphonyADE.Desktop/Web/preferences.js　Multi-Agent v2
- 定義及適用範圍　Codex CLI 工作階段／Codex CLI Multi-Agent V2　英文名「Codex CLI Multi-Agent V2」。Codex CLI 的多代理協作模式；主控 Agent 將邊界清楚的工作交給子 Agent，並負責整合結果。
- 目前觀測　候選定義，尚未核定。
- 影響　核定後供本次需求、設計、實作及驗收使用。
- 選項 A　核定此項
- 選項 B　退回修正或分開定義
- 建議 A　請對照來源與上下文判斷，語意不符時選 B 並說明差異。
- **我的回覆**　A

### Q-UL-ALIAS-002-e87ec877　ALIAS-002　別名「Codex Multi-Agent V2」是否核定為「Codex CLI 工作階段／Codex CLI Multi-Agent V2」的用語？

- 依據　request.json　Codex Multi-Agent V2
- 定義及適用範圍　Codex CLI 工作階段／Codex CLI Multi-Agent V2　英文名「Codex CLI Multi-Agent V2」。Codex CLI 的多代理協作模式；主控 Agent 將邊界清楚的工作交給子 Agent，並負責整合結果。
- 目前觀測　候選定義，尚未核定。
- 影響　核定後供本次需求、設計、實作及驗收使用。
- 選項 A　核定此項
- 選項 B　退回修正或分開定義
- 建議 A　請對照來源與上下文判斷，語意不符時選 B 並說明差異。
- **我的回覆**　A

## 技術名稱

### Q-UL-TECH-001-9039fa57　TECH-001　field · Codex CLI features 設定「features.multi_agent_v2」是否核定為「Codex CLI 工作階段／Codex CLI Multi-Agent V2」的用語？

- 依據　../../../src/SymphonyADE.Core/RunSettings.cs　multi_agent_v2 = false
- 定義及適用範圍　Codex CLI 工作階段／Codex CLI Multi-Agent V2　英文名「Codex CLI Multi-Agent V2」。Codex CLI 的多代理協作模式；主控 Agent 將邊界清楚的工作交給子 Agent，並負責整合結果。
- 目前觀測　候選定義，尚未核定。
- 影響　核定後供本次需求、設計、實作及驗收使用。
- 選項 A　核定此項
- 選項 B　退回修正或分開定義
- 建議 A　請對照來源與上下文判斷，語意不符時選 B 並說明差異。
- **我的回覆**　A

### Q-UL-TECH-002-ef4a4036　TECH-002　field · Codex CLI agents 設定「agents.max_concurrent_threads_per_session」是否核定為「Codex CLI 工作階段設定／子 Agent 並行上限」的用語？

- 依據　context.md　agents.max_concurrent_threads_per_session
- 定義及適用範圍　Codex CLI 工作階段設定／子 Agent 並行上限　英文名「Concurrent subagent thread limit」。Codex CLI 單一工作階段同時開啟的子 Agent thread 數量，不計主 thread；未設定時由 Codex 選預設值。
- 目前觀測　候選定義，尚未核定。
- 影響　核定後供本次需求、設計、實作及驗收使用。
- 選項 A　核定此項
- 選項 B　退回修正或分開定義
- 建議 A　請對照來源與上下文判斷，語意不符時選 B 並說明差異。
- **我的回覆**　A

## 待補資料

無

## 待確認行為

### Q-01　完整開發模式應如何預設 Codex CLI Multi-Agent V2？

- 依據　SRC-2
- 重現情境　使用者新建工作區或套用完整開發模式，尚未另外覆寫 features.multi_agent_v2。
- 目前觀測　目前完整開發模式開啟 features.multi_agent，關閉 features.multi_agent_v2；尚未啟動產品回合。
- 影響　決定新工作區與套用範本後是否可能由 V2 派生子 Agent，並影響額外模型用量。
- 選項 A　維持 V2 關閉，使用者到 Codex 執行環境設定主動開啟。
- 選項 B　完整開發模式預設開啟 V2；受限模式仍關閉。
- 建議 A　保留既有預設與使用者對額外模型用量的選擇。
- **我的回覆**　A

### Q-02　開啟 V2 後，SymphonyADE 應如何指引 Codex 派分子 Agent？

- 依據　SRC-2
- 重現情境　使用者已在完整開發模式啟用 V2，交付一項有數個子任務的 Issue。
- 目前觀測　使用者手冊目前要求使用者、AGENTS.md 或適用 Skill 明確要求後才啟動子 Agent；未取得產品回合實測。
- 影響　決定 V2 僅解鎖能力，或也改變預設任務提示及是否主動平行分工。
- 選項 A　V2 開啟後，遇到獨立且有界的工作可主動分派；小型、相依或共用可變檔案工作留在主 Agent，交付前由主 Agent整合。
- 選項 B　保留現行明確要求才分派的規則；V2 只提供能力和活動資訊。
- 建議 A　採用官方多代理建議，同時避開短任務、相依步驟與共用寫入衝突。
- **我的回覆**　A

### Q-03　是否將每工作階段的子 Agent 並行上限提供於一般設定介面？

- 依據　SRC-2
- 重現情境　使用者啟用 V2，並希望限制單一 Codex CLI 工作階段內同時開啟的子 Agent thread 數。
- 目前觀測　目前 CLI TOML 可在進階設定中輸入設定；SymphonyADE 的全域和每專案並行數限制的是主任務。
- 影響　決定是否增加獨立數值控制，並避免混淆主任務與子 Agent 的併行上限。
- 選項 A　增加工作區／專案設定；留空時沿用 Codex CLI 預設，填寫時只接受 CLI 支援的正整數。
- 選項 B　保持只在進階 TOML 設定，不增加一般設定欄位。
- 建議 A　讓使用者可直接調整單一回合的用量與併行度，並與 SymphonyADE 主任務上限分開。
- **我的回覆**　A

## 已回覆事項

無

回填後請交給 Agent，或在對話說「$harness 接續 codex-multi-agent-v2」並按題號回答。
