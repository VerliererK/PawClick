# PawClick

PawClick 是 Windows 桌面自動化工具。用 Python 寫一個 `run()`，即可透過全域快捷鍵控制滑鼠、鍵盤、截圖和找圖。

## 執行

安裝 [uv](https://docs.astral.sh/uv/)，在專案根目錄執行下列指令。使用 Python 3.11 以上版本，建議使用 3.13。

```bash
uv sync --locked --extra app --python 3.13
uv run --no-sync python app.py
```

將腳本放在 `scripts/`。預設按 **F1** 開始或繼續、**F2** 暫停、**Esc** 停止。每個腳本可配置獨立的快捷鍵與循環設定。可用 `Ctrl+F1`、`Shift+F2`、`mouse.left`、`mouse.right` 和 `mouse.middle` 等按鍵。

從原始碼啟動時，工作目錄是腳本與設定的基準路徑。portable 模式使用 EXE 所在目錄，移動資料夾時請保留 `scripts/`、腳本所需的圖片和 `pawclick.json`。設定檔需要可寫入的目錄。

## 撰寫腳本

`scripts/auto_click.py` 每次執行點擊一次。啟用循環後會持續執行。

```python
from pawclick import click, sleep

def run():
    click()
    sleep(0.1)
```

按下開始時，PawClick 在獨立程序載入所選檔案一次。循環與暫停後繼續會沿用同一個模組。修改腳本後請先停止，再重新開始。只執行可信的檔案，腳本會繼承 PawClick 的系統權限。

- **暫停**會在下一個 PawClick 操作、`sleep()` 或 `checkpoint()` 生效。長迴圈請主動呼叫 `checkpoint()`。第三方阻塞呼叫和 `time.sleep()` 需要等到返回。
- **停止**會終止程序。不要依賴腳本中的 `finally` 儲存重要資料。父程序會嘗試釋放 PawClick 記錄的按鍵和滑鼠按鈕，無法追蹤其他套件自行送出的輸入。
- **循環**每次呼叫 `run()` 的間隔至少約 10 ms。建議依操作需求在腳本中加入等待。

## 找圖與等待

下例會在指定範圍內等候最多 5 秒。找到圖片時點擊中心，接著等待圖片消失。

```python
from pawclick import click_img, wait_img_disappear

def run():
    area = (100, 150, 600, 400)
    if click_img("confirm.png", region=area, timeout=5):
        wait_img_disappear("confirm.png", region=area, timeout=3)
```

圖片可以傳入路徑或 RGB NumPy 陣列。搜尋範圍 `region` 為 `(x, y, width, height)`。預設 `threshold=0` 需要完全相同，正值要求全圖 RGB 平均絕對誤差小於該值。縮小範圍通常比提高容許誤差更快。重複比對同一張圖片可在模組頂層用 `load_img()` 載入一次。

| API | 行為 |
|---|---|
| `pixel(x, y)`、`screenshot(region=None, monitor=1)` | 取得 RGB tuple 或 RGB 陣列。monitor 0 代表所有螢幕 |
| `find_img(frame, tile)` | 回傳圖片內的 `[[x, y]]` 或空清單，`find_all=True` 會依掃描順序列出全部結果 |
| `find_img_on_screen(tile)`、`find_img_on_window(tile)` | 回傳桌面座標。視窗搜尋只支援 Windows，無有效前景視窗時回傳空清單 |
| `wait_img(tile, timeout=5)` | 回傳第一筆左上角座標 `(x, y)`，逾時回傳 `None` |
| `wait_img_disappear(tile, timeout=5)`、`wait_pixel(x, y, (r, g, b), timeout=5)` | 條件成立回傳 `True`，逾時回傳 `False` |
| `click_img(tile, timeout=0)` | 點擊成功回傳 `True`，找不到時不移動也不點擊 |
| `move(x, y)`、`position()`、`click("left")` | 移動滑鼠、讀取位置、點擊 |
| `keypress("ctrl+c")`、`write("文字")` | 按下並放開組合鍵、逐字輸入 |
| `hold("shift", 1)`、`drag(x, y, duration=0.3)` | 按住指定秒數、從目前位置拖曳。暫停會提前放開 |

時間單位為秒。`wait_*` 預設持續等待，每 0.1 秒檢查一次。設定 `timeout=0` 僅檢查一次。建立在第三方套件上的腳本需要在同一個 Python 環境中提供相關依賴。

### 指定 Windows 視窗

`find_img_on_window()` 每次呼叫都會取得當下的前景 HWND，透過 Pillow 搜尋客戶區，不含標題列與邊框。傳入 `hwnd` 可以指定背景視窗，不會主動切換焦點。`screenshot()` 省略 `hwnd` 時與 `find_img_on_screen()` 一樣使用 MSS 擷取桌面。

```python
import ctypes
from pawclick import screenshot, find_img_on_window

hwnd = ctypes.windll.user32.FindWindowW(None, "目標視窗標題")
if hwnd:
    frame = screenshot(hwnd=hwnd)
    corner = screenshot((0, 0, 100, 50), hwnd=hwnd)
    hits = find_img_on_window("confirm.png", hwnd=hwnd)
```

- `screenshot(hwnd=...)` 的 `region` 以客戶區左上角為原點，不含標題列與邊框。超出範圍、指定其他螢幕或要求顯示游標會拋出 `ValueError`。
- `find_img_on_window(..., hwnd=...)` 仍回傳桌面座標。視窗被遮住時，桌面點擊會落在上層視窗。
- 視窗無效、最小化或擷取失敗時，截圖會拋出 `OSError`，搜尋會回傳 `[]`。部分程式可能提供黑畫面或停留在上一幀。

## 驗證

```bash
uv run --no-sync python -m unittest discover -s tests
uv run --no-sync python benchmarks/benchmark.py
```

Benchmark 使用合成 RGB 圖片與空腳本，回報五次執行的中位數，不會控制真實桌面。

程式的警告與錯誤會記錄在資料目錄的 `pawclick.log`，檔案達 512 KB 時會輪替，保留一份舊紀錄。

## 手動建置 Windows portable 版本

在 GitHub 開啟 **Actions → Windows portable → Run workflow**，選擇要建置的分支。首次使用前，`.github/workflows/portable.yml` 必須已經存在於預設分支。

同一次執行會在兩台 Windows x64 Runner 上分別建置。完成後，從執行頁面下方的 **Artifacts** 下載需要的 ZIP。

| 檔案 | 封裝方式 |
|---|---|
| `PawClick-nuitka-windows-x64.zip` | Nuitka Standalone |
| `PawClick-pyinstaller-windows-x64.zip` | PyInstaller Onedir |

將每個 ZIP 解壓到各自的資料夾，保留所有相依檔案，直接執行 `PawClick.exe`。不需在使用者電腦上安裝 Python。初次比較時，建議兩個版本都先使用內附的 `scripts/auto_click.py`。請只在適合連點的視窗按 F1。

每個建置工作都會執行測試，並將 ZIP 解壓至新路徑，透過 `PawClick.exe --self-test` 開啟視窗及執行暫存的找圖腳本。通過後才上傳該版本。Push、Pull Request 和 Tag 不會觸發打包，也不會自動發布 Release。
