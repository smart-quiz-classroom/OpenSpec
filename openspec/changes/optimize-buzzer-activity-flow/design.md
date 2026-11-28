# Design

## Context

目前 `activities.services.transition` 以逐題 `open`／`close` 控制流程，`QuestionGroup` 有每活動只能一筆 `OPEN` 的資料庫 constraint；`results.services.snapshot` 只回傳單一 `current`。提交服務已具備題組整組原子提交、request ID 重送、伺服器時間與結束邊界保護，這些契約需保留。`Question.text_snapshot` 與解析器已保存 Google Sheets 的題目敘述，但現有多數畫面仍未完整呈現。

## Goals / Non-Goals

**Goals:**

- 將活動狀態改為整場同步開始／結束，讓所有題組可並行提交。
- 讓 snapshot/API 同時提供全部題組、各組提交狀態、題目敘述與公布後結果。
- 以同一份伺服器結果驅動跳轉面板顏色與題目內容。
- 保持題組整組提交、子題判答、速度順位、學生資料隔離與匯出語意。

**Non-Goals:**

- 不加入積分排行榜、學習分析或新的判答演算法。
- 不改變 Google Sheets 動態填空對應、寫回範圍或最快組別匯出資格。
- 不做瀏覽器重新整理後的未提交草稿持久化；只有伺服器成功提交才是「已作答」。

## Decisions

### 1. 活動層級作為唯一開放／結束邊界

`start` 會在同一交易內把所有尚未進行題組／題目設為 `OPEN`，並以同一個 `started_at` 作為計時起點。`finish` 會在同一交易內把所有 `OPEN` 題組／題目設為 `REVEALED`，把仍未提交的題組標為 `NOT_RUN` 或等價的未作答結果，並寫入 `finished_at`。移除 `one_open_question_group` constraint；不再提供逐題 `open`／`close` 的正常控制路徑。

替代方案是保留每題獨立開放但由前端同時顯示，會造成後端仍有題目不可提交，也無法保證一次結束的原子邊界，因此不採用。

### 2. Snapshot 以題組集合取代單一 current

活動狀態回應新增按 `position` 排序的全部題組清單。每項包含題組號、題目敘述／子題敘述、狀態、目前登入組別的提交狀態及教師可見的即時資料；學生不可收到其他組答案或作答狀態。前端使用題組 ID 作為 DOM anchor 與跳轉面板識別，題組內子題仍以 `sub_position` 呈現。

提交 API 仍使用題組代表題目 ID 作為路由識別，服務層改為檢查活動為 `RUNNING` 且目標題組為 `OPEN`，不再要求它是唯一 `current`。

### 3. 題組顏色由狀態與結果分層決定

伺服器回應提供明確的導覽狀態：`pending`、`submitted`、`correct`、`incorrect`、`unanswered`。前端不自行依答案字串推導顏色。`submitted` 只在整組成功保存後出現；公布後以所有子題判答結果聚合，全部正確為綠色，任一錯誤為紅色，沒有提交為灰色。藍色只表示尚未公布的成功提交，不代表答對。

### 4. 題目敘述使用匯入快照並以純文字輸出

解析器既有的 `description`／`text_snapshot` 作為預覽、答案設定與課堂內容的共同來源。模板或 JavaScript 使用文字節點／安全文字渲染，保留換行但不執行 HTML。沒有敘述時不產生空白的大區塊。匯入重新確認時跟隨題目集合一起更新，活動開始後仍受凍結規則保護。

### 6. 資料庫與相容性遷移

新增 migration 移除只允許單一 `OPEN` 題組的條件 constraint；既有準備中資料不需資料轉換。若存在舊的進行中資料，migration／部署前需由操作說明要求先完成或回復該活動，避免舊逐題狀態與新整場語意混用。舊測試輔助函式與前端 `current` 依賴需一起更新，不保留隱式相容分支。

## Risks / Trade-offs

- [學生同時瀏覽大量題目造成頁面過長] → 使用固定定位、可收合的跳轉面板與題組 anchor；手機版允許面板改為浮動或底部控制。
- [snapshot 包含過多教師資料而外洩給學生] → 在伺服器依角色組裝 response；學生只收到自己的 `submitted`／`answers`，並新增 HTTP 隱私測試。
- [結束與提交競態] → 沿用寫入鎖、資料庫交易與同一活動狀態檢查，新增多題並行提交與整場結束邊界測試。
- [移除 constraint 後舊逐題程式仍允許錯誤狀態] → 先改服務層與 snapshot，再移除 constraint，並以完整測試套件確認不再存在 `current` 單題假設。
- [既有規格與本變更衝突] → 本 change 的 delta 明確修改 `activity-flow`、`answer-submissions`、`question-groups`、`guided-notes` 與 `quiz-results`；實作完成後再同步主規格與共同需求紀錄。

## Migration Plan

1. 建立並套用移除單一 OPEN constraint 的 Django migration。
2. 更新活動轉換、提交服務、結果 snapshot 與序列化資料，再更新教師／學生前端。
3. 執行單元、整合、併發、權限與 UI／HTTP 測試；確認既有 Google Sheets 匯出測試仍通過。
4. 以新活動完成教師與至少兩組學生的人工流程驗收。

若部署後發現流程問題，回復應用程式版本前先停止建立新活動；資料庫 migration 可反向套用的前提是沒有同一活動存在多個 `OPEN` 題組，否則需先以管理操作完成活動或將狀態收斂，再回復 constraint。Google Sheets 已寫入的外部結果不由本地 rollback 撤銷。
