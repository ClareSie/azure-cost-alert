# Spec Kit 功能規格 Prompt

可在 Spec Kit 的 specify 流程中使用以下 Prompt：

```text
請為一個小型 Azure 成本監控服務撰寫功能規格。

服務使用 Azure Functions Timer Trigger 每日執行一次，查詢一個已設定的
Azure 訂用帳戶成本。若超過設定門檻，使用 Slack Incoming Webhook 發送告警。

使用 Managed Identity 驗證 Azure 身分，並從 Azure Key Vault 取得 Slack
webhook。不可在程式碼、Prompt、測試、日誌或提交的設定檔中放入憑證、
Token 或 webhook 網址。

完成規格前，請列出尚待決定的事項：成本指標、報表期間、門檻金額、幣別、
排程與時區、成本資料延遲處理、支援的訂用帳戶 Scope、Azure 角色指派及
重複告警處理方式。不可自行編造答案；請記錄假設以供審查。

請為低於門檻、超過門檻、資料缺漏、查詢失敗、Key Vault 失敗及 Slack
失敗等情境加入驗收條件。自動化測試必須模擬雲端服務，不得傳送真實
Slack 訊息。

這是規格設計練習。不可宣稱程式已實作、測試或部署。
```

## 審查用 Prompt

需求草稿完成後，可要求 Coding Agent：

1. 依 Microsoft 最新文件確認套件名稱、API 操作、回應欄位、API 版本、
   角色及 Scope。
2. 找出假設或資安缺口，但不可默默修改需求。
3. 提出方案與任務；開始實作前必須等待人工核准。
