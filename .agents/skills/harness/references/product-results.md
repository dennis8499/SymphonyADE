# 產品測試報告

搭配 [v6 逐項承諾、證據與變更對照](consistency.md) 使用。

開工前在 `plan.json` 的自動檢查填入 `cases` 和 `case_tests`，兩者的 CASE 集合必須相同。每個 CASE 列出至少一個完整測試名稱。同一庫內不同 CASE 使用不同名稱，參數化測試需能辨識各筆資料。避免使用包含敏感資料的測試名稱。這份對照會寫入計畫及 `scenarios.json`。

## 使用者功能地圖與執行期證據

規劃時先從每個 CASE 的 `given`、`when`、`then` 重建使用者會做什麼、預期看見什麼。路徑有多步時，在 `verification/ledger.json` 的 AC 或其 `examples[]` 加入 `feature` 與依序執行的 `steps`。案例優先，再取 AC，省略時沿用工作標題及原操作。重送可重複相同步驟。保留原本的 `args`、`expect`、承諾及具名測試。

~~~json
{"feature":"拒絕空白名稱","steps":["小明開啟會員資料","輸入全形空格","按下儲存"]}
~~~

**自動觀測**　在 `plan.json` 的自動檢查加選填的 `runtime` 陣列，列出必要讀值。以下兩筆取自[會員範例的完整計畫](../assets/member/plan.json)。每筆的 `test` 必須在本檢查的 `case_tests`，由測試名稱反查唯一 CASE。相同 `test` 與 `channel` 不可重複。未宣告的檢查沿用原有測試報告。

~~~json
[
  {"test":"accept_profile.Product.test_api_CASE-15","channel":"錯誤訊息","expected":"INVALID_NAME"},
  {"test":"accept_profile.Product.test_api_CASE-15","channel":"SQLite 寫入次數","expected":0}
]
~~~

對 unittest、TRX、JSON 均適用。Harness 每次建立新的暫存目錄，以環境變數 `HARNESS_RUNTIME` 告知測試端本次 `runtime.json` 的完整路徑。測試結束前合併寫入一次 UTF-8 JSON 陣列，保留既有測試報告與退出碼。下例示範只宣告上面兩個讀值時的輸出。[完整適配器](../assets/member/sample/accept_profile.py)另讀取 API 狀態與 SQLite 原值。

~~~python
if path := os.getenv("HARNESS_RUNTIME"):
    rows = [
        dict(test=test_name, channel="錯誤訊息", observed=response_body),
        dict(test=test_name, channel="SQLite 寫入次數", observed=db.total_changes - before)
    ]
    Path(path).write_text(json.dumps(rows), encoding="utf8")
~~~

- 從當次操作後的畫面、回應或回讀取得實值。核對所有必要副作用，例如拒絕時同時確認零寫入及原值未變。禁止把預期值當作實測。審查者需確認讀值來自正確操作，工具無法代替這項語意判斷。
- 檔案限 1 MiB。觀測名稱限 80 個單行可列印字元。值限布林、絕對值小於 2⁵³ 的整數或符合 `[A-Z][A-Z0-9_.-]{0,47}` 的代碼。不儲存姓名、憑證或回應全文。文字比對不符時遮蔽實值。`true` 與 `1` 不相等。
- 欄位缺漏、重複、錯配、非本次檔案或格式不符均無法完成驗證。測試通過但實值不符時，該檢查為 `FAILED`。既有測試失敗時保留失敗結果與可核對的讀值。只有本版 final 收據可供驗收。產品變動、重跑或重訂計畫後重新取得證據。
- **人工觀測**沿用 `observe` 的 `observations` 和含 SHA-256 的原件。將去識別的畫面放在工作內並逐一記錄 CLAIM、CASE、實值與結果。原件異動後，功能地圖移除連結並回到待測。

執行 `workflow.py trace <id>` 或 `review-template <id>`，按 `feature_map[CASE]` 核對需求、承諾、操作、預期及 `evidence` 裡的具名測試、讀值、收據和人工原件。`outcome` 是個別自動測試的原始結果，`result` 是整項檢查的結論。`metrics.runtime` 分母只計已指定的自動讀值與人工 CLAIM／CASE 觀測。同一 AC 下其他案例的結果不可代用。`trace <id> --write`、`accept`、`retro` 會在 `TRACEABILITY.md` 列出功能地圖。未指定讀值時只報具名測試結果，勿聲稱看過畫面或讀回資料。

## .NET TRX

下列欄位加到 `kind=auto` 的檢查。將示例名稱換成 TRX 的 `UnitTestResult.testName`，保留專案需要的篩選條件。`local` 基準也能使用相同的命令及 `report`，基準省略 `cases`、`case_tests`。

~~~json
{
  "report": "trx",
  "argv": ["dotnet", "test", "tests/App.Tests.csproj", "--filter", "Category=Unit",
           "--logger", "trx", "--results-directory", "{results}"],
  "minimum": 37,
  "cases": ["CASE-01", "CASE-02"],
  "case_tests": {
    "CASE-01": ["App.Tests.Rotation.Prepared"],
    "CASE-02": ["App.Tests.Rotation.Activate"]
  }
}
~~~

`{results}` 必須是獨立參數，執行時會替換成本次專用的空白暫存目錄。工具逐份解析該目錄的 TRX，核對摘要與逐例結果。主控台語言不影響判定。

反例驗收時，TRX 的 `Failed` 也可能來自執行期例外。Harness 會檢查錯誤訊息開頭是否有可辨識的斷言標記，例如 `Assert.Equal() Failure` 或 `AssertFailedException`，並比對指定測試與預期訊息片段。只有 `Expected`、`Unexpected` 或「預期」等文字不足以證明斷言失敗。框架無法提供明確標記時，請用能區分失敗類型的 JSON 適配器。

## Python 與其他專案

- `report=unittest` 使用 `python -m unittest ... -v`，以 `模組.類別.方法` 精確比對。測試方法有說明字串時，下一行的簡短說明與執行結果仍歸屬同一方法。`count` 正規式只有一個擷取群組，`success` 代表成功。參考[會員範例](../assets/member/plan.json)。
- `report=json` 使用已檢閱的專案適配器，傳入 `{results}`，依測試框架實際輸出在該目錄建立 `results.json`。格式為 `[{"name":"App.Tests.Rotation.Prepared","outcome":"Passed"}]`。每項結果須有唯一名稱，未通過保留 `Failed`、`NotExecuted` 或 `Error`。不得從預期清單產生通過結果。

## 證據與驗收

`workflow.py test <id> --only TEST-1 --stage red` 保留對應 CASE 的失敗觀測，審查者核對實際斷言及原因。`--stage green` 保留修正後的結果。重構後以 `workflow.py test <id>` 執行最終回歸，預設 `--stage final`。

`status.runs` 列出本版各階段最近的產品指紋和封存路徑。`evidence/` 中保留命令模板、產品指紋、報告摘要雜湊、測試數和每一項對應結果。紅綠燈僅供追溯。只有當前產品的最終結果能滿足驗收。測試不足、缺漏、重名、跳過、失敗、版本不符或報告無效均無法驗收。
