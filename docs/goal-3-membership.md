# Goal 3：會員、電子郵件與權限邊界

Goal 3 提供電子郵件註冊、六位數驗證碼、登入、忘記／變更密碼、可撤銷工作階段，以及唯一擁有者的 SMTP 與會員狀態管理。

## 首次設定

在 `.env` 設定下列值；正式環境不可沿用範例值：

- `AUTH_SECRET_PEPPER`：用密碼產生器建立的長隨機字串，用於驗證碼及工作階段雜湊。
- `SETTINGS_ENCRYPTION_KEY`：Fernet 金鑰。可執行 `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` 產生。
- `BOOTSTRAP_OWNER_EMAIL`：唯一擁有者的電子郵件。
- `BOOTSTRAP_OWNER_PASSWORD`：至少 12 個字元的初始強密碼。

第一次以擁有者帳號登入後，在「系統管理／電子郵件服務」輸入一般 SMTP 服務資料與目前的擁有者密碼。系統必須成功寄出測試信才會開放新會員註冊。SMTP 密碼只會顯示為「已設定」，不會從 API 或頁面讀回完整內容。

## 帳號規則

- 密碼以 Argon2id 與唯一鹽值雜湊。
- 驗證碼固定六位數，只保存 HMAC-SHA256 雜湊，10 分鐘失效，最多嘗試 5 次。
- 相同驗證流程 60 秒後才能重寄。
- 註冊每個來源 IP 在 15 分鐘內最多 10 次，每個信箱每小時最多 3 次。
- 初次寄送與重寄共用同一組 IP／信箱上限，不能以每 60 秒重寄繞過總限制。
- 忘記密碼同時採來源 IP 15 分鐘 10 次、每個信箱每小時 3 次的限制；未知信箱仍回傳相同訊息。
- 工作階段使用不可預測的隨機 Token，資料庫只保存 Token 雜湊；Cookie 設為 `Secure`、`HttpOnly`、`SameSite=Strict`。
- 一般會員工作階段最長 30 天；擁有者不因閒置自動登出。登出、停用帳號、重設或變更密碼都會撤銷適用的舊工作階段；「撤銷所有工作階段」可讓所有裝置立即重新登入。
- Caddy 會覆寫用戶傳入的轉送標頭，再以 `X-Real-IP` 把實際來源交給 API；API 不信任用戶可自行提供的 `X-Forwarded-For`。

## 權限與隱私

擁有者可以查看會員的 ID、電子郵件、角色與狀態，並啟用或停用一般會員。SMTP 修改或刪除前必須重新輸入擁有者密碼；刪除後新註冊立即暫停。管理 API 採欄位白名單，不提供履歷正文、面試回答或完整報告的讀取路徑。

SMTP 測試或實際寄信失敗時，新註冊暫停並回傳不含伺服器錯誤與秘密的訊息；既有會員仍可登入。

## 驗證

安裝後端開發依賴與前端依賴後，在專案根目錄執行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify-goal-3.ps1
```

此入口會執行後端行為與安全測試、Ruff、mypy、前端測試、ESLint、正式建置與 Compose 契約。
