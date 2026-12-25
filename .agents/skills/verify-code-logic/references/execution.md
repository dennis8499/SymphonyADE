# 建模、實測與重放

## 目錄與命令

使用 Python 3.11 至 3.14。於專案根目錄執行 `python -I -B -X utf8 "<技能目錄>/scripts/logic.py" scan`。預設工作位於 `~/.verify-code-logic/projects/<代號>/`，由專案的絕對路徑區分。工作與檢查目錄都放在專案外。scan 只更新盤點，首次在預設 checks 目錄建立空帳。首次 run 於個人目錄準備專用環境，以 uv 或 pip 安裝有雜湊的鎖定版本。離線時可設 UV_OFFLINE=1，缺套件會列未驗證。

從[合成範例](../assets/demo/checks/ledger.json)了解輸入。為實際專案依下列格式另建內容。演練時在已解壓的 Skill 目錄執行下列命令，完整範例需要 Node.js 24 和 .NET 10 SDK 或含 net10.0 目標套件的相容 SDK。

~~~sh
python -I -B -X utf8 scripts/logic.py run --root assets/demo/project --checks assets/demo/checks
python -I -B -X utf8 scripts/logic.py status --root assets/demo/project --checks assets/demo/checks
python -I -B -X utf8 scripts/logic.py replay --root assets/demo/project --checks assets/demo/checks --check receive
~~~

## checks/ledger.json

- `version` 為 1。每個來源位置填 `{"path":"相對專案根目錄的檔名","quote":"檔內一行的原文片段"}`，重複時加從 1 起算的 line。使用 / 分隔路徑。可用來源及角色見 inventory.json。
- `rules` 每項列 id、text、kind（business、contract 或 transfer）和 basis。basis 是獨立來源位置，只採目前有效的 doc、config 或獨立 test。以實作推測的規則填 null。
- `checks` 每項有唯一的 Python 函式名 id、rule 編號、sources 產品來源位置清單、tests 測試斷言位置清單、adapter 名稱與非空 cases。每組算例形如 `{"args":[5,3,1,1],"expect":[8,1]}`。缺測試填空清單，明確漏驗填 gap 說明。額外 probes 為原始引數陣列的清單。沒有可信命令可省略 adapter，產品結果列未驗證。
- **分層。** contract 可加 layers，至少兩個不同來源。每個位置加要比較的同一組欄位，支援 type、required、default、enum、max_length。逐項從原文正規化，不確定時分開提問。腳本核對引文和長度數字，其他欄位的解讀需人工核實。有 max_length 時指定 length_arg 為第一筆固定算例的字串參數索引（從 0 起），會自動加上各上限和上限加一。其他差異的實測輸入用 probes 或 cases 表達。
- **移轉。** transfer 的 args[0] 是按單位和帳戶索引的期初整數餘額，期末結果要有 balances 及 entries。分錄依次為交易、單位、帳戶、有號整數異動量。拒絕時回傳原餘額和空分錄。每筆交易和單位需至少兩個帳戶且加總為零。從實際讀值與交易紀錄取得各欄，另核對正確對象和金額。

## 模型與獨立預期

若是已檢閱、無外部依賴或副作用的單檔 Python 純函式，可在該檢查加 `"python_source": "stock.py"`，同時在 sources 登錄原文位置。驗證器將該版原始碼複製為暫存的 subject.py，連同 checks 根目錄下的 Python 檔執行。在對應模型函式內 `import subject` 呼叫真實函式，Hypothesis 可直接縮減實作反例，CrossHair 可沿契約進入實作。預期函式仍須獨立，另用產品介面核對原始輸入。其他語言或需外部資源的函式，將可推理部分寫成 Python 模型，由產品介面驗證差異。

對每個檢查 f，在 [model.py](../assets/demo/checks/model.py) 寫有型別及 PEP 316 post 的純函式 f。需要簡化輸入時定義 encode_f(*args)，只轉換模型參數。每條 post 獨佔一行。CrossHair 只處理確定性的 Python 函式，投影後的符號值須由原始輸入策略另行驗證。

在 [properties.py](../assets/demo/checks/properties.py) 寫下列三項。使用固定版本 API、純函式、有限可解的約束及可序列化的引數，不在匯入時執行專案。
- `expected_f(*args)` 用獨立演算回傳 JSON 預期，和每一個固定算例比對。布林、數字、字串嚴格區分。
- `inputs_f()` 回傳產生 tuple 或 list 的 Hypothesis 策略，包含邊界與可重放的事件順序。預設最多 100 組有效生成範例。縮減模型失敗時可能額外呼叫。以 --examples 調整。
- `constraints_f()` 回傳名稱對應 (前提、性質、原始符號引數清單) 的字典。前提應可達，主張無反例只對該模型有意義。Z3 反例的引數需可直接重放。避免以純數學整數代替會溢位的實際運算。

## 產品介面與測試有效性

adapters 以名稱對應 argv 陣列和可選的 build 陣列，每筆皆使用獨立參數與相對路徑。{python} 代表啟動 CLI 的直譯器。所有程式與命令須先檢閱，連線或載入真實環境的工作不能靠暫存副本隔離。僅使用本機合成環境。每個引擎或命令預設 90 秒，可用 --timeout 指定。相依套件目錄不複製，若需要，從離線快取於副本準備。勿用會改寫專案原件的絕對路徑。

執行目錄是盤點檔案副本，額外將 checks/support 內容置於副本根目錄，禁止覆蓋原檔。每次呼叫從 stdin 接收 UTF-8 JSON，逐筆重置狀態，呼叫真實產品，從 stdout 依原順序回報觀測值。不可查閱預期值。範例見 [Python](../assets/demo/checks/support/bridge.py)、[TypeScript](../assets/demo/checks/support/bridge.mjs)、[C#](../assets/demo/checks/support/Program.cs)。

~~~json
{"check":"receive","cases":[{"id":0,"args":[5,3,1,1]}]}
~~~
~~~json
[{"id":0,"actual":[11,2]}]
~~~

關鍵流程用 mutation 檢查測試是否能發現錯誤。指定已登錄的產品 path、唯一的 before、替換後的 after、test 完整名稱、斷言 message 片段及測試 argv。在副本製造一個合理偏差，確認原版測試通過，且至少一個原本正確的觀測被改壞。依[範例](../assets/demo/checks/support/run_test.py)從測試框架實際結果取得單筆 JSON。通過時輸出 name、outcome=Passed 並退出 0。因指定斷言失敗時輸出 name、outcome=Failed、failure_kind=assertion、message 並退出 1。其他原因列未驗證。若變異後仍通過，列測試缺口。

## 結果

run 與 status 的退出碼按優先順序為 1 已確認差異、2 未驗證、3 待確認或測試缺口、0 列測範圍內未見差異。所有項目都保留在分次存放的 results.json。status 唯讀核對最新報告與輸入指紋。replay 對同版固定算例與反例重跑產品，回傳 0 表示重放一致，含已重現的錯誤。需要重新驗證模型與變異測試時使用 run。輸入或驗證器有變更須重新 run。

## 交付對話示例

依操作選用一則開場，附上實際查驗的版本、範圍與證據連結。完整診斷核對每項檢查的所有狀態，同一項可能同時有產品錯誤和測試缺口。

> **【Verify Code Logic｜05 診斷交付｜已完成】**
>
> 收貨診斷已完成。倉儲規則要求同一編號只入庫一次，庫存 5 件加 3 件後重送應為 8 件，兩次實測都得到 11 件。既有測試只核對次數，漏掉了庫存數量。建議先補上同編號重送的數量檢查，本次未修改產品。

> **【Verify Code Logic｜查詢上次結果｜已完成】**
>
> 上次報告與目前版本相符。同編號重送後，庫存預期為 8 件，上次報告記載兩次實測都是 11 件。這次只核對既有結果，沒有執行產品或重跑模型。

> **【Verify Code Logic｜重放指定案例｜已完成】**
>
> 已重放 `receive`。同編號重送後，庫存預期為 8 件，本次實測仍是 11 件，與上次相同。這次重現了原錯誤，沒有重新驗證模型或跑其他流程。

若版本不符，用「受阻」說明哪些結果已無法沿用與重新診斷的範圍。只要求查詢或重放時停在此處。
