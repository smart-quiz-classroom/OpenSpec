# Tasks

## 1. 活動狀態與資料庫邊界

- [x] 1.1 更新活動／題組 transition，使開始活動在同一交易內將所有題組與子題設為 OPEN、記錄共同開始時間，並以 `tests.test_buzzer_flow` 驗證。
- [x] 1.2 更新整場結束流程，使所有題組同時停止提交、已提交結果進入公布狀態、未提交題組標示未作答並記錄結束時間；以 `tests.test_buzzer_flow` 驗證結束邊界。
- [x] 1.3 建立 Django migration 移除單一 OPEN 題組 constraint，並以 `makemigrations --check` 與新流程測試驗證。
- [x] 1.4 移除正常流程對逐題 open／close 與唯一 current 的依賴，更新教師控制測試，確認教師只看到整場開始／結束控制。

## 2. 提交與結果服務

- [x] 2.1 修改提交服務允許活動中任一 OPEN 題組提交，保留題組整組原子性、request ID 重送、每組每題一次及伺服器時間；以 `tests.test_buzzer_flow` 驗證非順序與題組整組提交。
- [x] 2.2 以同一活動鎖定／交易處理任一題組提交與整場結束，並更新 `tests.test_concurrency` 驗證提交／整場結束邊界。
- [x] 2.3 重構活動 snapshot/API 回傳全部題組、題目敘述、當前組別提交狀態與公布結果；以 `tests.test_buzzer_flow` 驗證全部題組與狀態欄位。
- [x] 2.4 新增題組導覽狀態聚合：未作答灰色、已提交未公布藍色、公布全對綠色、公布有錯紅色；以 `tests.test_buzzer_flow` 驗證部分答錯為紅色。

## 3. Google Sheets 題目敘述

- [x] 3.1 確認解析與匯入保存每個單題／子題的 text snapshot，並在預覽表新增題號右側的題目敘述欄；以 `tests.test_parsing` 驗證單題／題組動態敘述資料。
- [x] 3.2 更新標準答案設定畫面，使題目敘述位於題號／子題識別下方；以準備頁模板結構驗證對應。
- [x] 3.3 更新教師與學生課堂資料及畫面，在題號下方顯示安全純文字題目敘述；以 `tests.test_buzzer_flow` 驗證文字快照輸出。

## 4. 課堂前端與互動

- [x] 4.1 將教師／學生課堂頁由單一 current 改為依序顯示全部題組，並以題組 ID 建立可捲動 anchor；以 `tests.test_buzzer_flow` 驗證新課堂結構。
- [x] 4.2 加入右側可拖曳、可收合的題組跳轉面板，面板只顯示主題號並依 snapshot 狀態更新顏色；以課堂 DOM／JavaScript 檢查與 `tests.test_buzzer_flow` 驗證。
- [x] 4.3 為學生每題獨立呈現提交狀態；成功提交後只鎖定該題組輸入，失敗或未確認不得變成藍色；以 snapshot 與課堂測試驗證伺服器恢復狀態。
- [x] 4.4 更新教師即時檢視與活動結束回顧，確保所有題組同時公布且保留各題組排名、子題正確性與未作答狀態；以 quiz／HTTP 測試驗證。

## 5. 測試與驗收

- [x] 5.1 更新既有活動流程、題組、提交、結果與 HTTP 測試，移除逐題流程假設並驗證既有權限、重送、匯出與資料隔離仍通過。
- [x] 5.2 新增多組、多題、非順序提交、同時提交、整場結束競態與學生隱私測試；驗證 Django 測試套件各測試模組通過。
- [x] 5.3 以實際 Google Sheets 測試副本驗證題目敘述匯入、準備頁顯示、課堂顯示及既有答案寫回不受影響，保存不含憑證的驗收紀錄。
- [x] 5.4 完成教師與至少兩組學生的人工端到端驗收：開始、任意選題、藍／綠／紅／灰跳轉狀態、整場結束與全部結果回顧；記錄瀏覽器與畫面證據。
- [x] 5.5 執行 OpenSpec validation、Django system check、migration check、JavaScript syntax check，以及各測試模組，確認規格與實作一致。

## Workflow follow-up

- 實作與驗收完成後，執行 `$openspec-verify-change` 驗證本 change。
- 審閱通過後，執行 `$openspec-archive-change`，再同步主規格與共同需求文件中的活動流程描述。
