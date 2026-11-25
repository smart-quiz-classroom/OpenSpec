# API 與作答規則

所有寫入使用 POST、Django session 與 CSRF。`/api/` 錯誤使用 `{"error":"說明"}` 及適當 HTTP 狀態；未登入會要求登入。活動 owner 管理權及學生 participation 在後端檢查，網址中的 ID 不是授權。

| 介面 | 行為 |
| --- | --- |
| `/login/`、POST `/logout/` | 帳號登入登出 |
| GET／POST `/` | 教師列出／建立活動，學生只列出自己參加活動 |
| `/representatives/` | 教師建立自己的組別代表帳號 |
| `/activities/<id>/prepare/` | 教師名單、Google 匯入預覽與確認、標準答案設定 |
| POST `/activities/<id>/control/start/` | 完成名單、來源及全部答案才開始，需 version |
| POST `/activities/<id>/control/open/`、`close/` | 需 question_id 及 version，依序開放／結束當題 |
| POST `/activities/<id>/control/finish/` | 結束整場，需 version；尚未開放題標為未進行 |
| GET `/api/activities/<id>/state/` | 依角色／階段白名單產生狀態，不快取 |
| POST `/api/activities/<id>/questions/<qid>/submit/` | JSON answer、request_id；組別由 session 推導 |
| `/activities/<id>/export/` | 教師產生預覽、確認執行、查閱匯出紀錄與安全重試 |

提交內容示例（識別每次有效提交意圖，不是組別或裝置時間）：

```json
{"answer":"本組答案","request_id":"8ac39776-3ef1-4ee8-bc85-0184f72aa695"}
```

成功只回傳 saved、submission、replayed，不提前回傳判答、標準答案或速度排名。空白答案不占資格；答案上限 10000 字。原始文字保存，NFKC／strip／casefold 只用於判答。

同 request_id 及相同內容的重送取得原確認，不更新時間；不同內容、跨組或已作答後另送識別會被拒絕。成功請求可在題目結束後重查，不算逾時新提交。

速度依伺服器接受有效提交的 UTC 微秒時間，不是裝置時鐘或真正按鍵時間；不同完整值但畫面顯示同秒不等於並列。相同值為並列，名次 `1 + 嚴格較早的有效提交數`，例如 1、1、3 或 1、2、2、4。速度不因答錯而取消。

單程序以同一寫入鎖與短 SQLite IMMEDIATE 交易處理收件與結束；提交先完成就列入結果，結束先完成則拒絕新收件。時間倒退或資料庫儲存未完成不消耗資格。服務不能多 worker 啟動，否則此互斥假設不成立。

開始後凍結名單、題目及答案。OPEN 的學生狀態只含階段、當題及自己的提交確認，不包含其他組的答案、已提交組數、時間、正確性或順位。先前已公布題目仍可回顧；未來題目答案不會提前公開。

## 2026-11-25 後續補充

`add-question-groups` 已新增題組提交 API：題組使用完整 `answers` mapping，一次包含全部子題；成功回傳 `group_submission`。詳見封存 change 與題組驗收紀錄。
