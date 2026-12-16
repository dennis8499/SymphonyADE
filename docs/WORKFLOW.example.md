---
tracker:
  kind: gitlab
  active_states: [opened]
  terminal_states: [closed]
  required_labels: ["symphony:ready"]
agent:
  max_turns: 20
hooks:
  timeout_ms: 60000
  # 若要啟用 Hook，請先檢閱指令，再移除該行的井號。
  # 例如讀取已知是 UTF-8 的檔案時，使用 Get-Content -LiteralPath 'README.md' -Encoding UTF8。
  # after_create: 'Write-Output "Worktree created"'
  # before_run: 'if (!(Test-Path -LiteralPath .git)) { throw "Missing worktree" }'
  # after_run: 'Write-Output "Run finished"'
  # before_remove: 'if (Test-Path -LiteralPath .keep) { throw "Keep worktree" }'
---
請處理 {{ issue.identifier }}「{{ issue.title }}」。

{% if attempt %}這次是第 {{ attempt }} 次重試。先檢查已完成的變更，再決定還需要做什麼。{% endif %}

先閱讀 AGENTS.md、專案文件和相關測試。根據 Issue 內容實作最小且完整的改動，避免修改無關檔案。若需求不明，請提問並等待回覆。不要自行提交、推送、發佈 MR 或更改 GitLab 狀態。

編輯前逐檔確認文字編碼，保留 BOM 與換行格式。遇到無法確定的編碼請先詢問。

請執行適用的建置及測試，最後用繁體中文說明變更、實際執行的驗證、任何失敗與尚未確認的事項。
