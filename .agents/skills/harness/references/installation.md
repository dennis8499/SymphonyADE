# 自動安裝與修復

在**目標專案根目錄**啟動。先確認技能所在位置，用該目錄內的 `scripts/bootstrap.py`。專案版範例使用 `.agents/skills/harness`。若從個人技能目錄載入，請改用實際的絕對路徑，保留目標專案作為目前目錄。

## 選擇直譯器

按順序測試可用的指令。確認實際版本為 Python 3.11 至 3.14，優先 3.14。只找到可執行檔路徑還不夠，Windows 可能只提供商店捷徑。請從工作區外的可信 Python 啟動。

| 平台 | 版本檢查 | 兩種工具都缺少時 |
|---|---|---|
| Windows PowerShell | `py -3.14 --version`、`python --version`，或 `py --list-paths` 找其他相容版本 | 用 [Python 官方下載頁](https://www.python.org/downloads/windows/) 安裝 3.14，重新開啟終端機，確認 `py -3.14 --version`。 |
| macOS | `python3.14 --version` 或 `python3 --version` | 從 [Python 官方下載頁](https://www.python.org/downloads/macos/) 安裝 3.14，確認 `python3.14 --version`。 |
| Linux | `python3 --version` 或 `python3.14 --version` | 由發行版套件管理器安裝相容的 Python 及 venv。Debian 或 Ubuntu 可用 `sudo apt install python3 python3-venv`，安裝後確認版本。 |

若沒有相容的 Python 但 `uv --version` 可用，讓 [uv 取得 Python](https://docs.astral.sh/uv/guides/install-python/)。以下只在準備環境或執行驗證時使用。可將 `--setup-only` 換為工作目錄。

```sh
uv run --no-project --python 3.14 python -I -B .agents/skills/harness/scripts/bootstrap.py --setup-only
```

若 Python 和 uv 都無法啟動，提供上表中符合當前平台的安裝步驟。保留未完成的工作，待使用者安裝 Python 後自動續接。唯讀查詢限用已有 Python，不下載直譯器。

## 執行與重跑

一般驗證只需要一條指令。以下假設 `python` 是已確認可用的直譯器，可改成 `py -3.14` 或 `python3`。不必啟用環境。把 `order-cancel` 改成實際工作代號。

```sh
python -I -B .agents/skills/harness/scripts/bootstrap.py .harness/specs/order-cancel
```

只準備環境時使用第一條，第二條唯讀檢查已保存的驗證結果。`--status` 不安裝套件、不建立目錄，也不執行任何模型。`--timeout` 以秒設定每套引擎的執行上限。

```sh
python -I -B .agents/skills/harness/scripts/bootstrap.py --setup-only
python -I -B .agents/skills/harness/scripts/bootstrap.py --status .harness/specs/order-cancel
```

首次啟動使用標準庫 `venv` 在使用者家目錄的 `.harness/environments` 下建立專用環境，在其中以 pip 安裝指定版本 uv。環境依專案、Python 與鎖定檔區分。v6 預覽或匯入 PDF 也會先準備環境，以鎖定的 pypdf 擷取文字。啟動程式以 `uv export --locked` 讀取 `verify.py.lock`，把帶有雜湊的完整清單交給 `uv pip install --require-hashes`。工作區內的舊環境會保留且不會執行。技能更新時保留完整鎖定檔，不複製虛擬環境。

只有安裝 uv 的 pip 子程序會停用 `pip.ini`、`pip.conf` 及自訂 `PIP_CONFIG_FILE`，避免設定檔將安裝位置導向其他目錄。安裝後會檢查 uv 執行檔的位置及版本。若企業套件來源或代理只寫在設定檔中，請先依組織規定設定 `PIP_INDEX_URL`、`HTTPS_PROXY` 等環境變數，並為 uv 配置相同的套件來源。`UV_OFFLINE=1` 時 pip 也會停用索引。

`READY` 表示環境可用，後方為專用直譯器的完整路徑。正式規格仍需要[完成驗證](verification.md)。後續重跑先核對鎖定版本、套件相依性及實際匯入，環境齊全時可離線使用。

Windows 的使用者家目錄須保有僅授權使用者及系統管理員寫入的 ACL。若家目錄為共用位置，請先由管理員確認權限。

## 安裝失敗時

- **無法建立 venv 或 pip**　確認目前直譯器支援 `venv` 和 `ensurepip`。Linux 安裝對應版本的 venv 套件，例如 `python3.12-venv`。已有 uv 時也可用上方 uv 指令啟動。
- **網路、代理或套件來源錯誤**　先檢查對 PyPI 或組織套件站的存取權。允許下載後重跑原指令。完整的專用環境支援離線重跑，只有部分套件時仍可能需要下載。無法連線又缺少套件時，記錄缺口。
- **目錄無法寫入**　確認使用者家目錄和宿主權限。專用目錄若為連結或缺少技能建立的識別標記，先確認歸屬並保留原資料。
- **套件異常**　重跑會修復缺少或版本不符的套件。匯入失敗時會嘗試一次重新安裝。當已標記的直譯器損壞時，原目錄會另存為 `<環境識別碼>.broken-<時間戳>`。若系統正在使用舊直譯器，關閉相關程序，改用外部相容 Python 重跑。
- **鎖定檔不符**　確認技能腳本和鎖定檔來自同一版本，還原成套檔案後重跑。不要手動略過雜湊檢查。

尚未成功初始化時回報 `UNVERIFIED`，附上失敗階段與對應修復方式。成功後以相同工作代號接續驗證。
