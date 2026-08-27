# AI 履歷分析與模擬面試系統

一套以 Python 軟體工程職缺為核心的求職輔助系統。使用者可管理履歷、搜尋與匯入職缺、連結 GitHub 專案、取得 AI 分析結果，並進行含程式題的模擬面試；擁有者可集中管理 API Key、會員與加密備份。

> 第一版定位為 Windows 私有區網部署。跨網路公開存取（例如 Cloudflare Tunnel）尚未啟用。

## 功能一覽

- 履歷版本管理與職缺搜尋／匯入。
- AI 履歷與職缺比對：必要技術、關鍵門檻、匹配程度與改善建議。
- GitHub App 連結與專案證據分析；結果會保留使用過的 repository。
- 15／30／45 分鐘模擬面試：依職缺設計情境題、即時倒數、追問、程式實作題與結果評分。
- 固定分析報告、與前一版差異比較及繁體中文 PDF 下載。
- 擁有者後台：會員管理、重設／刪除會員、共用 OpenAI Key 管理、加密業務資料備份與還原。
- Docker 隔離的 Python 程式執行環境，具網路、時間、記憶體與輸出限制。

## 技術棧

| 類別 | 技術 |
| --- | --- |
| 前端 | React 19、TypeScript、Vite、Vitest、ESLint |
| 後端 | Python 3.12、FastAPI、SQLAlchemy、Pydantic |
| 資料與背景工作 | MySQL 8.4、Redis 7、Worker |
| AI 與整合 | OpenAI Responses API、GitHub App |
| 文件與報告 | ReportLab（PDF） |
| 部署與安全 | Docker Compose、Caddy HTTPS、Fernet 加密、Argon2 密碼雜湊 |
| 程式題沙箱 | Docker 隔離容器、唯讀檔案系統、禁止網路 |

## 系統需求

- Windows 10／11 或 Windows Server。
- Docker Desktop，且已切換至 **Linux containers**。
- 對外提供服務的主機需保留 TCP `443`。
- 需要 AI 分析時，擁有者須具備 OpenAI API Key。
- 需要 GitHub 專案分析時，須建立 GitHub App。

本機開發與完整驗證另需 Python 3.12、Node.js LTS 與 npm。

## 快速啟動

### 1. 取得程式碼與建立設定

```powershell
git clone https://github.com/Allen1208tw/AI-interview-systerm.git
cd AI-interview-systerm
Copy-Item .env.example .env
```

編輯 `.env`，至少設定下列項目：

```dotenv
# 此主機的固定區網 IPv4，例如 192.168.1.101
APP_ADDRESS=192.168.1.101

MYSQL_PASSWORD=<隨機應用程式資料庫密碼>
MYSQL_ROOT_PASSWORD=<另一組隨機 root 密碼>
DATABASE_URL=mysql+pymysql://ai_interview:<與 MYSQL_PASSWORD 相同>@mysql:3306/ai_interview

AUTH_SECRET_PEPPER=<長且隨機的字串>
SETTINGS_ENCRYPTION_KEY=<Fernet 金鑰>
BOOTSTRAP_OWNER_EMAIL=<初始擁有者信箱>
BOOTSTRAP_OWNER_PASSWORD=<初始擁有者密碼>
```

產生 Fernet 金鑰：

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

`MYSQL_PASSWORD`、`MYSQL_ROOT_PASSWORD`、`AUTH_SECRET_PEPPER` 與 `SETTINGS_ENCRYPTION_KEY` 都必須使用不同且不可猜測的值。`.env` 不可提交至 Git。

### 2. 啟動服務

```powershell
docker compose up --build --wait
```

開啟 `https://<APP_ADDRESS>/`，例如 `https://192.168.1.101/`。

首次使用時，Caddy 會建立本機 HTTPS 根憑證。將憑證匯出：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/export-caddy-root-cert.ps1
```

把產生的 `certs/caddy-root.crt` 匯入每台受控 Windows 裝置的「受信任的根憑證授權單位」，再重新開啟網站。

### 3. 檢查服務狀態

- 完整健康狀態：`https://<APP_ADDRESS>/api/v1/health`
- API 存活狀態：`https://<APP_ADDRESS>/api/v1/health/live`

完整健康狀態中的 `database`、`redis` 與 `worker` 應為 `ok`。

安全停止服務：

```powershell
docker compose down
```

此指令保留 MySQL、Redis 與備份資料卷，不會刪除使用者資料。

## 首次管理設定

### 擁有者帳號

第一次啟動會依 `.env` 的 `BOOTSTRAP_OWNER_EMAIL` 與 `BOOTSTRAP_OWNER_PASSWORD` 建立初始擁有者。登入後可在「擁有者後台」管理會員、重設會員密碼或永久刪除會員及其個人資料。

### OpenAI Key

不要把 `OPENAI_API_KEY` 寫進 `.env`。登入擁有者帳號後，在「後台安全設定」輸入目前密碼與 API Key，再使用「驗證並儲存」。Key 會加密保存，前端、Git 與一般會員都無法讀取原始值。

### GitHub App

建立 **GitHub App**（不是 OAuth App），只授予 repository metadata 和 contents 的唯讀權限，並設定：

```dotenv
GITHUB_APP_ID=<App ID>
GITHUB_APP_SLUG=<App slug>
GITHUB_APP_PRIVATE_KEY=<GitHub App PEM 私鑰，以單行 \n 表示換行>
```

GitHub App 的 callback URL 必須是部署網址首頁（前端會把 GitHub 回傳資料交給後端）：

```text
https://<APP_ADDRESS>/
```

完整步驟請見 [GitHub App 設定說明](docs/github-app-setup.md)。

## 使用說明

1. 註冊一般帳號並登入，或以擁有者帳號登入後管理會員。
2. 上傳／貼上履歷，建立履歷版本。
3. 搜尋職缺或匯入職缺內容，選定目標職缺。
4. 可選擇連結 GitHub，勾選要納入分析的 repository。
5. 在職缺頁按「開始分析」，查看匹配分數、必要技術、關鍵門檻與改善建議。
6. 由分析結果開始模擬面試，選擇 15／30／45 分鐘；程式題會穿插在面試流程中。
7. 面試結束後查看能力評估、問答與程式題結果；可建立固定報告、與前一版比較並下載 PDF。

## 備份與主機遷移

擁有者可在後台建立與還原加密業務資料備份。備份包含履歷、職缺、分析、面試及報告；不包含帳號密碼、登入 Session、OpenAI Key 或 GitHub 授權。

換主機時：

1. 在新主機 clone 專案並重新建立 `.env`。
2. 若要保留原帳號登入能力，安全地保留原本的 `AUTH_SECRET_PEPPER`。
3. 使用新的 `SETTINGS_ENCRYPTION_KEY`；登入擁有者帳號後重新設定 OpenAI Key。
4. 重新設定 GitHub App 回呼網址與使用者 GitHub 連結。
5. 啟動後由擁有者後台還原業務資料備份。

請勿直接覆蓋正式資料庫，也不要複製舊主機的 Caddy 私有憑證。

## 驗證與開發

完整驗證：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify-goal-1.ps1
powershell -ExecutionPolicy Bypass -File scripts/verify-goal-3.ps1
powershell -ExecutionPolicy Bypass -File scripts/verify-goal-11.ps1
```

前端本機開發：

```powershell
cd frontend
npm install
npm run dev
```

後端測試：

```powershell
cd backend
pytest -q
```

## 疑難排解

| 狀況 | 建議處理 |
| --- | --- |
| Docker 無法連線 | 確認 Docker Desktop 已啟動且使用 Linux containers。 |
| 無法開啟網站 | 確認 `APP_ADDRESS` 是本機固定 IPv4、443 未被占用，並檢查 `docker compose ps`。 |
| 瀏覽器顯示憑證警告 | 匯入 Caddy 產生的 `certs/caddy-root.crt` 後重開瀏覽器。 |
| GitHub 無法連結 | 檢查 GitHub App callback URL、App ID、slug 與私鑰格式是否和 `.env` 一致。 |
| AI 無法分析 | 以擁有者登入，確認後台的共用 OpenAI Key 顯示已設定且驗證成功。 |
| 資料庫無法啟動 | 確認 `DATABASE_URL` 的應用程式密碼與 `MYSQL_PASSWORD` 完全相同。 |

## 相關文件

- [安全與 HTTPS 說明](docs/goal-2-security.md)
- [會員與帳號管理](docs/goal-3-membership.md)
- [GitHub App 設定說明](docs/github-app-setup.md)
- [Goal 11 發布檢核表](docs/goal-11-release-checklist.md)
- [Goal 11 驗收矩陣](docs/goal-11-acceptance-matrix.md)
