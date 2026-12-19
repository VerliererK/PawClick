# PawClick 專案工作規範

## 編譯與打包

- **不需要本地編譯。** 不在本機安裝 C++ 工具鏈、執行跨平台編譯或打包 EXE。
- Windows x64 portable 版本只在 GitHub Actions 的 Windows Runner 建置。從 **Actions → Windows portable → Run workflow** 手動觸發 `.github/workflows/portable.yml`。
- 同一次執行會分別用 Nuitka Standalone 和 PyInstaller Onedir 建置、驗證並上傳 ZIP。維持手動觸發，不自動發布 Release。
- 本機可執行 Python 測試和 workflow 語法檢查。Windows EXE 的驗證結果以 Windows Runner 實際執行為準。

## 開發與溝通

- 使用繁體中文（zh-TW）溝通。程式碼、識別字、CLI 指令與技術術語保留原文。
- 保持實作簡單，測試聚焦關鍵行為，不必為向後相容增加額外設計。
- 每完成一個階段，執行相關檢查並獨立 commit。

## Commit message

- 每次提交前執行 `git log -10 --oneline`，比對近期用詞與 scope，確認標題符合 Conventional Commits。
- 標題使用 `type(scope): description`。跨模組或無明確 scope 時可用 `type: description`，不可省略 type。
- type 使用小寫，例如 `fix`、`feat`、`docs`、`ci`、`refactor`、`perf`、`test`。description 使用英文，以小寫原形動詞開頭，句尾不加句點。
- 範例為 `fix(ui): distinguish completed runs from manual pauses` 和 `docs: document commit message conventions`。

## Python

- 專案開發使用 uv 管理專案內的 `.venv`，不直接使用全域 Python interpreter。
- 禁止全域安裝套件或使用 `pip install --user`。一次性工具使用 `uv run --with <pkg> ...`。
- 在專案根目錄執行 `uv sync --locked --extra app --python 3.13` 同步環境，使用 `uv run --no-sync python -m unittest discover -s tests` 執行測試。

## Playwright 與 Claude

- 不執行 `playwright install`，也不下載 Playwright 隨附的瀏覽器。
- 呼叫 `claude` 時不指定模型參數。忽略模型名稱相關警告，耐心等待回應。
