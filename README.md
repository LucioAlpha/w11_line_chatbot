# W11 作業：股票 LINE Bot

> **繳交方式**：將你的 GitHub repo 網址貼到作業繳交區
> **作業性質**：個人作業

---

## 作業目標

利用上週設計的 Skill，開發一個股票相關的 LINE Bot。
重點不是功能多寡，而是你設計的 **Skill 品質**——Skill 寫得越具體，AI 產出的程式碼就越接近可以直接執行。

---

## 功能要求（擇一實作）

| 功能 | 說明 |
| --- | --- |
| AI 分析股票 | 使用者說股票名稱，Gemini 給出分析 |
| 追蹤清單 | 儲存使用者的自選股清單到 SQLite |
| 查詢即時價格 | 整合 yfinance 或 twstock 取得股價 |

> 以「可以執行、能回覆訊息」為目標，不需要複雜

---

## 繳交項目

你的 GitHub repo 需要包含：

| 項目 | 說明 |
| --- | --- |
| `app.py` | LINE Webhook + Gemini + SQLite 後端 |
| `requirements.txt` | 所有套件 |
| `.env.example` | 環境變數範本（不含真實 token） |
| `.agents/skills/` | 至少包含 `/linebot-implement` Skill |
| `README.md` | 本檔案（含心得報告） |
| `screenshots/chat.png` | LINE Bot 對話截圖（至少一輪完整對話） |

### Skill 要求

`.agents/skills/` 至少需要包含：

- `/linebot-implement`：產出 LINE Bot 主程式（必要）
- `/prd` 或 `/architecture`：延用上週的
- `/commit`：延用上週的

---

## 專案結構

```
w11_line_chatbot/
├── .agent/
│   └── skills/
│       ├── prd/SKILL.md
│       ├── linebot-dev/SKILL.md
│       ├── architecture/SKILL.md
│       ├── implement/SKILL.md
│       └── commit/SKILL.md
├── data/                    # SQLite 資料庫目錄（自動建立，不 commit）
│   └── bot.db
├── docs/
│   └── architecture.md
├── screenshots/
│   └── chat.png
├── app.py                   # FastAPI 主程式（Webhook + 指令處理 + AI 對話）
├── database.py              # SQLite 資料層（使用者、互動紀錄、追蹤清單）
├── requirements.txt
├── .env_example             # 環境變數範本（可 commit）
├── .env                     # 實際環境變數（不可 commit）
└── README.md
```

> `.env` 和 `data/` 目錄已加入 `.gitignore`，不會被 commit

---

## 啟動方式

```bash
# 1. 建立虛擬環境
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS / Linux:
# source venv/bin/activate

# 2. 安裝套件
pip install -r requirements.txt

# 3. 設定環境變數
# Windows:
copy .env_example .env
# macOS / Linux:
# cp .env_example .env
# 編輯 .env，填入 LINE_CHANNEL_ACCESS_TOKEN、LINE_CHANNEL_SECRET、GEMINI_API_KEY

# 4. 啟動 FastAPI（data/bot.db 會自動建立）
uvicorn app:app --reload --port 8000

# 5. 另開終端機啟動 ngrok
ngrok http 8000
# 複製 https 網址，填入 LINE Developers Console 的 Webhook URL（路徑加上 /webhook）
# 格式：https://xxxx.ngrok-free.app/webhook
# 點「Verify」確認連線正常後，掃 QR Code 加好友開始測試
```

### 支援的指令

| 指令 | 說明 |
| --- | --- |
| `/stock <代碼>` | 查詢即時股價（台股：`2330`，美股：`AAPL`） |
| `/watch list` | 一鍵查詢追蹤清單所有股票 |
| `/watch add <代碼>` | 新增股票至追蹤清單（上限 10 支） |
| `/watch remove <代碼>` | 從追蹤清單移除股票 |
| `/analyze <代碼>` | AI 分析近 30 日走勢（含均線、成交量） |
| `/clear` | 清除 AI 對話記憶 |
| `/help` | 顯示所有指令說明 |
| 直接輸入文字 | 與 AI（股小智）進行日常對話 |

---

## 心得報告

**姓名**：
**學號**：

**Q1. 你在 `/linebot-implement` Skill 的「注意事項」寫了哪些規則？為什麼這樣寫？**

> （在此填寫）

---

**Q2. 你的 Skill 第一次執行後，AI 產出的程式直接能跑嗎？需要修改哪些地方？修改後有沒有更新 Skill？**

> （在此填寫）

---

**Q3. 你遇到什麼問題是 AI 沒辦法自己解決、需要你介入處理的？**

> （在此填寫）

---

**Q4. 如果你要把這個 LINE Bot 讓朋友使用，你還需要做什麼？**

> （在此填寫）