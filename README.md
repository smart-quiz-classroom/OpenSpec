# OpenSpec

Smart Quiz Classroom - OpenSpec Development

以 Django 實作課堂分組簡答搶答：教師匯入學習單並設定答案，開始活動後讓各組任意選題並行作答，結束活動時一次公布結果，最後回顧並把最快組別的答案寫回原 Google Sheets。

## 目前版本

目前版本由 `build-classroom-quiz-mvp` 基礎實作、已封存的 `add-question-groups`、`optimize-buzzer-activity-flow` 與 `add-scoring-leaderboards` 組成。系統支援單題與題組／子題的動態匯入、題目敘述快照、整組提交、子題判答、全題同步搶答、題組跳轉與狀態顏色、整場公布、最終回顧、積分排行榜及最快組別答案寫回；題組與活動流程均已完成真實 Google Sheets 端到端驗收。學習分析、正式 Demo 排演與最終交付彙整仍留待後續整合階段。

`main` 作為目前 MVP、測試回饋與開發交接的基礎，開發歷程見 [PR #1](https://github.com/smart-quiz-classroom/OpenSpec/pull/1)。接手組員從更新後的 `main` 建立功能分支，負責後續新 change。

目前支援單題與題組。題組依來源動態解析主題與子題，組別代表須一次送出整個題組的所有子題答案；子題仍各自判答並依各自填空目標匯出。

- [開發交接與尚未支援功能](docs/開發交接.zh-TW.md)
- [整體共同需求](docs/專案整體共同需求.zh-TW.md)
- [MVP 提案](openspec/changes/build-classroom-quiz-mvp/proposal.md)／[設計](openspec/changes/build-classroom-quiz-mvp/design.md)／[任務進度](openspec/changes/build-classroom-quiz-mvp/tasks.md)
- [Google 設定與學習單格式](docs/Google設定與學習單.zh-TW.md)
- [API 與作答規則](docs/API與作答規則.zh-TW.md)
- [最小驗收及 Demo](docs/最小驗收與Demo.zh-TW.md)
- [使用者測試回饋（2026-11-17）](docs/使用者測試回饋-2026-11-17.zh-TW.md)
- [AI 協作紀錄索引](docs/AI協作紀錄.zh-TW.md)
- [活動流程優化 Change](openspec/changes/optimize-buzzer-activity-flow/)
- [積分排行榜 Change 封存內容](openspec/changes/archive/2026-11-29-add-scoring-leaderboards/)

題組 change 已封存：[Change 內容](openspec/changes/archive/2026-11-25-add-question-groups/)／[真實 Google Sheets 驗收](docs/驗收紀錄-題組-Google-Sheets-2026-11-25.zh-TW.md)。

## 本機啟動（Windows）

需要 Python 3.13（`py -3.13 --version`）。在 repository 根目錄執行：

```powershell
.\setup.cmd
.\.venv\Scripts\python.exe manage.py seed_demo --generate-access-file --with-fixture
.\dev.cmd
```

開啟 <http://127.0.0.1:8000/>。教師帳號 `teacher`，兩組代表 `group-a`、`group-b`。隨機密碼在本機 `.local/demo-access.txt`，此檔不納入 Git，也不應貼到對話、影片或 PR。要自行設定密碼，可省略 `--generate-access-file` 使用隱藏輸入，或先設定 `QUIZ_DEMO_PASSWORD` 環境變數。

`seed_demo` 不覆寫已存在的示範帳號或密碼。修改密碼使用 `manage.py changepassword <帳號>`。建立正式本機教師可用 Django shell 建立 role 為 `TEACHER` 的使用者；學生代表由教師在「管理代表帳號」頁建立，並在各活動的準備頁加入。

`--with-fixture` 匯入提供範例的**離線結構**，不猜測或設定標準答案。教師仍須在準備頁填寫各題答案。離線示例可以驗證本機作答流程，不能實際寫回 Google，也不能當作真實 Google 整合通過。

### 師生操作

登入後，左側導覽的「活動總覽」會回到活動首頁；「學習分析」目前顯示「此功能尚未實作，敬請期待」。點選側欄的帳號區可查看自己的帳號名稱、姓名、Email 與角色（唯讀），登出請使用側欄按鈕。

活動首頁預設顯示「目前活動」，包含準備中及進行中的活動；切換至「歷史活動」可查看已結束活動。教師只會看到自己建立的活動，組別代表只會看到已加入的活動；重新整理會保留所選分頁。

1. 教師登入，建立具名稱的活動，建立每組唯一代表帳號並加入名單。
2. 在準備頁輸入 Google Sheets 連結／ID 及分頁 gid，預覽題組、子題、題數與作答格後確認匯入。重新匯入會清除本場原題組、子題及答案設定，僅準備階段可執行。
3. 每題填入標準答案；多個可接受寫法一行一個，全部儲存後進入控制台。
4. 「開始活動」後設定固定，全部題組同步開放；教師與學生可從右側可拖曳、可收合的「題目跳轉」面板任意選題。學生成功提交後該題組鎖定，面板在公布前顯示藍色；整場「結束活動」後一次公布所有結果，綠色代表全對、紅色代表有錯、灰色代表未作答。教師可查看各組各子題答案與正確性，學生在公布前看不到其他組答案、正確性或作答狀況。
5. 學生在獨立瀏覽器／設定檔登入代表帳號，每個單題或題組只能成功提交一次；題組必須一次完成全部子題。重整後維持已提交，不能改答。
6. 每題公布後，最近公布結果會顯示在目前作答區下方；所有已公布結果仍保留在頁面下方供完整回顧。整場結束後可回顧所有題目。未作答無答案或速度名次，與答錯不同。
7. 教師進入匯出頁，預覽每題最快組別原始答案，再明確執行寫回。最快但答錯仍匯出；最快並列時同一格分行保存各並列組名與答案。

比對規則採 NFKC、去除前後空白、忽略大小寫的完全比對，不猜同義詞、不忽略內部空白或標點。速度順位與正確性分開；答錯仍顯示原速度順位但不進入計分順位。答對的單題或全對的題組依答對者速度順位前 3 名取得 3／2／1 分；並列採競賽排名順延。公布後顯示各題積分排行榜及所有已公布題目的活動總積分排行榜。

### 環境與執行限制

- 使用本專案 `.venv` 及 `requirements.txt` 鎖定版本，不和其他專案共用套件。
- SQLite 本地資料庫及 `.local` 本機檔案不提交。備份 migration 前的資料庫時請先停止服務；Google 寫回不會因本機資料庫還原而撤銷。
- `dev.cmd` 限本機單程序並關閉自動重載。業務寫入以同一程序互斥與短交易排序；不適用多 worker、公網部署或高併發。
- `.env.example` 僅列變數名稱；應用程式讀取程序環境變數，**不會自動載入 `.env`**。本機 Django secret 首次啟動產生於忽略的 `.local`，亦可用 `DJANGO_SECRET_KEY` 指定。
- `dev.cmd` 可從忽略的 `.local/google-credentials-path.txt` 載入一行本機憑證路徑，現有 `GOOGLE_APPLICATION_CREDENTIALS` 環境變數優先；不要將金鑰 JSON 放入此檔。
- 不需 Node.js 執行網頁；OpenSpec CLI 本身的工具環境與 Django 程式分開。

## 自動驗證

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test tests
openspec validate build-classroom-quiz-mvp --strict
openspec validate optimize-buzzer-activity-flow --strict
openspec validate add-scoring-leaderboards --strict
```

測試包含提供單題／題組結構、不同題數與行列、角色與活動隔離、一次提交、多連線競態、結束邊界、重送、規範化判答、保密、並列名次、最快答錯匯出、來源變動及未知寫入結果的安全恢復。MemorySheets 及 mock 只驗證邏輯，不代表已連接真實 Google。

## 後續分工

以已通過基本流程與真實 Sheets 驗收的 MVP 作為後續開發基礎，先共同討論使用者測試回饋，再把確認的改善與擴充拆成後續 changes 分工。每個 change 都要對照現有 MVP 與共同需求，寫清楚新增／修改的行為並完成相應驗收；積分政策已由 `add-scoring-leaderboards` 落實，學習分析仍須先共同定義分析口徑。

9.4、9.5 是專題最終展示及交付階段的工作，保留未完成，不作為啟動下一個 change 的前置條件。開發期間持續保存 AI 對話、驗收證據與分工紀錄，待各項功能整合穩定後再更新正式 Demo 腳本、完整排演及彙整最終交付。主規格同步、變更核對與歸檔依各 change 的實際狀態安排，保留分支與 PR 歷史。

### 2026-11-25 後續補充

`add-question-groups` 已完成並封存；詳見 [題組 Change 封存內容](openspec/changes/archive/2026-11-25-add-question-groups/) 與 [題組 Google Sheets 驗收紀錄](docs/驗收紀錄-題組-Google-Sheets-2026-11-25.zh-TW.md)。本段為後續狀態補充，不修改上方原始 MVP 階段紀錄。

### 2026-11-28 活動流程優化

`optimize-buzzer-activity-flow` 已完成實作與驗收：開始活動後全部題組同步開放，學生可任意選題並提交；結束活動時一次停止提交並公布所有題組結果。題目敘述會從 Google Sheets 匯入快照並顯示在準備頁、教師頁與學生頁；跳轉面板以藍／綠／紅／灰區分已提交未公布、全對、有錯與未作答。詳見 [Change 內容](openspec/changes/optimize-buzzer-activity-flow/) 與 [Google Sheets／瀏覽器驗收紀錄](docs/驗收紀錄-優化活動流程-Google-Sheets-2026-11-28.zh-TW.md)。

### 2026-11-29 積分排行榜

`add-scoring-leaderboards` 已完成實作、測試、主規格同步與封存。公布後會顯示各題積分排行榜及活動總積分排行榜；只有答對者（題組須全對）依答對者速度順位前 3 名取得 3／2／1 分，答錯者保留原速度順位但得 0 分。排行榜支援題號切換、並列排名、正確性文字標示及計分方式 tooltip；完整測試共 63 項通過。詳見 [Change 封存內容](openspec/changes/archive/2026-11-29-add-scoring-leaderboards/)。
