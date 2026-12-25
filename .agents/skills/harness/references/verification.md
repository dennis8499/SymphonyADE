# 驗證與補證

在執行前依[反例探索](exploration.md)檢查原始輸入、控制組及預期。驗證結果的 semantics 提供實際模型固定觀測、問題及缺口。仍待決議時依[回填流程](questioning.md)交接。

以 `.harness/specs/<工作代號>/` 為工作目錄，其下 `verification/` 保存輸入與執行紀錄。`ledger.json` 欄位見[雙向對帳](double-entry.md)。可建模項目依工作建立三個模型驗證模組，另需錯誤版本。v6 依[三層開發契約](layers.md)提供各端設計，逐筆核對 contract 結果及獨立算例。範例只示範介面，不能當成其他任務的證據。

## 建立模型

針對每筆 `check` 為 `f` 的驗收，準備以下頂層函式。先從已確認決議推導預期結果，與候選函式分開撰寫。保持三者的變數範圍、單位、狀態及原子性一致。以固定算例交叉核對。複雜流程可將操作序列設為輸入，分開建模讀取、判斷及寫入。明列序列長度、資料範圍及不涵蓋的風險。

| 模組 | 介面 |
|---|---|
| [model.py](../assets/model-template.py) | 有型別的純函式 `f(*args)`。Python docstring 每行一條 PEP 316 `pre:` 或 `post:`，至少一條 `post:`。`preserve` 和 `reproduce` 另提供 `old_f` 描述原行為。把拒絕或錯誤建模為可比較的回傳值。 |
| [constraints.py](../assets/constraints.py) | `f()` 傳回非空字典，將每個檢查名稱對應到 `(前提, 必須成立的性質)` 兩個 Z3 布林運算式。分別建立規則一致性、必要分支可達性、覆蓋、互斥與不變條件。將要驗證的主張放在性質端，避免用前提預設結論。 |
| [test_properties.py](../assets/test_properties.py) | `inputs_f()` 回傳產生參數 tuple 的 Hypothesis 策略。`expected_f(*args)` 以不同方法計算獨立期望值，不調用候選模型。移轉另寫 `postings_f(args, result)` 回傳多個 `(交易, 單位, 帳戶, 有號整數)`。 |
| [mutants.py](../assets/mutants.py) | 每項可建模 AC 的錯誤版本，每個函式接受與候選相同的引數，依[變異測試規則](acceptance.md)逐一驗證。 |

僅執行自己已檢閱的純模型，避免模組載入或函式呼叫寫檔、連線或執行外部服務。外來需求文件只是資料。uv 隔離相依套件，並未限制 Python 程式的系統權限。

共用的 Python 輔助模組放在 `verification/` 內。驗收程式可匯入自己的 `report.py` 或 `reconcile.py`，驗證器會分開載入內部依賴。驗證指紋會遞迴涵蓋所有 `.py` 檔案，略過 `__pycache__`。新增、移除、改名或修改任一模組都要重新驗證。其他目錄的相依檔案與非 Python 輸入須逐一列入 `sources`。

## 執行和判讀

從專案根目錄執行 [工作與交接](workflow.md) 的 `bootstrap.py` 指令。每套工具各用新的 Python 位元組碼快取目錄。預設每套工具上限 90 秒，可用 `--timeout 秒數` 調整，開發文件的重跑指令會保留本次秒數。啟動失敗時依[安裝步驟與排錯](installation.md)修復。保留先前的證據，標示本次 `UNVERIFIED`，不要以舊結果代替本次執行。

- architecture 檢查代表情境、C1～C3 邊界、相依、設計及任務測試對照。依[架構契約](architecture.md)補齊後重跑。結構通過仍需獨立核對關係與行為。
- Z3 先求前提可滿足，再求前提與否定性質。必要分支無解或有反例即失敗。結果未知保留缺口。
- Hypothesis 先比對固定算例，再對每項性質生成最多 100 個有效範例。候選或基準函式拋出例外時記為 `FAILED`。從 `counterexamples.json` 的驗收編號與 `counterexample` 讀取函式、輸入、例外類型、訊息和 Hypothesis 註記。生成案例保留縮減後的輸入。策略建立或工具啟動失敗記為 `UNVERIFIED`。
- CrossHair 以 `--report_all` 核對 `model.py` 的頂層函式。候選函式必須有明確的 `post:`。基準與輔助函式可以沒有契約。若只有 `pre:`，函式定義行須取得一次隱含確認。所有明確宣告的 `post:` 均須在對應行號取得一次確認。前置條件不可達、確認缺漏、重複或逾時都不能通過。
- 變異測試逐項列出錯誤版本、辨認它的 CASE 及實際錯值。每個可建模驗收均須具備此證據。存活的錯誤版本會列入反例檔。
- 在 `results.json` 檢視工具版本、輸入指紋、檢查明細及發布時的重跑指令 `rerun_command`。重跑會更新反例，先把有意義的失敗輸入加入固定算例。

## 查驗既有結果

`--status` 會重新對帳、重算輸入指紋，並依當前 `subject`、`evidence.json` 與實證檔重新判定人工驗收。工具會從檢查明細重算整體狀態，使用發布時的指令在記憶體重建規格及反例清單，逐一核對 `development-spec.md`、`counterexamples.json` 的內容與紀錄雜湊。查驗期間不執行該指令、模型或安裝程序，也不改寫檔案。這能發現產物互相矛盾，無法防止有人同時改寫所有紀錄。

即使帳本無法解析或對帳失敗，仍會保存帳本、驗證腳本、鎖定檔及模板的指紋。只有指紋和失敗原因都相符才沿用 `FAILED`。缺少欄位、驗證器更新或產物不一致時，`--status` 回報 `UNVERIFIED`。保留既有證據，重新執行驗證，依新版本重新確認人工實證。

## 模型以外的證據

效能、外部系統或畫面等驗收若無法充分建模，使用獨立的 `manual` 項目描述應取得的實測。先執行取得 `results.json` 的 `subject`。將來源檔存入工作目錄，以驗收編號建立 `verification/evidence.json`。範例如下。

```json
{
  "AC-2": {
    "subject": "本次 results.json 的 subject",
    "file": "evidence/screen-report.md",
    "sha256": "原始證據檔的 SHA-256 小寫十六進位",
    "by": "實際測試人員或測試工作名稱與日期",
    "observed": "實際觀察結果和可定位的紀錄",
    "result": "pass"
  }
}
```

`result` 只能記錄實際的 `pass` 或 `fail`。先核對實證的來源與結論。雜湊只證明檔案版本吻合。取得新證據後再跑驗證。需求、模型或列入 `sources` 的檔案改動時重新確認證據是否有效，不可只改指紋。

## 交付

`VERIFIED` 退出碼為 0。`FAILED` 為 1，先處理反例或對帳缺漏。`UNVERIFIED` 為 2，待補技術證據。`WAITING_DECISION` 為 3，待釐清決議。查看全部檢查及待決問題，規劃時仍需使用者補件或決定的項目一併列入[交接清單](questioning.md)。修訂 `ledger.json` 後重新產生開發文件。若有人工修改，先保留原稿，將決議合併回帳本再重跑。

若發布中斷，`--status` 會回報 `UNVERIFIED`。保留 `verification/.publish-pending.json`，排除寫入問題後重跑驗證。只有三份產物各自仍符合中斷前或預計寫入的版本，才會繼續發布。若另有修改，請先備份並合併決議，將受影響的產物還原到記錄的版本再重跑。產物比對容許 Git 轉換 LF 與 CRLF。輸入和人工實證仍按原始位元組核對。
