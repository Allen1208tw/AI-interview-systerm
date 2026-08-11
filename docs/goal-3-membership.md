# Goal 3：會員與權限邊界

Goal 3 提供立即啟用的註冊、登入、可撤銷工作階段、唯一擁有者與會員狀態管理。系統不使用 SMTP、電子郵件驗證碼或忘記密碼信件；需要重設密碼時由擁有者在後台為一般會員執行。

## 首次設定

在 `.env` 設定下列值；正式環境不可沿用範例值：

- `AUTH_SECRET_PEPPER`：用密碼產生器建立的長隨機字串，用於驗證碼及工作階段雜湊。
- `SETTINGS_ENCRYPTION_KEY`：Fernet 金鑰。可執行 `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` 產生。
- `BOOTSTRAP_OWNER_EMAIL`：唯一擁有者的電子郵件。
- `BOOTSTRAP_OWNER_PASSWORD`：至少 8 個字元的初始強密碼。

第一次以擁有者帳號登入後，可在後台管理一般會員的狀態、密碼與永久刪除。請立即替初始擁有者設定安全且不重複的密碼。

## 帳號規則

- 密碼以 Argon2id 與唯一鹽值雜湊。
- 註冊每個來源 IP 在 15 分鐘內最多 10 次，每個信箱每小時最多 3 次。
- 工作階段使用不可預測的隨機 Token，資料庫只保存 Token 雜湊；Cookie 設為 `Secure`、`HttpOnly`、`SameSite=Strict`。
- 一般會員工作階段最長 30 天；擁有者不因閒置自動登出。登出、停用帳號、重設或變更密碼都會撤銷適用的舊工作階段；「撤銷所有工作階段」可讓所有裝置立即重新登入。
- Caddy 會覆寫用戶傳入的轉送標頭，再以 `X-Real-IP` 把實際來源交給 API；API 不信任用戶可自行提供的 `X-Forwarded-For`。

## 權限與隱私

擁有者可以查看會員的 ID、電子郵件、角色與狀態，並啟用、停用、重設一般會員密碼或永久刪除一般會員及其個人資料。敏感操作必須重新輸入擁有者目前密碼。管理 API 採欄位白名單，不提供履歷正文、面試回答或完整報告的讀取路徑。

## 驗證

安裝後端開發依賴與前端依賴後，在專案根目錄執行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify-goal-3.ps1
```

此入口會執行後端行為與安全測試、Ruff、mypy、前端測試、ESLint、正式建置與 Compose 契約。
