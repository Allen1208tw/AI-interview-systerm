# Goal 11 第一版核心驗收矩陣

本表的 49 項是發布阻擋清單。`自動化` 由發布驗證腳本執行；`人工` 必須在目標裝置完成並保存日期、執行者與結果。不得以「不適用」跳過安全或資料邊界項目。

| ID | 類別 | 情境與預期結果 | 證據方式 |
| --- | --- | --- | --- |
| A01 | 身分 | 註冊後可立即登入，密碼不出現在回應 | 自動化：`test_auth_registration.py` |
| A02 | 身分 | 登入／登出後工作階段正確建立與撤銷 | 自動化：`test_auth_sessions_and_reset.py` |
| A03 | 權限 | 一般會員不得使用擁有者設定與備份 API | 自動化：`test_admin_boundaries.py` |
| A04 | 權限 | 擁有者可重設一般會員密碼並撤銷其舊工作階段 | 自動化：`test_owner_member_password_reset.py` |
| A05 | 權限 | 停權會員不得登入，其他會員不受影響 | 自動化：會員權限測試 |
| A06 | 隔離 | 會員不能讀取他人的分析、報告或面試 | 自動化：`test_match_contracts.py` |
| A07 | 秘密 | OpenAI Key、密碼與 GitHub 憑證不出現在 API、匯出或日誌 | 自動化：Goal 9 安全測試 |
| A08 | 速率 | 登入／註冊速率限制拒絕過量請求且不影響既有使用者 | 自動化：`test_auth_rate_limits.py` |
| B01 | 文件 | 文字履歷建立、確認與版本固定正確 | 自動化：文件路由測試 |
| B02 | 文件 | PDF／DOCX 解析成功或給出可處理錯誤 | 自動化：文件解析測試 |
| B03 | 文件 | 同一文件後續更新不改寫已確認版本 | 自動化：文件版本測試 |
| B04 | 職缺 | Python 職缺搜尋可分頁到空頁且保留來源狀態 | 自動化：Goal 6 職缺測試 |
| B05 | 職缺 | 來源受阻或資料不足時顯示限制，不假裝完整 | 自動化：職缺充分度測試 |
| B06 | GitHub | GitHub App 只列出使用者授權的 repository | 自動化：`test_github_connections.py` |
| B07 | GitHub | private repository 內容不回傳到前端或報告 | 自動化：repository evidence／reports 測試 |
| B08 | 分析 | 不支援職缺被明確拒絕，不產生正式分數 | 自動化：preflight 測試 |
| B09 | 分析 | 已確認履歷與職缺可開始、取消及讀取分析狀態 | 自動化：matches 合約／runner 測試 |
| B10 | 分析 | GitHub 讀取失敗可重試或忽略，不中斷其他資料 | 自動化：repository evidence 測試 |
| B11 | 分析 | 關鍵門檻不會被其他高分掩蓋 | 自動化：matching engine 測試 |
| B12 | 分析 | 分析結果保存來源、版本與證據摘要 | 自動化：match runner／reports 測試 |
| C01 | 面試 | 15 分鐘模式至少規劃 3 題並顯示即時倒數 | 自動化：interviews 測試；人工：畫面 |
| C02 | 面試 | 30 分鐘模式至少規劃 7 題 | 自動化：interviews 測試 |
| C03 | 面試 | 45 分鐘模式至少規劃 10 題 | 自動化：interviews 測試 |
| C04 | 面試 | 題目以職缺情境與 GitHub 證據設計，不照搬職缺文字 | 自動化：interview OpenAI 契約；人工：題目抽查 |
| C05 | 面試 | 回答品質影響下一題深度，單一能力最多兩題 | 自動化：interviews 測試 |
| C06 | 面試 | 重開同一職缺／履歷面試不重複既有題目 | 自動化：interviews 測試 |
| C07 | 面試 | AI 逾時或失敗顯示可重試／查看目前結果 | 自動化：interviews 測試 |
| C08 | 面試 | 時間到後可直接查看結果，不會卡住 | 自動化：interviews 測試；人工：畫面 |
| C09 | 面試 | 暫停超過有效期後不可續答，只可查看結果 | 自動化：interviews 測試 |
| C10 | 程式題 | 程式在隔離沙箱執行，無網路、受資源限制 | 自動化：controller sandbox 測試 |
| C11 | 程式題 | 公開、隱藏與邊界測資回饋正確且不洩漏輸入／預期值 | 自動化：code judging 測試 |
| C12 | 程式題 | 逾時、輸出過量與資源逾限安全停止且不自動扣分 | 自動化：controller limits 測試 |
| D01 | 報告 | 完成分析／面試可建立不可變網頁報告 | 自動化：`test_reports.py` |
| D02 | 報告 | 報告包含來源、版本、分數、門檻、證據、涵蓋率、深度與限制 | 自動化：`test_reports.py` |
| D03 | PDF | 可下載繁體中文 PDF，且不重新呼叫 AI | 自動化：reports PDF 測試；人工：閱讀 |
| D04 | 比較 | 同一組合只比較最新與緊鄰前一版 | 自動化：reports comparison 測試 |
| D05 | 報告 | 分析報告 PDF 僅含會員選取的履歷、分析、GitHub 來源與面試結果 | 自動化：`test_reports.py` |
| D06 | 管理 | 個人資料控制入口與匯出 API 均未暴露 | 自動化：路由驗收 |
| D07 | 刪帳號 | 僅擁有者可永久刪除會員帳號與其個人資料，且不影響其他會員 | 自動化：owner deletion 測試 |
| D08 | 備份 | 正確復原密碼可驗證並還原業務資料 | 自動化：`test_encrypted_business_backups.py` |
| D09 | 備份 | 錯誤密碼、損毀檔與舊備份不改變或復活安全狀態 | 自動化：encrypted backups 測試 |
| E01 | 韌性 | API、資料庫、Redis、worker 健康狀態可辨識 | 自動化：health／worker 測試；人工：Compose |
| E02 | 韌性 | 單一分析或 GitHub／OpenAI 失敗不破壞其他工作與既有結果 | 自動化：runner／OpenAI 測試 |
| E03 | 佇列 | 5 位會員、10 個分析佇列、2 場面試負載下服務維持可用 | 自動化：Goal 11 負載腳本 |
| E04 | 優先 | 進行中的面試、程式執行與報告讀取不被分析佇列阻塞 | 自動化：Goal 11 負載腳本 |
| E05 | 備份排程 | 每日、每週與正常停止都建立加密備份並套用保留規則 | 自動化：backup／worker 測試；部署檢查 |
| E06 | HTTPS | Caddy 是唯一公開入口，HTTPS／WSS 與私有 CA 正常 | 自動化：Goal 2 Compose／Caddy 測試；人工：Windows |
| E07 | Windows | 非技術使用者可依文件安裝、信任憑證、設定擁有者與完成基本流程 | 人工：Windows 驗收紀錄 |
| E08 | 發布範圍 | 第一版僅支援 Windows 私有伺服器與 Windows 使用者端；macOS 驗收不納入本版 | 發布決策：2026-08-11 |

發布時必須保存每項的實際執行時間、版本、負責人與結果；E07 的人工紀錄不可由本機單元測試取代。E08 是本版明確排除的支援範圍，不影響 Windows 第一版發布。
