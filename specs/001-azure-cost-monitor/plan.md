# 實作方案：Azure 成本監控

**狀態：**Azure 與 Slack 串接草稿已編寫並以模擬服務測試；尚未部署

## 預計架構

```text
Azure Functions Timer Trigger
  ├─ Managed Identity ── HTTPS ──> Azure Cost Management API
  ├─ Managed Identity ── HTTPS ──> Azure Key Vault（需要通知時讀取）
  └─ HTTPS ──> Slack Incoming Webhook
```

第一版使用 Function 標準日誌。Application Insights 與私人網路是未來可選的
強化項目，不包含在基本方案中。

## 執行環境與相依套件

- Azure Functions，採用所選託管方案支援的 Python 程式模型。
- 使用 Azure Functions Python 函式庫（`azure-functions`）建立 Timer Trigger。
- 使用 Azure Identity SDK（`azure-identity`）的 Managed Identity 驗證。
  本機自動化測試以模擬服務進行，不讀取真實憑證。
- 查詢成本時使用 Azure Cost Management SDK（`azure-mgmt-costmanagement`）
  或有文件記載且受支援的 REST 操作；須先確認 Microsoft 最新文件中所需
  查詢與訂用帳戶的支援情形。
- 在 Azure 中使用 Azure Key Vault Secrets SDK（`azure-keyvault-secrets`）
  讀取 Slack webhook。
- 使用標準 HTTPS 用戶端呼叫 Slack Incoming Webhook。

實作前確認套件版本、SDK 操作介面、API 版本、成本指標、回應欄位、角色與
Scope。不可未查閱目前的官方文件，就直接採用 AI 產生的 SDK 範例。

## 已確認的需求與資料限制

- 每天台灣時間上午 9 點，查詢一個訂用帳戶按台灣時間日曆月累計的
  Actual Cost；日曆月自每月 1 日起算，不一定等同 Azure 帳單週期。
- 使用部署設定提供的每月預算與幣別；不查詢 Azure Budget 資源。
- 成本超過預算時發送 Slack 告警，持續超標可每天再次通知。
- 查詢失敗、資料缺漏或幣別不符時記錄錯誤，並嘗試發送獨立的 Slack 錯誤通知。
- [Microsoft 成本資料說明](https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/understand-cost-mgt-data)
  指出，當期成本在開立帳單前是估計值，可能延遲或修正；資料可用時間因
  訂用帳戶類型而異。通知應提示這項限制，不可假設查詢結果即時或完整。
- [Query API 文件](https://learn.microsoft.com/en-us/rest/api/cost-management/query/usage?view=rest-cost-management-2026-06-01)
  提供自訂期間，但尚未確認台灣時間月邊界能否精確反映成本歸屬；部署前
  須驗證，不能假設排程時區與查詢日期邊界相同。只查當月，接受上月延遲
  到達的成本可能漏檢。
- 串接草稿使用 SDK 查詢 Actual Cost，對缺少資料、額外分頁或多筆彙總
  回應採失敗處理；不會把不完整結果當成完整成本。

## 身分與權限

在 Azure 使用 Function Managed Identity。預計權限如下：

- 查詢成本：評估在最小且受支援的訂用帳戶或計費 Scope 指派
  `Cost Management Reader`。
- 讀取機密：在存放 webhook 的 Key Vault Scope 評估指派
  `Key Vault Secrets User`。

確認這些角色指派適用於目標訂用帳戶的成本存取模式及 Key Vault 授權模式。
不可只為了讓測試通過就授予 Contributor 或 Owner。

## 設定與機密儲存

將非機密設定（訂用帳戶 Scope、門檻、幣別、報表期間、排程及 Key Vault
識別資訊）放在應用程式設定中。在 Azure 將 Slack webhook 存於 Key Vault；
本機開發則使用僅供本機的機密來源，並確保 Git 忽略本機機密檔案。

## 錯誤處理與日誌

- 記錄執行識別碼、報表期間、查詢結果、門檻判斷及通知結果。
- 絕不可記錄 webhook、存取權杖或敏感的原始帳單回應。
- 將沒有資料、資料不完整、權限錯誤、API 錯誤及 Slack 傳送失敗分開處理。
- 成本查詢錯誤或資料缺漏時嘗試錯誤通知；Key Vault 或 Slack 失敗時明確
  記錄通知失敗，不遞迴傳送錯誤通知。
- 幣別不符時不比較金額，並嘗試發送錯誤通知。
- 暫時性失敗最多三次嘗試（含首次），一般等待 5 秒、10 秒；遵守服務的
  重試等待標頭。權限或設定錯誤不重試。Slack 逾時允許重試，可能重複發送。
- 實作前確認 SDK 自帶重試與執行時間上限，避免重複套用重試或提前違反
  服務要求的等待時間。

## 測試方式

- 為門檻比較、幣別不符、成本資料缺漏及訊息格式撰寫單元測試。
- 以 Mock 測試 Cost Management 查詢、Key Vault 讀取及 Slack 成功／失敗；
  自動化測試不可傳送真實訊息。
- 使用者明確設定測試用機密後，可選擇在專用 Slack 測試頻道進行手動 Smoke Test。
- 部署前確認成本資料新鮮度；若可行，在非正式訂用帳戶進行端對端測試。

## 託管方案選擇

此工作每日執行一次且預期執行時間短，優先考慮 Azure Functions，以免管理
持續運行的 VM 與作業系統。這是依工作負載做出的選擇，不代表費用一定較低。
正式使用前，須比較 Functions 託管方案、儲存、監控與執行限制，以及 VM
相關成本。

## 部署概要

1. 建立 Function App 及所需的託管與儲存資源。
2. 啟用系統指派或使用者指派的 Managed Identity。
3. 在確認的 Scope 指派已驗證的最小權限角色。
4. 建立 Key Vault 機密，並設定 Function 的非機密設定。
5. 部署應用程式，確認日誌、排程、成本結果及 Slack 通知，且不洩漏機密。

目前已編寫 Azure／Slack 介接草稿，並以模擬服務測試；尚未連接真實服務、
建立 Azure 資源或部署。台灣時間月份的 Azure 成本歸屬仍待驗證。
