# 個人與企業 Codex 部署及驗收

本指南適用於個人電腦和組織內部的 Windows x64 桌面部署。兩者使用同一份 SymphonyADE 套件及本機 Codex CLI。整合基準為原生 CLI 0.177.4。部分權限介面仍屬實驗功能，升級 CLI 時請先用測試帳號重跑驗收。桌面程式透過本機 stdio 連接 app-server。若要改成代管服務或對外商業分發，請先核對 [OpenAI 對 app-server 登入的使用範圍](https://learn.chatgpt.com/docs/app-server#auth-endpoints)。

## 登入與核對

1. 依照 [README](../README.md#第一次使用) 安裝必要元件。將完整 ZIP 解壓縮到獨立資料夾。若有隨附的 SHA-256 檔，可用 `Get-FileHash .\SymphonyADE-win-x64.zip -Algorithm SHA256` 比對。
2. 在同一個 Windows 使用者環境執行 `codex`，完成登入、工作區選擇及 Windows 沙箱設定。公司帳號依組織要求完成 SSO。CLI 管理 ChatGPT 登入憑證，請勿將登入資料複製到 SymphonyADE 的 TOML。GitLab 的權杖另行設定。
3. 開啟 SymphonyADE。從「工作區設定 → 環境檢查 → 讀取本機環境」核對方案、遮蔽的電子郵件、工作區名稱、供應商與限制。先以手動派工搭配「受限」模式試用一張測試 Issue，確認產生的變更和審查版本符合預期，再評估自動派工。
4. 個人 Free、Go、Plus、Pro 系列與 Business、Enterprise 的可用模型和功能依 CLI 實際回報判斷。方案名稱只供顯示。若已使用 API Key 或自訂供應商，保留原本 CLI 的設定，仍須符合組織政策。這些登入方式不一定提供 ChatGPT 用量或可比對的使用者識別碼。更換同一供應商的金鑰時，程式無法據此辨識換人。

## 企業管理員檢查表

- 確認目標角色已獲准使用 **Codex Local**，並核對允許的登入方式、ChatGPT 工作區及模型供應商。參閱 [管理員設定](https://learn.chatgpt.com/docs/enterprise/admin-setup) 與 [受管理設定](https://learn.chatgpt.com/docs/enterprise/managed-configuration)。請由 CLI 或組織管理強制登入與工作區設定。桌面端不會代為切換帳號或改寫管理政策。
- 在 CLI 登入前設定公司要求的網路環境。程式沿用啟動時繼承的 `HTTP_PROXY`、`HTTPS_PROXY`、`NO_PROXY`。內部根憑證使用 `CODEX_CA_CERTIFICATE` 指向核准的 PEM 檔，未設定時可使用 `SSL_CERT_FILE`，詳見 [Codex 自訂 CA](https://learn.chatgpt.com/docs/auth#custom-ca-bundles)。變更後從系統匣結束程式再重新開啟。GitLab 站台的 CA 設定僅適用於 GitLab。
- 環境檢查只列出 Proxy 變數有無設定、憑證檔能否讀取。檔案可讀仍須透過實際登入和服務請求驗證憑證鏈與網路。請勿將 Proxy 密碼、API 金鑰或未遮蔽的登入記錄附到問題回報。
- app-server 初始化會傳送 `clientInfo.name = symphonyade`、標題與應用程式版本。企業若要在合規紀錄中識別此整合，請依 [OpenAI 初始化指引](https://learn.chatgpt.com/docs/app-server#initialization) 聯絡 OpenAI 確認加入已知用戶端清單。套件不包含代辦登錄或企業合規認證。
- 按組織規範保護本機工作目錄、活動紀錄、審查資料與備份。一般派工會把 Issue、提示及任務所需的內容交給所選模型服務。啟用外部工具、MCP、Apps、Plugins 或 Hook 前，先確認對應服務和專案受信任。

## 政策與權限

「Codex 執行環境」可分工作區及專案設定。在「檢查設定」核對草稿，在「環境檢查」核對 CLI 的管理限制。儲存前請檢查有自動派工的專案。

- 允許安全收緊的功能會在執行時停用，例如網頁搜尋、外部擴充或命令網路。原始 TOML 會保留。若管理政策禁止本機執行，或登入、寫入範圍、核准方式、模型、供應商不相容，請依提示調整設定並重新檢查。
- 企業指定具名權限時，在「權限設定檔」選取 CLI 允許的 ID。若管理預設與原沙箱不同，須明確選擇。也可在 [TOML](Codex.example.toml) 頂層設定 `default_permissions`。選取後由該設定檔決定寫入及網路權限，程式不會同時傳送舊沙箱參數。送出提示前核對工作目錄、核准策略、供應商及實際權限設定。無法驗證時暫停。
- `WORKFLOW.md` 的 PowerShell 腳本需要獨立的離線工作目錄寫入沙箱。若管理政策限定具名設定檔、只允許受管理的 Hook 或不允許這個沙箱，相關作業會停止，清理時保留工作目錄。可請專案管理員檢查腳本是否必要，或在工作流程覆寫將指定腳本設為 `""`。
- 若某項檢查無法取得，先更新 CLI 並核對目前登入。用量等選用資訊缺失時可繼續一般工作。無法驗證必要權限時，程式會保留本機工作並顯示暫停原因。

## 切換帳號、升級與額度

桌面端以目前 Windows 帳號的 DPAPI 保護已確認的身分指紋，並用本機產生的識別碼標記可延續的對話。升級會保留舊任務、檔案、審查版本及活動紀錄。缺少身分紀錄、缺少可靠的 ChatGPT 工作區識別碼或供應商已變更時，下一次派工會開啟新對話。

偵測到登入帳號或工作區改變時，程式會中斷執行並暫停派工。核對頂端「確認新帳號」視窗的資訊後再確認。確認時會重新讀取 CLI 身分，若再次切換需重新核對。含自訂指示的待執行任務需重新輸入指示。若誤選工作區，可先在 CLI 切回原身分，再重新檢查。

用量時段、點數餘額和支出上限依 CLI 提供的資料顯示。頂端顯示各時段中最低的剩餘百分比。用量達 80% 和 95% 時提醒。只有服務明確回報額度或支出已達上限才暫停相關派工。保留等候中的任務，重置時間到時重新查詢，沒有未來重置時間時每 5 分鐘重查。也可按頂端 Codex 按鈕手動檢查。已暫停的佇列需取得可用回覆才會恢復。重置時間到、百分比降低、資料缺失都不代表已恢復。

## 驗收順序

| 驗收情境 | 預期結果 |
| --- | --- |
| 本機 CLI 搭配模擬模型、拋棄式 GitLab | 可執行設定檢查、沙箱、工具、延續對話、派工、審查及清理測試。參閱 [整合驗證](../README.md#整合驗證)。 |
| 個人及企業帳號分別登入 | 方案及工作區正確，模型清單可讀，兩回合測試通過。按每個目標帳號獨立執行。 |
| 企業 SSO、Proxy、自訂 CA | 經公司網路完成登入，取得受管理設定及實際允許的模型。使用組織核准的測試環境。 |
| 企業限制或不允許的設定檔 | 受限功能顯示原因。權限衝突時不送出任務，修正後可重新檢查。 |
| 切換 ChatGPT 工作區 | 待確認期間不派工。確認後保留檔案並以新對話開始。 |
| 用量接近上限、耗盡或讀取失敗 | 使用單元測試模擬各種回覆，核對提示、保留佇列及恢復條件。無需耗盡實際額度。 |

## 兩回合真實模型驗收

此測試會使用目前登入帳號的額度。請在有原始碼及建置工具的驗收機上，使用允許工作目錄寫入的測試帳號。每次只選 `personal`、`business` 或 `enterprise` 其中一種。測試會先核對目前方案、供應商及可延續對話的身分。方案不符會停止，程式不會自行更換帳號。

在儲存庫根目錄以 PowerShell 執行下列命令。一般測試和 `scripts/test-gitlab.ps1 -Full` 不會主動開啟此選項，請避免將變數設為永久環境變數。

```powershell
try {
    $env:ADE_TEST_LIVE_CHATGPT = 'personal'
    dotnet test tests/SymphonyADE.IntegrationTests -c Release --filter 'FullyQualifiedName~LiveChatGptTests' -v:minimal
} finally {
    Remove-Item Env:ADE_TEST_LIVE_CHATGPT -ErrorAction SilentlyContinue
}
```

測試使用獨立暫存目錄及合成指令，不提供專案檔案或 Issue。第一回合要求先提問，檔案仍是 `ALPHA`。第二回合重新啟動 app-server，延續同一對話，依合成同意指示改為 `BETA` 並回覆第一回合的隨機代碼。這項測試涵蓋模型對話與檔案修改。企業 SSO、受管理設定及合規紀錄仍須在目標租戶核對。
