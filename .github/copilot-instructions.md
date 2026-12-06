# Copilot 開發指示

- 修改專案檔案前，先閱讀 `.specify/memory/constitution.md` 與功能規格。
- 不可超出已核准的功能範圍實作。
- 不可在程式碼、測試、日誌、Prompt 或提交的檔案中放入真實憑證、API Key、
  Token、webhook 網址或成本匯出資料。
- 部署至 Azure 時使用 Managed Identity，並從 Key Vault 取得 Slack webhook。
  本機測試請使用模擬服務或僅供本機的機密。
- 依據 Microsoft 最新文件確認 Azure SDK 套件名稱、API 操作、回應欄位與
  角色需求；如有不確定之處，必須明確說明。
- 明確區分查詢錯誤、成本資料缺漏及通知失敗；不可將失敗偽裝成費用為零且成功。
- 為實作中的行為新增或更新精簡測試。除非實際執行，否則不可宣稱測試或部署成功。
- 未經需求核准，不可加入 VNet、Private Endpoint 或 Application Insights。
