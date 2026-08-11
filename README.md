# AI 履歷分析與模擬面試系統

目前完成 Goal 1～10：Docker Compose 基座、會員與權限、履歷／職缺／GitHub 分析、模擬面試與程式實作題、共用 OpenAI Key 管理，以及報告、擁有者帳號管理與加密備份。Goal 11 正在進行第一版發布驗收。

Goal 2 的操作方式見 `docs/goal-2-security.md`；Goal 3 的首次擁有者、秘密產生與帳號規則見 `docs/goal-3-membership.md`。
第一版發布前請完成 `docs/goal-11-release-checklist.md` 與 `docs/goal-11-acceptance-matrix.md`；已完成的自動驗收結果見 `docs/goal-11-release-record.md`。

## 必要條件

- Windows 10／11 或 Windows Server。
- 已啟動且可使用 Linux 容器的 Docker Desktop。
- 本機開發與完整驗證另需 Python 3.12、Node.js LTS 與 npm。
- 連接埠 `443` 未被其他程式占用。

## 建立本機環境設定

在專案根目錄執行：

```powershell
Copy-Item .env.example .env
```

編輯 `.env`，將下列兩個提示值換成兩組不同、足夠長且隨機的密碼：

- `MYSQL_PASSWORD`
- `MYSQL_ROOT_PASSWORD`

並依 `docs/goal-3-membership.md` 設定帳號雜湊 pepper、設定加密金鑰及初始擁有者帳號。

`DATABASE_URL` 內 `ai_interview:` 後方的密碼必須與 `MYSQL_PASSWORD` 完全相同。例如：

```dotenv
MYSQL_PASSWORD=<應用程式密碼>
MYSQL_ROOT_PASSWORD=<不同的 root 密碼>
DATABASE_URL=mysql+pymysql://ai_interview:<應用程式密碼>@mysql:3306/ai_interview
```

`.env` 已被 Git 忽略，不要把密碼貼入提交、Issue 或日誌。

## 更換主機或還原部署

程式碼可以直接從 GitHub 重新取得；`.env`、資料庫備份與 Caddy 的本機憑證不應提交到 Git。建議依下列順序遷移：

1. 在新主機安裝 Docker Desktop（Linux containers），再 `git clone` 專案。
2. 以 `.env.example` 建立新的 `.env`，填入新主機的 `APP_ADDRESS`、資料庫密碼與其他必要設定。
3. 若要保留既有使用者帳號，請透過安全管道保留原本的 `AUTH_SECRET_PEPPER`；否則既有密碼無法驗證。資料庫若一併移轉，`MYSQL_PASSWORD`、`MYSQL_ROOT_PASSWORD` 與 `DATABASE_URL` 也必須和匯出的資料庫一致。
4. 為新主機產生新的 `SETTINGS_ENCRYPTION_KEY`。舊主機資料庫中的共用 OpenAI Key 會因此無法讀取，這是預期的安全行為；登入擁有者帳號後，從「後台安全設定」重新驗證並儲存 API Key。現有 GitHub 連線若使用舊加密資料，請重新連結。
5. 若要還原 Goal 10 的業務資料備份，先啟動服務並以擁有者登入「後台／加密備份與安全還原」執行；還原不會帶回帳號密碼、OpenAI Key 或 GitHub 授權。不要以舊資料庫檔案覆蓋正式服務。
6. 新主機第一次用 HTTPS 前，重新信任該主機 Caddy 產生的本機根憑證。不要複製舊主機的私有憑證檔案。

`OPENAI_API_KEY` 不需要寫入 `.env`。共用 Key 只可由擁有者在網站後台設定，前端與 Git 都不會取得原始 Key。

## 啟動與檢查

建置並等待五個服務就緒：

```powershell
docker compose up --build --wait
```

啟動並完成 Goal 2 的根憑證信任後，可開啟：

- 首頁：`https://<APP_ADDRESS>/`
- 完整健康狀態：`https://<APP_ADDRESS>/api/v1/health`
- API 存活狀態：`https://<APP_ADDRESS>/api/v1/health/live`

完整健康狀態中的 `database`、`redis` 與 `worker` 都應顯示 `ok`。存活端點不依賴資料庫或 Redis，可用來判斷 API 程序本身是否仍在執行。

## 安全停止

```powershell
docker compose down
```

此命令停止並移除容器與網路，但保留 MySQL、Redis 的具名資料卷。若確定要刪除本機資料，才另行評估移除資料卷；一般停止不需要這麼做。

## 完整驗證

先確認 `.env` 已建立，再執行單一驗證入口：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify-goal-1.ps1
powershell -ExecutionPolicy Bypass -File scripts/verify-goal-3.ps1
powershell -ExecutionPolicy Bypass -File scripts/verify-goal-11.ps1
```

Goal 11 驗證入口會依序執行後端測試、60 組品質基準結構檢查、Ruff、mypy、前端測試、ESLint、前端建置與 Compose 設定驗證。它不會建立或修改 `.env`，也不會啟動長駐服務；跨裝置的人工驗收請依 `docs/goal-11-acceptance-matrix.md` 執行。

實際服務冒煙驗證：

```powershell
docker compose up --build --wait
Invoke-WebRequest http://127.0.0.1:5173 -UseBasicParsing
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health | ConvertTo-Json -Depth 4
docker compose down
```

## 常見問題

### Docker 指令不存在

安裝或啟動 Docker Desktop，重新開啟 PowerShell，確認 `docker version` 與 `docker compose version` 都能成功執行。

### Docker daemon 無法連線

確認 Docker Desktop 已啟動且使用 Linux 容器。若剛啟動，等候狀態列顯示引擎就緒後再試。

### 連接埠已被使用

使用 `Get-NetTCPConnection -LocalPort 5173,8000` 找出占用者，安全停止該程式後重試。Goal 1 不應改成對外網卡綁定以避開衝突。

### MySQL 一直不健康

確認 `.env` 的兩組密碼都不是範例提示值，且 `DATABASE_URL` 使用與 `MYSQL_PASSWORD` 相同的應用程式密碼。可用 `docker compose logs mysql` 查看啟動錯誤。

### 首頁顯示部分服務異常

執行 `docker compose ps` 與 `docker compose logs api worker redis mysql`，依健康端點指出的元件檢查。worker 正常時會定期在 Redis 寫入具期限的心跳鍵。
