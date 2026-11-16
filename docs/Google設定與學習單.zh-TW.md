# Google 設定與學習單

## 真實整合前置

目前使用本機服務帳號方案；教師的系統登入帳號與 Google 身分不同。已用使用者準備的服務帳號實際讀取原生 Google 試算表，連線與讀取權限驗證通過；單題版亦已經 Django 預覽及確認匯入，完整作答及寫回仍待驗收，fixture／mock 不能取代這部分。

1. 在自己可管理的 Google Cloud 專案啟用 Google Sheets API，建立服務帳號。
2. 下載服務帳號憑證至 **repository 以外** 的私人位置，不放進文件、Git、聊天或影片。
3. 複製一份 Guided Notes 作為可修改的測試副本，將該副本分享給服務帳號 email，給予編輯權限。不要使用唯讀的課程原範本進行寫回。
4. 在啟動 Django 的 PowerShell 設定本機路徑：

```powershell
$env:GOOGLE_APPLICATION_CREDENTIALS = 'D:\private\quiz-service-account.json'
.\dev.cmd
```

路徑只是示意，須換成實際私人檔案位置。應用程式使用 Sheets scope，且實際存取受服務帳號分享權限限制；不使用網域全域委派。Google 讀寫錯誤只顯示受控訊息，不回傳原始憑證或 API 請求。

本機也可在忽略的 `.local/google-credentials-path.txt` 保存憑證的完整檔案路徑（一行 UTF-8 文字，不是金鑰內容）。`dev.cmd` 會在沒有預先設定環境變數時載入該路徑；此檔案及實際憑證均不可提交。環境變數仍優先，沒有設定本機路徑的其他成員不受影響。

5. 從 Google Sheets URL 的 `/d/<ID>/` 取得試算表 ID；分頁 `gid` 為 URL 中 `gid=` 後的整數。準備頁填入連結／ID 與 gid，按預覽。
6. 確認題數、題號及目標作答格，再確認匯入。以一場短活動驗證原填空寫回及非目標內容／格式未變。

官方參考：[服務帳號](https://developers.google.com/identity/protocols/oauth2/service-account)、[Google Sheets 讀取](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/get)、[答案值批次寫入](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/batchUpdate)。

## 支援格式

- 來源必須是原生 Google 試算表。若仍為上傳的 Excel／Office 檔，即使能在瀏覽器編輯，Sheets API 仍可能回覆 `FAILED_PRECONDITION`。請用「檔案 → 儲存為 Google 試算表」建立原生副本，再核對副本的服務帳號分享權限，改用新連結及 gid。
- 目前支援單題簡答，分頁有唯一「題號」標頭與「作答」標頭；「題目」欄可供結構判定，學生端只須看到題號。
- 標頭列、題目列及作答欄可移動，題數不固定。題號需非空白且唯一；同題作答格位於該題同列。
- 支援單列內合併的題目／作答格；作答區域對應合併起始格。跨題合併的作答格、公式目標、重複題號及題組延續列需先修正。
- 題組範例目前明確拒絕，不能將四個主題號／六個子題填空靜默少匯入。
- 無法自動辨識作答欄時，可在預覽前展開「手動校正填空對應」，每行 `題號,A1座標`。這是依每份來源校正，不是程式固定座標。
- 匯入後，標準答案在準備頁由教師設定；提供的題目 fixture 沒有附答案，不由程式猜答案。

## 匯出與復原

活動結束後預覽每題最快組別的原始答案。單一最快只寫原文字；最快並列則同格分行保存 `組名：原始答案`；無有效提交題目不改原格。

執行前檢查題號、位置、來源結構及預覽原值。來源若被插入列、改題或作答格被他人修改，停止過期計畫並重新核對。Google 寫回僅傳確認的答案格、使用 RAW 值，不把 `=` 開頭的答案當公式。

寫入後回讀一致才顯示成功。逾時或程序中斷會留下「待核對」／「寫入中」；操作原紀錄的安全重試會先查遠端：已全部寫好則完成確認，全部仍為原值才可再寫，混合或其他值則要求人工核對。不要建立新計畫繞過未處理的匯出。

Google 的讀、寫、回讀不等於資料庫交易；操作期間避免同時編輯來源。需要撤回遠端內容時，由教師根據匯出紀錄的原值核對後手動還原，不因本機 rollback 就認定遠端已還原。
