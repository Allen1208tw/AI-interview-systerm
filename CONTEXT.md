# Domain Context

## 核心詞彙

- **履歷（Resume）**：使用者上傳並完成解析的文件；同一帳號可保留多個版本，分析時必須明確選定一個版本。
- **職缺關鍵字（Job Query）**：使用者用來搜尋職缺的文字，例如「Python 後端工程師」。它不是職缺文件。
- **職缺搜尋結果（Job Listing）**：由外部人力銀行回傳的職缺摘要，包含來源、標題、公司、地點、摘要與原始連結。
- **選定職缺（Selected Job）**：使用者從搜尋結果中點選有興趣的職缺；選定後才允許開始分析。
- **職類套件（Role Package）**：版本化的 Python 軟體工程師能力與評估規則集合；第一版只提供一個通用套件。
- **Python 軟體工程師通用核心（Python Software Engineer Core）**：第一版所有支援職缺共用的能力與證據基礎；不再偵測或區分專長面向。
- **Python 核心子項目（Python Core Subcriteria）**：Python 工程師通用核心的四項固定子項目：語言基礎、資料處理、執行模型與生態基礎。
- **程式碼倉庫連結（Repository Connection）**：使用者安裝 GitHub App 並選取授權 repository 的唯讀連結，可將公開或私有 repository 作為履歷以外的能力證據來源。
- **程式碼倉庫管理（Repository Management）**：使用者在帳號／個人設定中管理 GitHub App 安裝與已連結 repository；匹配分析頁僅選取其中的證據範圍。
- **選配程式碼倉庫證據（Optional Repository Evidence）**：程式碼倉庫是履歷的補強來源，不是正式匹配分析的必要條件；未連結 repository 的使用者仍可得到正式分析結果。
- **程式碼倉庫證據（Repository Evidence）**：從使用者選取的 repository 擷取、可追溯到檔案與版本的能力證據；預設僅包含作品說明、設定／依賴檔與代表性原始碼，其餘內容須由使用者明確選取。
- **等權證據來源（Equal-Weight Evidence Sources）**：履歷與程式碼倉庫證據對能力判定具有相同權重；缺少 repository 證據不得否定履歷所載的相關經驗。
- **公開程式碼分析（Public Code Analysis）**：使用者確認後，可將公開 repository 的已選內容送至 OpenAI 進行語意分析。
- **私有程式碼證據萃取（Private Code Evidence Extraction）**：私有 repository 的原始碼不離開系統；僅可將本機萃取出的結構化證據送至 OpenAI。
- **程式碼倉庫證據呈現（Repository Evidence Presentation）**：分析結果僅顯示 repository 名稱、commit、檔案路徑與能力摘要，不得顯示原始碼片段。
- **分析範圍（Analysis Scope）**：單次匹配分析所選定的履歷、職缺及任意數量的 repository；系統須在開始前依此範圍顯示預估分析時間。
- **分析時間預估（Analysis Time Estimate）**：依分析範圍計算並在開始前呈現的時間區間；分析中以高階階段進度補充實際狀態。
- **分析確認（Analysis Confirmation）**：使用者看過分析範圍與預估時間後，明確啟動單次匹配分析的動作。
- **分析暫停（Analysis Pause）**：選取的 repository 無法讀取時，分析暫停並讓使用者重試、取消整次分析，或忽略該 repository 後繼續；忽略後的結果為部分分析，仍顯示正式總分，且必須標示被排除的 repository。
- **分析進度（Analysis Progress）**：分析期間對使用者呈現的高階階段：讀取 repository、萃取證據、分析職缺與產生結果；使用者可在完成前取消，不呈現檔案或模型請求明細。
- **模型結構重試（Model Structure Retry）**：模型回應失敗或不符合預期結構時，系統自動重試一次；仍失敗則通知使用者手動重試或取消，不保存不完整結果。
- **匹配結果版本（Match Result Version）**：由特定履歷、職缺與程式碼快照產生的不可變匹配結果；畫面僅顯示最新版本與前一版本，資料更新後須由使用者確認才建立新版本，第三個新版本產生時自動刪除最舊版本。
- **程式碼快照（Repository Snapshot）**：repository 在單次分析中實際使用的 branch 與 commit；預設為預設分支最新版本，使用者可改選 branch 或 commit，結果必須保存此快照以供重現。
- **暫存原始碼（Ephemeral Source Code）**：為單次證據萃取與分析暫時讀取的 repository 原始碼；分析完成後立即刪除，不作持久保存。
- **解除程式碼倉庫連結（Repository Disconnection）**：使用者解除 GitHub App 安裝並移除程式碼倉庫連結的動作；使用者可選擇是否一併刪除既有分析結果，保留的結果必須標示連結已解除且不可再更新證據。
- **匹配分析（Match Analysis）**：以選定履歷、選定職缺與 Python 軟體工程師通用核心為輸入，產生匹配結果、符合項目與待補強項目。
- **正式匹配度（Formal Match Score）**：同時呈現總分、Python 軟體工程師通用核心分數與必要技術、實務經驗及成果分數的可追溯結果。
- **匹配結果摘要（Match Result Summary）**：結果頁預設呈現的總分、關鍵門檻、三項分數與最多三項改善建議；能力狀態與來源證據在使用者展開後才顯示。
- **管理員支援摘要存取（Administrator Support Summary Access）**：系統擁有者／管理員可隨時查看匹配結果摘要以協助支援；每次查看必須記錄管理員、時間與結果識別資訊，不得查看原始碼、GitHub token、暫存資料或私有證據的未展開內容。
- **關鍵門檻（Critical Threshold）**：職缺必要能力的最低匹配要求；證據狀態達 50% 即通過，任一關鍵門檻為 0% 時匹配結論為不符合，不得由總分覆蓋。
- **AI 判定關鍵門檻（AI-Detected Critical Threshold）**：由 AI 從職位名稱與職缺內容直接辨識出的關鍵門檻；每一項必須保留職缺原文依據與分析快照。
- **不支援職缺（Unsupported Job）**：AI 判定為非 Python 相關的職缺；系統不得對其產生正式分數或履歷改善建議。
- **職缺預檢（Job Preflight）**：在 repository 選擇、時間預估與正式分析前，由 AI 判定選定職缺是否為 Python 軟體工程師職缺；不支援時立即說明並停止流程。
- **固定匹配權重（Fixed Match Weights）**：正式匹配度固定由 Python 核心能力 30%、必要技術能力 45% 與實務經驗及成果 25% 組成；不納入工程協作或職缺領域契合度。
- **證據狀態（Evidence Status）**：能力證據僅分為 100% 的直接具體證據、50% 的學習／相鄰或不完整證據，以及 0% 的無證據；履歷或程式碼倉庫任一來源皆可單獨成立直接證據。
- **必要技術能力計算（Required Technology Calculation）**：所有必要技術（包括關鍵門檻）均等權參與正式匹配度中的 45% 必要技術能力分數計算；關鍵門檻另獨立判定是否通過。
- **履歷改善建議（Resume Improvement Recommendation）**：0 至 3 項、附有職缺與能力證據依據的優先改善方向；先處理關鍵門檻為 0% 的缺口，再處理高權重項目的 50% 證據。
- **履歷呈現建議（Resume Presentation Recommendation）**：僅根據既有履歷或程式碼倉庫證據，建議如何呈現或補充的履歷改善建議。
- **能力補強建議（Capability Development Recommendation）**：針對無證據能力缺口提出的學習或實作方向；不得宣稱使用者已具備該經驗。

## 使用者旅程

1. 上傳履歷並產生可分析的履歷版本。
2. 輸入職缺關鍵字並搜尋外部來源。
3. 查看搜尋清單，開啟原始職缺連結，或選定職缺。
4. 查看 Python 軟體工程師通用核心與分析範圍後啟動匹配分析。
5. 查看分析結果；分析結果需可追溯到履歷版本與職缺來源。

## 邊界

- 職缺搜尋結果與履歷文件是不同聚合，不應以「上傳職缺文件」取代搜尋流程。
- 外部來源必須透過來源介面隔離；來源暫時不可用時，搜尋功能應回報來源狀態，不影響既有履歷資料。
- 原始職缺連結只導向來源網站；系統不代替使用者投遞履歷。
