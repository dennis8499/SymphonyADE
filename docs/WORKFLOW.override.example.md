---
prompt_mode: append
agent:
  max_turns: 12
hooks:
  timeout_ms: 90000
  before_run: |
    Write-Output "Checking worktree"
    if (-not (Test-Path -LiteralPath '.git')) { throw 'Missing worktree' }
  after_run: ""
---
請先確認 {{ issue.identifier }} 涉及的模組，執行相關測試。
保留既有檔案的編碼、BOM 和換行格式，若需要轉檔請先詢問。
在結案說明列出已執行的測試、結果和未驗證的項目。
