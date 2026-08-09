# Goal 2：區網 HTTPS 與控制器

## 第一次設定

1. 複製 `.env.example` 為 `.env`。
2. 將 `APP_ADDRESS` 改成 Windows 主機在區網上的固定 IPv4。可先執行：

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts/check-fixed-ip.ps1 -ExpectedAddress 192.168.1.100
   ```

3. 以系統管理員身分建立只允許 Private 網路的 TCP 443 規則：

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts/set-private-443-firewall-rule.ps1
   ```

## 啟動、停止與狀態

在專案目錄安裝控制器後，可使用：

```powershell
pip install -e controller
ai-interview start
ai-interview status
ai-interview stop
```

`status` 會列出每個 Compose 元件；任何元件不是 running/healthy 都會以失敗結束，並指出元件名稱。

## 安裝 Caddy 根憑證

啟動後匯出根憑證：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/export-caddy-root-cert.ps1
```

這只會下載 `certs/caddy-root.crt`，不會偷偷修改信任設定。請在 Windows 的「受信任的根憑證授權單位」手動匯入；macOS 則在「鑰匙圈存取」匯入後，將憑證設定為永遠信任。完成後以 `https://<APP_ADDRESS>/` 測試 HTTPS，再確認需要 WebSocket 的頁面可正常連線。

Caddy 的 CA 與設定位於 `caddy-data`、`caddy-config` named volumes；更新容器不會重新產生 CA。停止 Compose 後，區網端口不再提供服務。
