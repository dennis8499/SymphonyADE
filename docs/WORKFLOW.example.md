---
agent:
  max_turns: 20
hooks:
  timeout_ms: 60000
  # 若要啟用 Hook，請先檢閱指令，再移除該行的井號。
  # after_create: 'Write-Output "Worktree created"'
  # before_run: 'if (!(Test-Path -LiteralPath .git)) { throw "Missing worktree" }'
  # after_run: 'Write-Output "Run finished"'
  # before_remove: 'if (Test-Path -LiteralPath .keep) { throw "Keep worktree" }'
---
請處理 {{ issue.identifier }}「{{ issue.title }}」。

{% if attempt %}這次是第 {{ attempt }} 次重試。先檢查已完成的變更，再決定還需要做什麼。{% endif %}

先閱讀 AGENTS.md、專案文件和相關測試。根據 Issue 內容實作最小且完整的改動，避免修改無關檔案。若需求不明，請提問並等待回覆。不要自行提交、推送、發佈 MR 或更改 GitLab 狀態。

請執行適用的建置及測試，最後用繁體中文說明變更、實際執行的驗證、任何失敗與尚未確認的事項。
