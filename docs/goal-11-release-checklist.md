# Goal 11 發布與跨裝置驗收清單

這份清單給首次發布的擁有者使用。先在伺服器完成「伺服器端」，再請一台 Windows 電腦完成「使用者端」。第一版不支援 macOS 驗收。不要在這個過程中貼出 `.env`、API Key 或密碼。

## 伺服器端（Windows）

1. 依 [README](../README.md) 建立 `.env`，設定資料庫密碼、`AUTH_SECRET_PEPPER`、`SETTINGS_ENCRYPTION_KEY` 與初始擁有者。
2. 執行 `docker compose up --build --wait`，確認健康狀態中的 database、redis、worker 都是 `ok`。
3. 執行 `powershell -ExecutionPolicy Bypass -File scripts/verify-goal-11.ps1`。
4. 以擁有者登入後台，設定並測試共用 OpenAI Key；建立一次加密備份，確認備份清單出現記錄。
5. 執行 `powershell -ExecutionPolicy Bypass -File scripts/export-caddy-root-cert.ps1`，把根憑證交給受控的使用者端裝置。

## 使用者端（Windows）

1. 在「受信任的根憑證授權單位」匯入 `caddy-root.crt`。
2. 開啟 `https://<APP_ADDRESS>/`，確認瀏覽器沒有憑證警告。
3. 註冊一般會員、登入、建立履歷與選取 Python 職缺。
4. 連結 GitHub App 的測試 repository，完成分析、模擬面試與 PDF 報告下載。
5. 在 [核心驗收矩陣](goal-11-acceptance-matrix.md) 記錄 E07 的日期、裝置與結果。

## 發布判定

只有在自動化發布驗證通過、E07 有成功紀錄，且未留下未說明的高風險失敗時，才能標示 Windows 第一版為可發布。macOS 是本版明確排除的支援範圍。
