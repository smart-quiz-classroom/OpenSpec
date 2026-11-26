# Spec Delta

## ADDED Requirements

### Requirement: 匯入預覽確認 Modal

系統 SHALL 在完成學習單預覽後，以畫面上方的 modal 呈現匯入核對內容，並提供「確認匯入」與「取消」；modal 開啟時背景內容不可互動。預覽及取消操作 MUST 不修改目前已匯入的題目或標準答案。

#### Scenario: 開啟匯入核對 Modal
- **WHEN** 教師完成學習單匯入預覽
- **THEN** 系統在畫面上方開啟 modal，並將核對內容與確認操作置於前景

#### Scenario: 預覽既有活動的新學習單
- **WHEN** 教師已匯入學習單，並完成另一份學習單的預覽
- **THEN** modal 顯示新預覽及黃色重匯提醒，指出確認後會清除原答案設定

#### Scenario: 取消預覽
- **WHEN** 教師在 modal 選擇「取消」
- **THEN** modal 關閉，原有題目及答案設定保持不變

#### Scenario: 確認匯入
- **WHEN** 教師在 panel 選擇「確認匯入」
- **THEN** 系統以預覽內容取代本場題目及答案設定，並顯示「已匯入 {n} 題題目」toast；n 為匯入的可作答題目數，包含題組子題

### Requirement: 開啟原始 Google Sheet

系統 SHALL 讓活動所屬教師從匯出頁開啟該活動匯入的原始 Google Sheet 及對應分頁，且 MUST 在另一個瀏覽器分頁開啟。

#### Scenario: 查看匯入來源
- **WHEN** 教師在具有真實 Google Sheets 來源的活動匯出頁選擇「查看原始 Google Sheet」
- **THEN** 瀏覽器在新分頁開啟該試算表及匯入時使用的分頁

#### Scenario: 離線範例活動
- **WHEN** 活動的來源是離線測試範例且沒有真實試算表
- **THEN** 匯出頁不顯示可開啟的原始 Google Sheet 連結
