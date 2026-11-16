# Design

## Context

整體產品方向與跨組需求見[專案整體共同需求](../../../docs/專案整體共同需求.zh-TW.md)。本設計只細化 P0；其中標明的 OpenSpec 提案預設不自動成為 SpecKit 小組的既定實作。

目前專案僅有 OpenSpec 初始化、繁體中文背景設定與本 change 的提案／規格，沒有應用程式、套件鎖定檔、資料庫或 Git repository。動機與功能範圍見 [proposal.md](proposal.md)；六個 capability 的可驗收行為位於 [specs/](specs/)。

規劃依據包含使用者提供的期末專題說明、兩份學習單範例、2026-11-11 會後結論，以及 2026-11-15 至 11-16 的補充。實際檢查發現：單題範例有六題；題組範例有四個主題號、六個填空；兩份均無標準答案。本機已有 Python 3.13.7 與 3.14、Node.js、npm、OpenSpec 1.14.3；本次不安裝應用程式依賴。

決策狀態須分開保存：

| 已由使用者確認 | 本提案採用的設計預設 |
| --- | --- |
| Django 後端、每組唯一代表帳號 | Python 3.13、Django 5.2 LTS 當時最新修補版、SQLite |
| 教師準備頁設定標準答案 | 多個可接受寫法，NFKC／strip／casefold 完全比對 |
| 逐題開放、逐題公布，最後全部回顧 | 單題同時開放，允許提早結束並標示未進行題目 |
| 匯出最快搶答組別，速度與正確性分離 | 最快答錯仍匯出；完整伺服器微秒時間值相同為並列 |
| 並列使用競賽名次，例如 1、1、3 | 最快並列時同格分行保留各組名及原始答案 |
| 基本功能優先，後續積分／分析 | 單程序本機執行、每秒輪詢、服務帳號存取指定 Sheets |

右欄是此次具體提案的選擇，並非宣稱已獲大組決議；與 SpecKit 小組核對時一併分享。必要調整先修改本 change，再進入實作。

## Goals / Non-Goals

**Goals:**

- 以 Django 模組及明確服務邊界串起可操作的師生完整流程，避免分別做出互不相連的頁面。
- 在資料庫與後端共同保證提交唯一性、活動隔離、結果保密及狀態轉移的一致性。
- 將 Google 存取與學習單解析隔離，離線可驗證業務邏輯，並另以真實 Sheets 驗收完整能力。
- 讓原始提交、正確性及速度順位足以供後續積分／分析使用，不先建立沒有行為的空模組或分數表。

**Non-Goals:**

- 本 change 不加入微服務、Redis、Celery、獨立 SPA、WebSocket 或 PostgreSQL 部署。
- 不提供組內成員個別帳號、題組多空同時提交、AI 語意判分、答案修改或活動重新作答。
- 不建立 Organization、遠端 repository、不發布服務，也不在本規劃階段操作 Google 遠端檔案。

## Decisions

### 1. Django 單體與執行環境

採 Python 3.13、Django 5.2 LTS 的最新可用修補版，實作時在本專案 `.venv/` 建立獨立環境並鎖定實際依賴。Django 已由使用者指定；選擇其模板、表單、ORM、登入、CSRF 與權限功能可減少分散的基礎建設。官方確認 Django 5.2 支援 Python 3.13，見 [release notes](https://docs.djangoproject.com/en/5.2/releases/5.2/)。

第一版採 SQLite 及 Django 模板搭配原生 JavaScript；不另外建立 npm 應用程式。單一 Python 程序以 `127.0.0.1` 啟動，可使用多執行緒；關閉自動重載，避免課堂運作期間程序重啟。替代方案為 PostgreSQL／分離前端，適合日後多人部署，但本機展示目前不需要其安裝及維運成本。

建議模組：

| 模組 | 擁有的責任 | 不承擔的責任 |
| --- | --- | --- |
| `accounts` | 登入、角色、代表帳號 | 搶答排名 |
| `activities` | 名單、題目狀態、階段轉移 | Google API 呼叫 |
| `guided_notes` | Google adapter、來源解析、對應與匯出計畫 | 判斷答案正確性 |
| `submissions` | 有效提交、重送、收件時間 | 公布結果或匯出 |
| `grading` | 答案規範化、答案設定、逐題判答 | 速度加權或排行榜 |
| `results` | 排名查詢、依角色投影、最終回顧 | 修改原始提交 |
| `audit` | 關鍵操作及匯出成敗紀錄 | 保存密碼或 Google 憑證 |

未來積分服務讀取已結束題目的提交／判答與競賽順位；分析服務讀取同一份事實資料。兩者不得回寫或重新定義提交時間。

### 2. 活動與題目狀態機

活動狀態為 `PREPARING → RUNNING → FINISHED`，題目為 `PENDING → OPEN → REVEALED`；提早結束時尚未開放者轉為 `NOT_RUN`。開始活動只凍結設定並進入 RUNNING，由教師明確開放第一題；關閉本題後不自動開下一題。

```mermaid
flowchart LR
    A[準備：名單／匯入／標準答案] --> B[開始活動]
    B --> C[教師開放一題]
    C --> D[各組一次提交]
    D --> E[教師結束本題並公布]
    E -->|還有題目| C
    E --> F[教師結束整場]
    D -->|提早結束整場| F
    F --> G[全部題目回顧]
    G --> H[預覽並寫回原學習單]
```

所有狀態變更皆為 POST，驗證活動所屬教師、目前狀態及 `state_version`。舊版請求回傳目前狀態，不能讓重複的「開下一題」意外連跳兩題。已完成狀態的相同請求可安全回傳原結果；不允許重新開啟公布題目。

### 3. 資料模型

使用獨立主鍵；活動名稱僅供顯示，不要求全球唯一。每次匯入形成活動自己的題目副本，不建立跨活動共享題目庫。

| 實體 | 主要資料與關聯 | 一致性要求 |
| --- | --- | --- |
| `Account` | Django 自訂使用者；角色 TEACHER／GROUP | 密碼只保存 Django 雜湊；遷移開始前確定自訂使用者設定 |
| `Activity` | owner、name、state、state_version、開始／結束時間 | owner 必須為教師；已開始後凍結準備設定 |
| `ActivityParticipation` | activity、代表 account、group_name、固定顯示順序 | unique(activity, account)、同活動組名唯一；代表角色檢查 |
| `GuidedNotesSource` | 每活動一份；spreadsheet_id、sheet_id、sheet_title、來源結構快照與 fingerprint | 不保存金鑰；快照只對所屬教師可見 |
| `Question` | activity、題號標籤、順序、state、opened_at、closed_at、填空目標範圍 | unique(activity, 題號)、unique(activity, 順序)；合併格存起始位置及範圍 |
| `AnswerKey` | question 一對一；可接受寫法清單、normalizer_version、版本識別 | 至少一個規範化後非空答案；開始後不可修改 |
| `Submission` | question、participation、request_id、原始答案、accepted_at_us、is_correct、answer_key_version | unique(question, participation)、request_id 唯一；題目與參加關係必須同活動 |
| `ExportAttempt` | activity、操作者、來源、預覽版本、目標／原值／預期值、狀態、結果摘要 | 每次確認對應不可變計畫；同活動同時最多一個執行中匯出 |
| `OperationLog` | actor、activity、事件、時間、成敗、受控摘要 | 不含密碼、金鑰、權杖及完整請求本文 |

學生組別不是 Django 的權限 `Group`。本版每組由一個代表帳號加上活動參加紀錄表示，不再增加學生個別成員或第二套組別代表關係。跨表同活動檢查在服務層執行，外部請求只接受題目識別與答案，參加身分由 session 推導；不能相信用戶端的 account／group_id。

原七表構想的對應：Account 由帳號模型實現；Question 保留；Answer 拆為 AnswerKey 與 Submission；Answer Time 合併為 Submission 欄位；Account Permission 使用 Django 角色／權限加活動擁有者檢查；Operation Log 保留；Score 延後由後續 change 實作。新增活動、參加、來源及匯出紀錄，是為滿足操作流程，表數不固定為七張。

### 4. 提交、時間與結束邊界

第一版只支援單程序。所有活動狀態變更、收件及相關設定寫入，都經同一個程序內互斥鎖與短資料庫交易；資料庫唯一限制是最後一道保障。SQLite 設定 `transaction_mode=IMMEDIATE` 及有限等待時間；不得假設 `select_for_update()` 在 SQLite 有效，官方明確說明此限制，見 [SQLite notes](https://docs.djangoproject.com/en/5.2/ref/databases/#sqlite-notes)。

有效提交流程：驗證登入／參加關係／輸入 → 取得寫入鎖 → 檢查 request_id 的既有結果 → 重查題目 OPEN 與活動 RUNNING → 檢查未提交 → 記錄伺服器 UTC 微秒時間 → 同交易保存原始答案、判答及答案版本 → 提交交易 → 回覆確認。Google 連線不得放在該鎖或資料庫交易中。

「最快」定義為伺服器接受有效提交的先後，並非學生按鍵的物理時間或網路封包先後；不採用用戶端時間。時間相同即並列，不設定模糊容許時間窗。時鐘來源可替換，測試可注入完全相同值；若時鐘倒退到早於本題既有最新值，暫時拒絕該次新提交並保留重試資格，不偽造更早順位。

教師結束題目使用同一把鎖，因而與收件形成確定順序。交易成功前不回報提交成功；唯一限制衝突或資料庫忙碌後先回滾。相同 request_id／相同內容回傳原確認，request_id 被不同身分使用或內容改變則拒絕，不揭露其他組原紀錄。已成功請求可在結束後安全重查。

速度名次由查詢計算：`1 + count(同題 accepted_at_us 嚴格較小的提交)`。輸出固定顯示順序只影響畫面穩定性，不作為打破並列的依據。

### 5. 標準答案與判答

準備頁逐題編輯標準答案及可接受寫法，保存原文字與 `normalizer_version=1`。比對函式依序 NFKC → 去除前後空白 → casefold；內部空白與標點保留。規範化後的重複寫法可去重，全部為空則拒絕。這是可重現的完全比對，不使用外部 AI。

Activity 開始後凍結所有 AnswerKey。有效提交時在本地交易中計算 `is_correct` 並記錄版本，公布前不把此欄位或標準答案放入學生回應。速度、正確性及未作答各有獨立表示：未提交沒有 Submission，不用一份 is_correct=false 的假答案代替。

### 6. 師生頁面與狀態查詢

教師頁面：活動列表、準備頁（名單／匯入預覽／標準答案）、活動控制及即時作答、最終回顧、匯出預覽與紀錄。學生頁面：登入及已參加活動、目前題號與作答欄、自己的提交確認、逐題結果、最終回顧。

建議 HTTP 路徑如下；最終名稱可在實作時保持一致命名，不改變行為契約：

| 路徑／操作 | 授權與回應 |
| --- | --- |
| GET／POST `/login/`、POST `/logout/` | Django session 登入登出 |
| `/teacher/activities/` 與活動準備頁 | 所屬教師管理活動與設定 |
| POST 活動下的 `start/`、`questions/<id>/open/`、`close/`、`finish/` | 所屬教師；狀態與版本檢查 |
| GET `/activities/<id>/state/` | 參加關係驗證；依角色與題目狀態投影 |
| POST `/activities/<id>/questions/<id>/submit/` | 已參加代表；request_id＋answer；不接受組別身分覆寫 |
| GET `/activities/<id>/results/` | 公布題目或整場回顧；不含未公布答案 |
| 教師活動下的匯入／匯出預覽與確認路徑 | 只供所屬教師；變更一律 POST＋CSRF |

每秒輪詢一次狀態，正常本機環境在兩秒內呈現變化；請求失敗顯示連線狀況，恢復後重抓快照。使用 `state_version` 防止較舊的並行回應覆蓋新畫面。學生 OPEN 回應採欄位白名單，只含階段、目前題號及自己的提交確認；不能先查出全部答案再交給前端隱藏。

### 7. Google Sheets 匯入與來源對應

本機第一版採 Google 服務帳號；由操作者在 Google Cloud 啟用 Sheets API，將指定學習單明確分享給服務帳號，憑證由專案外檔案及環境變數提供。應用程式的教師帳號與 Google 身分分開；不要求學生登入 Google。此方法避免第一版增加每位教師的 OAuth 授權／更新權杖流程；未來可替換為教師 OAuth adapter，不改變解析與匯出業務邏輯。服務帳號運作方式見 [Google 官方說明](https://developers.google.com/identity/protocols/oauth2/service-account)。

以 `google-auth` 與 `google-api-python-client` 呼叫官方 API；Sheets adapter 接收 spreadsheet_id／sheet_id 並回傳與網路無關的來源結構。只向 Google 固定 API 端點發請求，不對使用者輸入的任意 URL 抓取。

匯入讀取分頁屬性、儲存格值及合併範圍；搜尋規範化後的「題號／題目／作答」標頭，不固定行列。對標頭下方有效題號辨識單題與作答區，預覽題號、題數、目標 A1 範圍與疑義；教師可修正不明對應。重複題號、重疊目標、公式目標或題組結構未排除前禁止確認，不得部分匯入。確認時一次保存完整來源、映射與題目集合。

題目敘述可保留在教師專用來源快照以做結構核對，不要求對學生顯示。合併作答區只寫其起始格；保存 sheet_id、分頁名稱、行列範圍及結構 fingerprint，A1 名稱需正確處理分頁名稱中的單引號。題組資料保留為測試拒絕情境，不把相同主題號延續列自行拆成正式單題。

### 8. 匯出計畫與遠端寫回

只允許 FINISHED 活動建立匯出計畫。逐題從所有有效提交取速度第一名，不過濾 is_correct。唯一第一名使用原始答案；並列時依 ActivityParticipation 固定順序，以 `組名：原始答案` 分行組成同一格內容。無提交題目沒有更新項目。

預覽列出來源、分頁、題號、原值、預期值及並列組別，保存 immutable ExportAttempt 與一次性確認版本。執行前重新抓取結構及目標值，對照匯入 mapping 與預覽原值；任何改動皆標示過期，不直接覆寫。每個活動同時只允許一個匯出程序，網路操作在資料庫交易之外執行。

使用 `spreadsheets.values.batchUpdate` 僅傳答案格範圍，`valueInputOption=RAW` 保留原始文字且避免把答案當公式；不重建分頁或覆寫整張表。寫入後回讀核對全部預期目標值，完成才標示成功。官方介面見 [batchUpdate values](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/batchUpdate)。

匯出狀態包含 PREVIEWED／WRITING／SUCCEEDED／FAILED／UNKNOWN／STALE；收到明確失敗記 FAILED，逾時或程序中斷記 UNKNOWN。重試先核對：全部已等於預期值則完成原計畫；全部仍等於預覽原值才可重試；混合或其他值則顯示待人工核對，不自動附加或整批重寫。這避免將外部 Google 寫入誤當成可由 SQLite 回滾的操作。

### 9. 憑證、文字與操作紀錄

登入沿用 Django session／密碼雜湊，所有寫入有 CSRF 檢查。所有查詢以活動 owner 或 participation 篩選；模板保留自動跳脫，JSON 僅以文字節點呈現答案，避免學生輸入成為 HTML。

實作時的 `.gitignore` 排除 `.venv/`、本機資料庫、`.env`、Google 憑證、權杖與私人執行紀錄；環境範本只有變數名稱和無效示例。OperationLog 只保存事件與必要識別摘要，不保存完整請求、標準答案或憑證。原始答案存於受權限控管的 Submission。

### 10. 驗收與擴充邊界

- 資料層測試：代表帳號唯一關係、跨活動拒絕、唯一提交、原子收件與結束邊界。
- 服務測試：可注入時鐘、相同微秒並列、答錯仍有速度順位、規範化、多種可接受答案、重送與重啟後持久化。
- HTTP 測試：學生直接呼叫教師路徑、查看隱藏欄位、偽造組別、CSRF、舊版狀態請求。
- 學習單測試：使用提供的單題範例產生非敏感 fixture，另製作變動行列與題數版本；題組範例要明確拒絕。不得只驗證原範例固定格。
- Google adapter 模擬：無權限、結構改動、逾時、部分核對、重試與 RAW 文字；模擬不能算真實整合通過。
- 人工與真實整合：教師＋至少兩組獨立瀏覽器／session，逐題到最終回顧，最快答錯仍寫回、學習單其他內容不變，記錄時間與操作證據。需要有寫入權的測試 Sheets 與外部憑證，未具備時清楚標示未驗收。

每個 requirement 的 Scenario 為驗收來源，tasks 指向這些具體行為。排行榜及分析於後續 change 增加各自 capability；速度 3/2/1 分、正確性得分及總榜政策在該 change 中完整定義，不在 MVP 暗中合併總分。

## Risks / Trade-offs

- [SQLite 不適合多程序高併發] → 限定本機單程序，以短交易、互斥與唯一限制驗證兩組以上同時提交；若部署模式改變，另提 PostgreSQL／鎖定策略變更，不能只換啟動命令。
- [服務帳號尚未配置或學校禁止分享] → 實作早期先驗證 Google 存取；操作者須提供可分享的測試副本，未有授權不宣稱匯入／寫回整合完成。
- [不同學習單版型難以可靠辨識] → 動態標頭、預覽與人工校正對應；對不明或未支援格式拒絕確認，保持原資料不變。
- [Google 預檢與寫入間仍有人編輯] → 預覽版本、執行前比對、寫後核對；操作期間提示勿修改來源。Google values API 沒有本設計可用的跨讀寫資料庫交易，因此不宣稱與人工並行編輯有絕對原子保證。
- [微秒並列難以自然重現] → 使用可注入時間的測試證明 `1,1,3` 及並列匯出；畫面只顯示較粗時間時註明排序依完整紀錄。
- [完全比對可能把未登錄同義詞判錯] → 教師準備頁明確列出可接受寫法；不以 AI 推測替代已確認的判分依據。
- [兩組開發功能逐漸不同] → 共享本提案、設計預設與驗收情境，需求變更先與另一小組對齊；此處不代表已完成對外通知。

## Migration Plan

1. 下一階段依 tasks 建立本地虛擬環境、Django 專案及首次 migration；先設定自訂 Account，再建立其餘資料模型。
2. 以操作命令建立本機教師與兩組代表測試帳號，密碼由操作者輸入或環境提供，文件及 repository 不保存真實密碼。
3. 接好核心流程後，用外部服務帳號及可寫入測試副本驗證 Google round-trip，再進行完整人工驗收。
4. 本規劃階段無資料遷移或遠端變更。實作階段對既有本機資料執行 migration 前先備份；停止服務後可還原資料庫備份。遠端答案寫回的還原必須由教師依匯出紀錄檢查後明確執行，不能聲稱本地 rollback 會自動撤銷 Google 寫入。

## Open Questions

以下只影響展示素材或協作設定，不阻擋本提案的規格與任務拆分：

- 最終系統顯示名稱、組名、教師與代表帳號名稱。
- 真實整合驗收使用的測試 Sheets、服務帳號專案與本機憑證位置；不在文件填入憑證內容。
- GitHub Organization／Repository 的最終名稱、負責建立者與另一小組的共同文件位置。

實作前若要調整右欄的設計預設，應先更新本 change；不將其當作尚未解決的基本需求，也不為此增加逐題重新判分流程。
