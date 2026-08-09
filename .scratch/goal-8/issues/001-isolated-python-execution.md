# 001 — 隔離 Python 執行基座

**What to build:** 使用者能執行一段 Python 3.12 程式，並立即查看標準輸出、語法錯誤或例外訊息。每一次執行均在新的非 root、無網路、無主機掛載的隔離容器完成。

**Blocked by:** None — can start immediately.

**Status:** completed

- [x] 已登入使用者可從介面提交程式並查看執行結果。
- [x] 每次執行使用獨立容器，且容器無網路、無主機檔案、機密、資料庫或 Docker socket 存取權。
- [x] 語法錯誤、例外與 stdout/stderr 以可閱讀的結果回傳。
