# user-feedback Specification

## Purpose

提供一致、可辨識的操作完成通知，讓師生在不同頁面執行成功操作後都能以相同的 toast 樣式收到確認。

## Requirements

### Requirement: 共用 Toast 呈現

系統 SHALL 以一致的共用樣式呈現網站中的 toast 通知；通知文字及語意類型可依操作不同，但其結構與視覺模板 MUST 一致。

#### Scenario: 不同頁面的成功操作
- **WHEN** 使用者在不同頁面完成會顯示 toast 的操作
- **THEN** 各成功通知使用相同模板呈現，並保留各操作自己的確認文字

### Requirement: Toast 自動消失

系統 SHALL 讓共用 toast 在顯示 3 秒後自動消失，且不影響通知文字、類型或其他頁面操作。

#### Scenario: 成功通知自動消失
- **WHEN** 成功 toast 顯示滿 3 秒
- **THEN** 該 toast 從畫面移除

#### Scenario: 多則通知分別消失
- **WHEN** 多則 toast 同時顯示
- **THEN** 每則通知各自於顯示滿 3 秒後消失
