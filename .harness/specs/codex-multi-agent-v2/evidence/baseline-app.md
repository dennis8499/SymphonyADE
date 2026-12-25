# SymphonyADE app baseline record

- Recorded: 2026-12-24
- Workspace source snapshot revision: `26e7f5493287dff89b9bb2ff8496655c3cb6d09f4a689843c96ebb032edc2c6c` (measured with `workflow.py baseline`; snapshot version 2).
- Method: inspect the current source and user guide at the recorded snapshot. No product test or CLI session was run.

## Observed source state

- `RunSettings.cs`: restricted mode and full development mode both set `multi_agent_v2 = false`; full development mode sets the existing `multi_agent = true` separately.
- `preferences.js`: the preferences list has a `features.multi_agent_v2` toggle labelled “Multi-Agent v2”; it has no child-agent concurrency limit control.
- `CodexConfiguration.cs`: the local feature copy includes `multi_agent_v2`; the current source has no `agents.max_concurrent_threads_per_session` mapping.
- `CodexSession.cs`: the event reader filters notifications whose `threadId` differs from the active primary thread before the `item/started` and `item/completed` routing switch. The switch recognizes `collabAgentToolCall` and `subAgentActivity` as ordinary tool activity.
- `Contracts.cs`, `Engine.cs`, and `Store.cs`: the existing `Activity` kind/text path can be persisted as JSON in `events.body` and read for history. This is a source-level basis for reusing the existing table, not proof of new event payload compatibility.
- `User-Guide.zh-TW.md`: the current user guidance distinguishes SymphonyADE task concurrency from CLI child-agent behavior and documents explicit delegation requirements.

## Limits

This record establishes only the code snapshot and source-visible behavior. It does not establish that the installed Codex CLI accepts `features.multi_agent_v2`, accepts the child-agent cap under strict config, or emits the child-agent event payload assumed by the plan. AC-04 remains an implementation-time compatibility gate; supported versions require actual CLI and app-server receipts.

## Source hashes

- `src/SymphonyADE.Core/RunSettings.cs` — `995b20c65fcb8d7603b497d5d783069d1b55a90c4db87f45e49492116eba63b7`
- `src/SymphonyADE.Desktop/Web/preferences.js` — `6aef9be7eb02025100b78ae319b67f4957c5465597f4e5e99cbca5374e6d6fe3`
- `src/SymphonyADE.Agents.Codex/CodexConfiguration.cs` — `05ddbee3972d9900d2e8954b39b7f748398e870003d5f937c7242655660180e6`
- `src/SymphonyADE.Agents.Codex/CodexSession.cs` — `ed17726997671b82083b7612e8ad9eba02d057dd5193a18a374d892a14f0ae3a`
- `src/SymphonyADE.Core/Contracts.cs` — `c16ab850776a61f62d69d7bdc3b9bab1fdbabbc41162eafe88eb00c43c967431`
- `src/SymphonyADE.Orchestration/Engine.cs` — `539e226953ce7d6f71185a867c80d637b926ac6aa14b529553831bc29e51973b`
- `src/SymphonyADE.Infrastructure/Store.cs` — `a7e160933def1e561475ce7db147915058ba6661f66ea73e80dc89b5b1de7d85`
- `docs/User-Guide.zh-TW.md` — `a1eb3b0e114131b5707baca059582d2581725b5c4f91374da453c1e5fb42f8a4`
