# GitHub App 作品 repository 連結設定

Goal 5 使用 GitHub App，不使用 OAuth App。這不是讓使用者安裝桌面程式；使用者會在 GitHub 網頁安裝 App，並選取可供本系統讀取的 repository。

## GitHub 設定

建立 GitHub App 時，將 callback URL 設為目前發布位址的首頁，例如 `https://192.168.1.101/`。該頁要把 GitHub 回傳的 `state` 和 `installation_id` 交給後端 `POST /api/v1/github/installations/callback`。使用者必須仍保有本站登入 session。發布位址變更時，必須同步更新這個 URL。

App 權限只設定為：

- Repository metadata：Read-only
- Contents：Read-only

安裝設定必須允許使用者選取 repository，不能要求存取所有 repository。不要設定 OAuth scope，也不要要求寫入、issue、pull request、actions、webhook 或 organization 管理權限。

## 伺服器設定

在部署環境設定下列值；`.env` 不得提交：

```env
GITHUB_APP_ID=123456
GITHUB_APP_SLUG=your-app-slug
GITHUB_APP_PRIVATE_KEY=-----BEGIN PRIVATE KEY-----...-----END PRIVATE KEY-----
```

私鑰僅在伺服器端用來建立短效 GitHub App installation token。資料庫與 API 回應只保存安裝 ID、帳號名稱、repository ID／名稱、可見性與預設分支；不保存、記錄或回傳 token、原始碼或私鑰。

## 後端整合

將 `create_github_router(auth_provider, github_client)` 加入應用程式。`github_client` 必須實作 `GitHubAppClient`，並且只在回呼時以 App 身分取得安裝帳號與已授權 repository 的安全 metadata。測試使用 fake client，禁止對 GitHub 發出實際網路請求。
