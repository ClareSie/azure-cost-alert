# azure-cost-alert｜Azure 成本監控

以規格驅動方式設計的 Azure 每日成本告警示範專案。

## 目前狀態

目前包含本機 Demo，以及 Azure Functions、Cost Management、Key Vault 和
Slack 串接程式。部署後仍須驗證實際 Azure 權限、成本查詢與 Slack 通知。

## 本機假資料 Demo

使用專案虛擬環境執行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
.\.venv\Scripts\python.exe .\cost_monitor_demo.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Demo 展示低於門檻、超過門檻、資料缺漏與查詢失敗。全程不連線 Azure
或 Slack，因此不需要 Azure 訂用帳戶或 Slack 頻道。

`cost_monitor.py` 提供成本判斷、錯誤通知和重試流程；
`function_app.py` 與 `azure_adapters.py` 提供排程及外部服務介接。
成本期間使用 UTC 日曆月，不是台灣時間日曆月；月份在台灣時間每月
1 日上午 8 點切換。成本資料仍可能延遲或修正。

上述單元測試中的成本與通知服務皆為模擬，測試未使用真實服務或機密。

## Azure 串接草稿

在專案虛擬環境安裝相依套件：

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Function 的計畫排程是每天 UTC 01:00，即台灣時間 09:00；
必須使用 Functions 預設 UTC 排程時區，不設定 `WEBSITE_TIME_ZONE`。
部署設定需要 `AZURE_SUBSCRIPTION_ID`、`MONTHLY_BUDGET`、
`BUDGET_CURRENCY`、`KEY_VAULT_URL`、`SLACK_SECRET_NAME` 與
`SUBSCRIPTION_LABEL`；這些設定不得包含 webhook 本身。
在 Azure 使用系統指派 Managed Identity，並從 Key Vault 取得 webhook。
成本查詢初步評估在訂用帳戶範圍授予 `Cost Management Reader`；Key Vault
使用 Azure RBAC 模式時，評估授予 `Key Vault Secrets User`。實際權限與
Scope 仍需依訂用帳戶、計費類型及 Vault 授權模式驗證。

部署前須確認訂用帳戶與 Key Vault 的最小權限、Azure Functions 託管
方案及儲存設定，並完成真實環境測試。

目前若 Azure 回傳多頁、多筆彙總、空資料或無法解析的資料，程式會視為
資料不完整並通知錯誤，不會以第一頁或零成本宣稱成功。上線前需確認目標
訂用帳戶的實際回應；若需分頁，應補上完整分頁處理並測試。成本資料仍
可能延遲，且本設計不重查上個月。

SDK 版本與 API 參考：目前固定 `azure-mgmt-costmanagement==5.0.0`，
其預設查詢 API 為 `2025-03-01`；參考 [Microsoft Query API 文件](https://learn.microsoft.com/en-us/rest/api/cost-management/query/usage?view=rest-cost-management-2025-03-01)
及 [Functions Timer 文件](https://learn.microsoft.com/en-us/azure/azure-functions/functions-bindings-timer)。

## 規格驅動流程

1. 閱讀專案原則：`.specify/memory/constitution.md`。
2. 閱讀需求規格：`specs/001-azure-cost-monitor/spec.md`。
3. 閱讀技術方案：`specs/001-azure-cost-monitor/plan.md`。
4. 閱讀實作與驗證清單：`specs/001-azure-cost-monitor/tasks.md`。
5. 確認文件內容後，再進行應用程式實作與測試。

文件採用 Spec Kit 常見的規格、方案與任務分層方式。目前是規劃文件，
不代表已透過 Spec Kit CLI 初始化或驗證專案。

## 資安原則

- 不可將 Azure 憑證、存取權杖、Slack webhook 網址或成本匯出資料提交至版本庫。
- 部署至 Azure 時，以 Managed Identity 存取 Azure 服務，並將 Slack webhook
  存放於 Azure Key Vault。
- 本機開發時，使用僅供本機的環境變數或機密儲存方式。
- Repo 指示是給 AI 的開發指引，不是技術上的安全阻擋；發佈前仍須審查
  AI 產出並執行機密掃描。

## 尚待確認

- 部署時設定告警門檻與幣別。
- 確認 Managed Identity 可查詢的訂用帳戶與成本範圍。
- 確認 Azure 成本查詢回應結構與幣別符合需求。
- 依排程評估 Azure Functions 託管方案與費用。
