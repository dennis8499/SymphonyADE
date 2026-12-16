# SymphonyADE

SymphonyADE 是一套繁體中文的 Windows 桌面工作區，讓開發者從同一個 GitLab 群組挑選多個專案，監看 Codex、接手編輯，再審查及發佈草稿 Merge Request。設計參考 [Symphony SPEC.md](https://github.com/openai/symphony/blob/main/SPEC.md) 的輪詢、工作目錄與工作流程，以及 [Orca](https://github.com/stablyai/orca) 的互動式開發模式。追蹤器採用 GitLab REST API v4，整合測試使用 CE 16.11.10。

## 第一次使用

1. 使用 Windows x64，安裝 Git for Windows、Microsoft Edge WebView2 Runtime 和原生 Codex CLI。先在同一個 Windows 帳號下執行 `codex`，完成模型登入與 Windows 沙箱設定。已測試的 CLI 版本為 `0.177.4`。找不到執行檔時可在「工作區設定」指定 `codex.exe` 的完整路徑。
2. 解壓縮整份 `SymphonyADE-win-x64.zip`，保留所有檔案與 `wwwroot` 子目錄，啟動 `SymphonyADE.exe`。發佈包內含 .NET 10 執行階段。日常使用無需 Node.js 或 Docker。
3. 輸入 GitLab 站台的基底網址，例如 `https://gitlab.example.com` 或 `http://gitlab.intranet:8080`，以及具備 `api` 範圍的個人存取權杖。若站台安裝於子路徑，請包含該路徑。請勿附加 `/api/v4`。可指定內部根憑證 PEM 檔。**HTTP 會以明文傳送權杖及程式碼**，選用 HTTP 時程式會再請你確認。
4. 選擇一個群組、已有的本機工作區資料夾，以及一個以上的直屬專案。建議選擇較短的獨立路徑，例如 `D:\ADE\Team`。程式會綁定站台、帳號、群組，同時只允許一個執行個體管理該資料夾。可在「工作區設定 → 切換工作區」重新選取專案或切換資料夾。
5. 在 GitLab 將一張測試 Issue 指派給自己，加上標籤 `symphony:ready`。回到「Issues」按「立即同步」，點選該列，核對目標分支，選擇「啟動 Codex」。預設採手動派工。
6. 關閉視窗後工作會在系統匣繼續。雙擊圖示可返回，從系統匣選「結束」才會停止程式。重新開啟工作區時，上次被中斷的任務會等候人工繼續。

## 專案與 Issue 範圍

- 以權杖所屬帳號為準。只列出具備 Developer 以上權限、未封存、有預設分支且啟用儲存庫與 Issues 的群組專案。排除其他群組共用進來的專案、個人命名空間和所選群組底下的子群組專案。子群組可獨立選取。
- Issue 必須同時為 `opened`、指派名單含登入者的數字 ID、標籤精確包含 `symphony:ready`，且屬於已選專案。標籤區分大小寫。程式不會替你更改指派、標籤或 Issue 狀態。
- 手動和自動派工採相同條件。同步發現資格消失會中止該任務並保留本機成果。發佈時再次查核權限及 Issue。不同專案即使有相同的 Issue 編號，也有分開的目錄及任務紀錄。

## 工作區設定

| 設定 | 預設值 | 行為 |
| --- | --- | --- |
| GitLab 同步 | 每 30 秒 | 使用秒或分鐘，換算後為 1 至 86,400 秒。可關閉定時輪詢，隨時使用「立即同步」。 |
| 全域並行數 | 3 | 同時執行的 Agent 上限，可設為 1 至 32。等待人工回覆仍占名額。 |
| 每個專案並行數 | 1 | 各專案共用此上限，可設為 1 至 32。 |
| Codex 執行檔 | 自動偵測 | 開啟設定或啟動 Codex 時，依序從 `PATH` 和 `%APPDATA%\npm` 尋找原生 `codex.exe`。手動輸入或按「瀏覽」選擇檔案並儲存後才會固定路徑。按「重新偵測」並儲存即可恢復自動模式。 |
| 專案派工 | 手動 | 可逐一啟用自動派工及指定目標分支。未指定時採專案預設分支。 |
| Worktree 自動清理 | 開啟，合併後 7 天 | 可關閉，或指定 0 至 3,650 天。0 天會在確認合併的同步中嘗試清理。 |

每次同步完成後才開始計算下一次輪詢，同步不重疊。若 GitLab 回覆 429，程式會遵守 `Retry-After`，其他同步失敗會延長重試間隔。停用定時輪詢仍可在開啟工作區、套用相關設定或手動同步時重新讀取 GitLab。自動派工及自動清理各有獨立開關，停用輪詢不會取消已執行的任務。

### 選擇 Codex 執行環境

新工作區及沒有自訂設定的既有工作區都採用「受限」。若要先讓一個專案試用完整開發能力，請依下列步驟操作。

1. 在「工作區設定 → 一般設定」確認 CLI 路徑。開啟「Codex 執行環境」，在「設定範圍」選擇專案。選擇「整個工作區」會影響所有繼承該設定的專案。
2. 選擇「完整開發」，再到「工具與擴充」調整外部工具和核准方式。套用範本會替換所選層的 TOML，保留工作流程。也可直接逐欄修改。
3. 在「環境檢查」按「讀取本機環境」，核對 CLI 版本、Windows 沙箱、設定來源、管理限制、模型及已安裝工具。這裡顯示本機資訊與預計生效值。實際連線狀態會在任務啟動後顯示於活動紀錄。
4. 按「預覽差異」比對已儲存內容和草稿，再按「檢查設定」。程式會用本機 CLI 驗證選項並以模擬 Issue 渲染工作流程，無需開始模型回合。按「儲存設定」前請核對影響範圍及自動派工狀態。

| 模式 | 命令與搜尋 | 核准和擴充 |
| --- | --- | --- |
| 受限 | 限工作目錄寫入，命令離線，停用網頁搜尋 | 依需要提出核准，停用 MCP、Apps、Plugins、Codex Hooks、子 Agent 和額外權限申請 |
| 完整開發 | 限工作目錄寫入，命令可連網，使用即時搜尋 | 由本人核准，開啟已設定的工具與受信任的 Codex Hooks，非唯讀工具需核准，保留更嚴格的逐次核准規則 |
| 自訂 | 可調整模型、推理強度、唯讀、寫入範圍和網路等 | 可另設核准策略、外部工具、額外權限申請和子 Agent |

「完整開發」會允許申請本回合的額外權限，並指示 Codex 只在使用者、`AGENTS.md` 或適用技能明確要求時才啟動子 Agent。可用的模型、Skills、Apps 和外掛取決於本機 CLI、帳號授權、專案信任及組織政策。桌面宿主專屬的工具不會自動移到 CLI。命令離線仍需連線到所選模型服務。

**手動與自動派工共用相同設定。** 完整存取可影響工作目錄外的檔案。外部服務、外掛及 Codex Hooks 也可能使用自己的權限。請只為受信任的專案和指令啟用這些功能，尤其是自動派工或自動同意工具操作時。

### 設定層與進階編輯

- Codex 讀取本機及受信任的專案設定。SymphonyADE 再依序套用受限預設、工作區、專案覆寫，表格依欄位合併，陣列整組取代。管理政策仍然有效。每次派工固定當次使用的本機覆寫，儲存不會改動執行中的回合。
- 欄位旁的重設按鈕可恢復繼承。頁尾「清除此專案覆寫」或「還原工作區預設」會同時清除此層的 Codex 與工作流程設定，按儲存後生效。
- 「進階設定 → Codex TOML」可編輯本機 CLI 支援的工作階段選項，也可定義 MCP 執行檔及參數、個別技能等。參考 [TOML 範例](docs/Codex.example.toml)。`[symphony]` 只供桌面端使用，`mcp` 控制是否啟用服務，`tools_approval` 支援 `inherit`、`writes`、`prompt`、`auto`、`approve`。
- 覆寫以目前 Windows 帳號的 DPAPI 加密，儲存於本機 `profiles.db`。設定頁不改寫使用者的 `config.toml`、專案設定、`AGENTS.md` 或 `WORKFLOW.md`。啟動參數受 Windows 命令列長度限制，較大型定義請保留於本機 Codex 設定檔。
- **請勿貼入密碼、權杖或私密金鑰。** CLI 選項會經由命令列傳遞。請使用 Codex 登入或引用環境變數名稱。程式會過濾名稱以 `GIT`、`GL_` 開頭或含 `TOKEN` 的環境變數。

## 開發工作台

- 開啟一張 Issue 後，中央上方的第一個分頁固定為「Codex」。右欄底部可切換「檔案總管」與「Git 資訊」。點選檔案或變更會在同一張 Issue 的中央分頁列開啟內容。切回 Codex 可接續輸入草稿。若 Codex 等待回覆或核准，分頁會顯示提示，仍可繼續閱讀目前檔案。
- 使用頂部左右兩端的側欄按鈕調整版面。第一次進入工作台時左欄縮成圖示列，右欄顯示檔案總管。展開左欄可切換專案和任務。各工作區會記住側欄與右下方分頁的選擇，管理頁面的左欄可獨立調整。
- 「Git 資訊」列出任務分支、目標分支和工作目錄變更。點選變更可比對 HEAD 和目前磁碟內容，尚未儲存的編輯不會出現在這份 Diff。Git 清單和工作中 Diff 在顯示期間每 5 秒更新，也可手動重新整理。
- 發佈前，請從「Git 資訊 → 審查版本」開啟至少一份當前版本的 Diff。工作目錄的即時預覽不會計入審查。若右欄已收合，可按 Codex 分頁的「變更」直接開啟 Git 資訊。

## 與 Agent 協作並發佈草稿

- 點任務可看訊息、指令輸出、搜尋、工具、子 Agent、執行時間與 token 數，執行中可補充指示。Codex 提問或要求核准時，程式會通知並依序等候回覆。請逐次檢閱需核准的操作。MCP 可能要求填表或開啟外部授權頁，請先核對服務及網址。
- 點「中斷」等候 Agent 停止，再按「接手」。可以在 Monaco 編輯 UTF-8 文字檔、建立或重新命名檔案，以及開啟互動式 PowerShell。使用 Ctrl+S 儲存。終端機以目前 Windows 使用者執行，請避免手動提交、切換分支或推送，以免與審查流程衝突。
- 儲存並關閉終端後，可交回 Codex 延續對話，或按「建立審查」。程式使用獨立 Git index 建立本機審查版本。請檢查所有檔案，包括新增檔。點選審查 Diff 的行，按「行號回饋」將檔案路徑與行號帶回 Codex，補充意見後可要求修改。
- 至少開啟一份當前版本的 Diff 才能看到發佈摘要。核對來源、目標、兩個版本 SHA、全部變更檔案、標題與測試結果。摘要中的測試文字來自 Agent 回報，請自行核實。最後確認後才會推送 `symphony/<使用者 ID>/<Issue IID>`，並建立同專案的草稿 MR。合併由人員在 GitLab 進行。
- 若檔案或目標分支在確認期間改變，請重新審查。遇到分支衝突或現有不符的 MR 時會停止。若已推送後才失去權限，遠端分支會保留。建立 MR 的結果不明時，使用「核對 MR」查詢 GitLab，避免重複送出。

## Worktree 的清理與重建

「Worktrees → 重新掃描」會列出目錄、預估大小與阻擋原因。可選單一目錄、勾選多筆或清理到期項目。人工清理須確認清單，可提前移除符合安全條件的工作目錄。

自動清理只處理來源、目標、專案、核准 SHA 均符合且 GitLab 確認 **merged** 的 MR，以 `merged_at` 起算。只有關閉 Issue、移除標籤、取消指派或關閉 MR 都不會觸發自動刪除。程式完全結束期間不會執行，下一次開啟工作區並同步後再檢查。

- 進行中、未發佈的審查、發佈待核對、終端使用中、未儲存、Git 有變更、包含未追蹤檔案、額外提交、連結或巢狀儲存庫時，保留目錄。
- `.gitignore` 忽略的檔案也會檢查，例如 `.env` 和編譯輸出。這類目錄不會自動清理。單筆手動清理另需確認額外檔案清單，**刪除這些檔案後無法從 Git 還原**。
- 重新核對通過後執行 `git worktree remove`，保留本機分支、遠端分支、審查參照及紀錄。按「重建」可從保留的本機分支取回檔案。重建後只接受手動清理。

## 專案工作流程

選用的 `WORKFLOW.md` 放在專案目標分支根目錄，可參考 [範例](docs/WORKFLOW.example.md)。缺檔會套用內建繁體中文提示。無效的 YAML、未定義的 Liquid 變數或篩選器會讓任務回報錯誤。支援 UTF-8，最大 128 KiB。

支援 `agent.max_turns` 及 `hooks.timeout_ms`，預設 20 回合及 60,000 毫秒。四個 PowerShell Hook 依序用於建立後、執行前、執行後及清理前，分別為 `after_create`、`before_run`、`after_run`、`before_remove`。Hook 透過 Codex 沙箱執行，清理前的 Hook 失敗會保留目錄。請只在信任的專案上啟用自動派工，並先檢查這些腳本。

可在「工作流程」以表單調整，或按「Markdown / YAML」編輯[本機覆寫範例](docs/WORKFLOW.override.example.md)。工作流程先讀取任務目錄的 `WORKFLOW.md` 或內建提示，再套用工作區和專案覆寫。提示可選 `inherit`、`append` 或 `replace`，省略的回合數、逾時和腳本沿用上一層。將個別腳本設為 `""` 可停用它。預覽使用模擬 Issue，專案層優先取最近的本機工作目錄作為基準，缺檔時使用內建提示。預覽不執行腳本。

工作流程的 PowerShell 腳本固定在離線沙箱內執行，寫入限任務工作目錄，與「工具與擴充」的 Codex Hooks 分開管理。請在啟用前確認腳本內容。

提示可使用 `issue.identifier`、`issue.id`、`issue.iid`、`issue.project_id`、`issue.title`、`issue.description`、`issue.labels`、`issue.state`、`issue.url`、`issue.created_at`、`issue.assignees` 及 `attempt`。首次執行時 `attempt` 為空。工作區的權限、輪詢、並行與清理設定由桌面端管理。

## 本機資料與限制

| 位置 | 內容 |
| --- | --- |
| `<工作區>\.symphony` | 工作區識別檔和管理鎖 |
| `<工作區>\repositories` | 每個專案各一份 Git bare 儲存庫 |
| `<工作區>\worktrees\<專案>\Issue-<IID>` | 每張 Issue 的工作目錄 |
| `%LOCALAPPDATA%\SymphonyADE` | 連線設定、SQLite 任務與活動紀錄及 WebView2 使用者資料 |

勾選記住權杖時，使用 Windows DPAPI 依目前 Windows 帳戶加密。未勾選時，開啟工作區會移除該設定原先儲存的權杖。工作區及任務資料含原始碼、Issue 內容與對話，請妥善管理資料夾存取與備份。Codex 使用本機 CLI 的模型設定，執行時會將任務內容傳給該模型服務。請遵守組織的程式碼與資料使用規範。

內建編輯器讀取上限為 4 MiB，二進位檔及大型檔案只在 Diff 顯示摘要。含 Git LFS 變更時會停止建立審查。此版本不會匯入既有 VS Code 擴充套件的工作區狀態。

## 從原始碼建置

開發環境需 .NET 10 SDK、Node.js、npm、Git for Windows 及 PowerShell 7。MSBuild 會依鎖定檔還原前端套件，並以 esbuild 封裝本機網頁資源。在儲存庫根目錄執行以下指令。

```powershell
dotnet build SymphonyADE.slnx -c Release
dotnet run --project src/SymphonyADE.Desktop -c Release
dotnet test SymphonyADE.slnx -c Release
pwsh -File scripts/publish.ps1
```

發佈腳本產生 `artifacts\release\SymphonyADE-win-x64`、ZIP 與 SHA-256 檔。可用 `-Output` 指定新的輸出位置。前端套件授權位於 `wwwroot\THIRD-PARTY-NOTICES.txt`。

### 整合驗證

一般 `dotnet test` 略過需要本機 Codex 及 Docker GitLab 的測試。若要執行完整套件，先準備好 Codex CLI、Windows 沙箱及本機 Linux 容器環境。

```powershell
docker pull gitlab/gitlab-ce:16.11.10-ce.0
pwsh -File scripts/test-gitlab.ps1 -Full
```

腳本使用隨機的 loopback 連接埠和拋棄式 GitLab 容器，測試結束會停止容器。GitLab 測試使用可預期的測試 Agent 寫入檔案，實際驗證 Git、權限、派工、草稿 MR、模擬人工合併及清理重建。CLI 測試啟動真正的 Codex app-server，以本機模擬模型及 MCP 服務驗證執行設定、工具載入、串流與延續對話。桌面測試透過 WebView2 操作設定頁面並驗證 PowerShell 互動。
