# AI 履歷分析與模擬面試系統

目前完成 Goal 1～3：Docker Compose 基座、Caddy 私有 CA 的區域網路 HTTPS 入口，以及電子郵件會員、可撤銷工作階段、SMTP 與唯一擁有者權限邊界。

Goal 2 的操作方式見 `docs/goal-2-security.md`；Goal 3 的首次擁有者、秘密產生、SMTP 與帳號規則見 `docs/goal-3-membership.md`。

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
```

腳本依序執行後端測試、Ruff、mypy、前端測試、ESLint、前端建置與 Compose 設定驗證。成功時最後輸出 `Goal 1 驗證通過`。腳本不會建立或修改 `.env`，也不會啟動長駐服務。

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
