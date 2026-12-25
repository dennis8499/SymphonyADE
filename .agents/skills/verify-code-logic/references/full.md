# 2.0 全案驗證指南

從目標工作區根目錄載入技能。未限範圍的完整診斷使用 `full`，到第 05 階段核對實際證據。全案無須建立 1.0 的 ledger、model.py 或 properties.py。使用者只想查看結果時，不啟動受測程式。

## 先準備環境

由 Python 3.11～3.14 啟動。本機靜態分析按專案語言需要 .NET 10 SDK 與目標套件、JDK 21、Node.js 24。首次執行會在個人目錄準備固定雜湊的 Python 套件、編譯器助手與 TypeScript 5.9.3。預先備妥後可設定 UV_OFFLINE=1。解析器僅讀受測文字，不載入專案建置外掛。

預設使用 Docker Linux 容器實測。依語言預先下載需要的映像。以下為 x64 驗收版本，執行時使用摘要，禁止執行期間自動下載映像。

~~~sh
docker pull python@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76
docker pull mcr.microsoft.com/dotnet/sdk@sha256:cf3f65c82e25016f002204a1940137934f5a368b4fa7084b6b744b08a4832eff
docker pull eclipse-temurin@sha256:a23dfdaf46f0fed2a5332565fe504fc02cfe0149ca68f6a58722ab96020cf68d
docker pull node@sha256:d6aa754f16b3197301076f047b5def2f02ea1dbbc2ca920407d46d7ec7f87b20
~~~

容器只讀掛載專案外的合成副本，受測程式沒有對外網路。JS 呼叫可辨識的 Python 路由時，兩個容器共用只有回環介面的網路空間。映像、依賴或建置不可用時保留缺口。明確選用 `--executor local` 才改用本機暫存副本。此模式能存取檔案系統與網路，限已檢閱的可信專案。執行前排除個資、真實憑證、正式服務及不可重置的資料。

## 操作

在本技能目錄可直接驗證[四組語言的合成範例](../assets/full/verify-logic.json)。在其他專案使用腳本絕對路徑，省略範例的 --root。

~~~sh
python -I -B -X utf8 scripts/logic.py full --root assets/full
python -I -B -X utf8 scripts/logic.py coverage --root assets/full
python -I -B -X utf8 scripts/logic.py replay --full --root assets/full --check discount
~~~

範例故意讓會員消費 100 元時只折 9 元。規則預期 90 元，應在折扣函式和結帳入口重現 91 元，兩者各有獨立的重跑結果。原生測試只檢查非會員，無法發現會員門檻變異。完整驗證和查詢結束碼應為 1，成功重現為 0。

| 操作 | 行為 |
|---|---|
| full | 建立新紀錄。逐函式列舉、產生輸入、實測、根據未覆蓋路徑補測、比對規則及抽查變異 |
| full --max-batches 20 | 限本次列舉或實測批次。預設跑到沒有可推進的項目 |
| full --resume | 使用相同版本、決議、環境及界限接續最近一次暫停或中斷的工作 |
| full --incremental | 重建清單，沿用未受影響且有同版證據的函式，重算跨函式觀測 |
| coverage 或 status --full | 唯讀核對來源、證據指紋與上次全案報告 |
| resolve --file answers.json | 按問題編號登錄已核定的決議並重驗，可分批答覆 |
| replay --full --check 名稱或識別碼 | 對同版本已觀測輸入比對回傳與路徑。省略 --check 時重放各可執行函式 |

預設 --loop-bound 3、--recursion-bound 3、--batch-size 128、--examples 100、--timeout 90。逾時為單一執行命令的秒數。--examples 控制一般抽樣和每輪補測，固定算例與路徑求解的輸入另計。一般迴圈保留界限外缺口。可靜態辨認的 Python 固定序列與常數 range 另展開到長度，最多 256。不要將截斷當成不可達。

## 核定商業規則

自動尋找文件、測試、條件、欄位限制和副作用。候選規則只能產生假設。依據不足時先實測並彙整 QUESTIONS.md。使用者核定後，在專案外建立如下的決議檔，Q 編號來自 questions.json，每題可核定多條規則。

~~~json
{
  "Q-請替換為實際編號": [
    {"text":"同一編號只入庫一次","template":"idempotent"}
  ]
}
~~~

也可使用專案原有的 verify-logic.json，或文件單獨一行 `@verify {"target":"order.py::discount","text":"會員滿百折十","expect":"amount - 10 if member and amount >= 100 else amount"}`。這兩種標記專供已核定的獨立規則，須先核對來源確實有權定義本版業務行為。一般註解、既有測試及推導結果不會自行升格。目標可用「相對檔名::函式名」、「相對檔名::類別.函式名」或唯一識別碼。無法唯一定位時會列缺口。

- 每條規則提供 text。用 when 限定條件，用 expect 寫獨立預期，或用 assert 描述對 actual 的斷言。支援名稱、常數、加減乘、比較、布林、條件式、len。具體算例可讀取清單與字典欄位及使用 decimal。禁止載入模組與任意執行程式。
- 可提供 cases，例如 `[{"args":[100,true],"expect":90}]`。額外探測輸入使用 probes，例如 `[[99,true],[100,true],[101,true]]`。條件互斥、規則衝突及無法觀測的欄位須分開說明。
- 使用 template 時選一個經核定的模板。可參考 [模板實作](../scripts/invariants.py) 的參數與觀測格式。

| 模板 | 輸入與結果 |
|---|---|
| transfer | 期初餘額及異動量，指定 unit、from、to，核對 balances 和 entries |
| idempotent | 期初值、異動量、兩個交易編號，核對期末值與寫入次數 |
| transition | 狀態、事件，依 transitions 與 otherwise 核對結果 |
| rollback | 原值、新值、允許、失敗，核對回傳值及寫入次數 |
| permission | arg 指定授權旗標，核對 allow 或 deny |
| amount | arg 指定數值，factor、step、rounding 指定倍率、小數位與 half_up 或 half_even |
| length | arg 指定字串，依 min、max、unit 和 allow、deny 驗證，unit 可填 utf16 |
| unique | 驗證回傳清單或 field 指定清單的唯一性 |
| before | 兩個可比較時間，inclusive 指定是否包含到期時刻 |
| effects | 以 field 取得實際觀測的次數，逐項核對 counts |

## 如何解讀證據

記錄在 ~/.verify-code-logic/projects/ 下。每次驗證獨立保存 REPORT.md、COVERAGE.md、coverage.json、functions.json、contracts.json、環境版本、問題、反例、逐筆結果及 paths.sqlite3。可用 `SELECT fn, grouping, trace, state, detail FROM path WHERE state='OPEN'` 追未覆蓋路徑。不可達項目保留求解約束。函式下的 steps、targets、remote、assignments、effects 分別記錄程式區段、候選呼叫、遠端關聯、資料異動與副作用線索。

- 退出碼 1 代表有已確認錯誤，2 代表未驗證或暫停，3 代表規則待定或測試缺口，0 代表所列範圍符合。多狀態並列，優先順序為暫停、已確認、未驗證、待確認、測試缺口、符合。complete 僅表示本輪調度結束。
- 路徑依有序分支記錄，跨函式要求同次執行內有完整進出順序。分支全到達仍可能遺漏組合。可判定不可達的路徑從可達分母扣除，求解未知保留。解析失敗的檔案無法得知真實分母，必須同時閱讀 unresolved。
- 規則覆蓋率按至少核對一次的規則計數。商業預期覆蓋率按路徑計數，每條至少有一筆核定預期與實測結果可比對。已確認反例也計入覆蓋，規則有衝突的函式不計入分子。請另外核對同一路徑內的未驗證輸入與副作用。
- 僅對精確支援的純量型別、無狀態條件與回傳式報告 Z3 模型證明。其餘使用具體輸入和反例。跨語言映射、框架、DI、型別轉換與缺少的外部服務可能無法重現。只有測得的值可以當作產品證據。
- 自動入口支援可建置的獨立來源、純量參數、無參數建構、部分 JSON 物件、可辨認的函式和被呼叫的內部方法。JS fetch 到 Python 的字面路由使用合成 HTTP 轉接程式。無法自動還原的專案相依、資料庫、消息系統及動態派送須補原生入口。以[指定流程驗證](execution.md)補證，分開保留範圍。
- 變異使用受測決策或計算上的單一運算子，要求基準測試通過且至少一個受核定規則支持的正確觀測被改壞。支援 Python unittest、Node test、無外部相依的 Java 和 C# Test 開頭零參數方法。建置失敗與未知原因不可當成成功偵測。
