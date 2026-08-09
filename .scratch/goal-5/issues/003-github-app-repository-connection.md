# 003 — 建立 GitHub App repository 連結管理

**阻塞者：** 001

## 目的

使用 GitHub App（非 OAuth App）讓使用者只授權選取 repository 的 metadata 與 contents 唯讀權限。

## 範圍

- GitHub App 安裝／回呼流程、安裝狀態與已授權 repository 清單。
- 安全保存必要的連結識別資訊；不保存或回傳可用於瀏覽原始碼的 token。
- 個人設定中的 repository 連結、移除與解除安裝 API。
- 解除連結時，讓使用者選擇是否連同既有匹配結果一併刪除；保留結果標記為已解除且不可更新證據。

## 不包含

- 讀取檔案、證據萃取、分析或前端介面。

## 驗收條件

- 使用者只能管理自己安裝的 GitHub App 與 repository。
- App 權限設定只請求 repository metadata 與 contents 唯讀權限，且可限於使用者選取 repository。
- 解除連結後不可再建立新快照；保留的結果正確標記。
- 任何 API 回應與日誌均不輸出 token。
