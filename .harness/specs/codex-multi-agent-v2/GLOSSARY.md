# Codex Multi-Agent V2 支援｜統一領域語言

工作快照基準　2dbf34ce51b812031bd470efa9bde32f8d48e1d7723198774bb4a32df3ae851f

已確認 12 / 12 項。原文及各層實際名稱保留供追溯。

## 業務定義

| 編號 | 上下文 | 標準名稱 | 定義或對應 | 來源 | 核定紀錄 |
|---|---|---|---|---|---|
| TERM-001 | Codex CLI 工作階段 | Codex CLI Multi-Agent V2 | 英文名「Codex CLI Multi-Agent V2」。Codex CLI 的多代理協作模式；主控 Agent 將邊界清楚的工作交給子 Agent，並負責整合結果。 | request.json Codex Multi-Agent V2 | 本次核定 codex-multi-agent-v2 Q-UL-TERM-001-cd67ccad |
| TERM-002 | Codex CLI 工作階段設定 | 子 Agent 並行上限 | 英文名「Concurrent subagent thread limit」。Codex CLI 單一工作階段同時開啟的子 Agent thread 數量，不計主 thread；未設定時由 Codex 選預設值。 | context.md agents.max_concurrent_threads_per_session | 本次核定 codex-multi-agent-v2 Q-UL-TERM-002-5aa8843c |

## 別名

| 編號 | 上下文 | 標準名稱 | 定義或對應 | 來源 | 核定紀錄 |
|---|---|---|---|---|---|
| ALIAS-001 | Codex CLI 工作階段 | Codex CLI Multi-Agent V2 | Multi-Agent v2 → TERM-001 | ../../../src/SymphonyADE.Desktop/Web/preferences.js Multi-Agent v2 | 本次核定 codex-multi-agent-v2 Q-UL-ALIAS-001-004bc46d |
| ALIAS-002 | Codex CLI 工作階段 | Codex CLI Multi-Agent V2 | Codex Multi-Agent V2 → TERM-001 | request.json Codex Multi-Agent V2 | 本次核定 codex-multi-agent-v2 Q-UL-ALIAS-002-e87ec877 |

## 技術名稱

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
