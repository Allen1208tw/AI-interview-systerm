# 010 — 實作真正的 AI 分析執行器與 worker 消費流程

**阻塞者：** 004、005、006

## 目的

讓已排程的 Goal 5 分析工作真正被 worker 消費，並以嚴格 OpenAI 結構化輸出、不可變快照與固定計分引擎產生正式結果。

## 範圍

- 實作 Responses API 的職缺預檢與能力評估 adapter；所有不受信任文字以資料欄位傳入，嚴格驗證輸出並至多重試一次。
- 正式 app 注入 preflight extractor；未設定 API key 時維持明確、安全的不可用結果。
- worker 原子 claim queued job，依序執行 repository 讀取、證據萃取、職缺／能力分析、結果產生。
- 只依 repository 快照保存的 branch／commit／已選路徑讀取內容；公開碼可作已確認的記憶體語意輸入，私有碼只萃取結構化證據。
- 取消、讀取失敗、重試、忽略與模型雙重失敗必須正確轉換工作狀態；只在最後成功時寫入結果。

## 不包含

- 新的會員或管理員畫面。
- 重新設計固定 30／45／25 算術。

## 驗收條件

- 有 API key 時 `/preflight` 會使用嚴格 extractor；沒有 key 時不會假裝成功。
- worker 一次只 claim 一個 queued job，兩個 runner 不會重複處理同一工作。
- 成功工作以 002 引擎產生正式分數；AI 不可輸出權重、總分或關鍵門檻的最終判定。
- 公開碼僅在執行期間記憶體中使用；私有原始碼不會出現在外部 payload、資料庫、API 或日誌。
- 取消、暫停、忽略、模型失敗與例外不會留下不完整結果，且暫存來源一定清除。
- 全部測試以 fake transport／client 執行，不需要真實 GitHub 或 OpenAI 金鑰。
