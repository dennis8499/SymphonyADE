# CASE-21 — Codex CLI Multi-Agent V2 runtime evidence

Observed: 2026-12-25
Observer: Codex implementation agent

## Supported CLI run

- CLI: `codex-cli 0.179.0`.
- `app-server --print-startup-config --strict-config` accepted `features.multi_agent=false`, `features.multi_agent_v2=true`, and `agents.max_concurrent_threads_per_session=2` (exit 0; returned `appServerVersion: 0.179.0`).
- A separate app-server stdio JSON-RPC turn used the same settings with `ephemeral=true`, `approvalPolicy=never`, and a `read-only` sandbox. The controlled prompt requested two independent, read-only file checks and prohibited edits and shell commands.
- The primary turn completed and exposed three distinct child thread IDs. IDs, prompt text, and file paths were removed from this record.

Observed lifecycle notifications:

| JSON-RPC method | item.type | observed field | observed value |
| --- | --- | --- | --- |
| `item/started` / `item/completed` | `subAgentActivity` | `kind` | `started` / `interacted` / `completed` |
| `item/started` / `item/completed` | `collabAgentToolCall` | `tool`, `status` | `wait`, `inProgress` / `completed` |

The event envelope carried `threadId`, `turnId`, and `item`. The CLI-generated experimental app-server schema for this version defines `collabAgentToolCall` and `subAgentActivity` in `ThreadItem`; their observed fields map to the `CodexSession` allowlist and lifecycle conversion. The schema was generated locally with `codex app-server generate-json-schema --experimental`.

## Unsupported CLI boundary

- CLI: `codex-cli 0.136.0`, launched from a temporary npm cache.
- Its `app-server --print-startup-config --strict-config` check exited 2 with `unexpected argument '--print-startup-config'`; no thread or turn was created.
- `CodexSession.Start` invokes strict-config before connecting whenever V2 is enabled or a child Agent limit is set. V2 also has an exact compatibility allowlist containing only `0.179.0`, because only this version has a runtime event receipt. A newer CLI that accepts the TOML but has no event receipt is rejected before thread/turn creation; the allowlist boundary has a unit test.
- On CLI 0.179.0, strict-config rejected an unknown feature key with exit 1 and an `unknown configuration field` diagnostic; it did not silently drop the field. The current formatter reports the version and field name without raw values or paths, and the installed-CLI integration test checks that diagnostic.

## Result and scope

PASS for CASE-21: CLI 0.179.0 accepted the independent legacy/V2 flags and limit, completed a real ephemeral read-only V2 turn, and emitted parseable lifecycle fields. The product allowlist matches the only CLI with that runtime receipt. CLI 0.136.0 failed before thread/turn creation. The older version was checked only at startup and did not make a model request.
