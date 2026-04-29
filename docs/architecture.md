# 系統架構設計文件（ADD）：LINE Bot 智慧股票查詢聊天機器人

---

## 1. 文件基本資訊（Document Metadata）

| 欄位 | 內容 |
|------|------|
| **文件標題** | LINE Bot 智慧股票查詢聊天機器人 — 系統架構設計 |
| **版本號** | v1.0 |
| **作者 / 負責人** | 開發團隊 |
| **建立日期** | 2026-04-29 |
| **更新日期** | 2026-04-29 |
| **審核人員** | 技術主管、資深工程師 |
| **關聯文件** | [PRD v1.0](./PRD.md) |

---

## 2. 架構概覽（Architecture Overview）

### 系統簡介

本系統為一個部署於 LINE Messaging API 平台上的智慧聊天機器人，以 FastAPI 作為後端 Web 框架接收 LINE Webhook 事件，整合 Google Gemini 2.5 Flash API 提供自然語言對話能力，並透過 yfinance 函式庫查詢台股與美股即時股價，最終透過 LINE Reply API 回傳格式化結果給使用者。

### 架構風格

採用 **分層架構（Layered Architecture）** 搭配 **非同步事件驅動（Async Event-Driven）** 處理模式：

- **分層**：將系統切分為 Webhook 接收層、業務邏輯層、外部服務整合層三層，職責清晰、易於維護與擴展。
- **非同步**：利用 Python `asyncio` 確保 Webhook 路由立即回傳 `200 OK`，耗時的 AI / 股票查詢在背景執行，避免 LINE 的 reply token 30 秒過期問題。

### 高階架構圖（High-Level Diagram）

```mermaid
graph TD
    User["👤 使用者\n（LINE App）"]
    LINE["☁️ LINE Platform\n（Messaging API）"]
    Bot["🖥️ LINE Bot 後端\n（FastAPI on Python）"]
    Gemini["🤖 Google Gemini\n2.5 Flash API"]
    Stock["📈 股票資料\n（yfinance / TWSE）"]
    Memory["🧠 對話記憶\n（In-Memory Dict）"]

    User -->|"傳送訊息"| LINE
    LINE -->|"Webhook POST /webhook"| Bot
    Bot -->|"Reply Message"| LINE
    LINE -->|"顯示回應"| User

    Bot -->|"自然語言對話"| Gemini
    Bot -->|"查詢股價"| Stock
    Bot -->|"讀寫對話歷史"| Memory
```

---

## 3. 技術選型（Technology Stack）

| 層次 | 技術選擇 | 選擇理由 |
|------|---------|---------|
| **後端語言** | Python 3.11+ | 生態系豐富、async 支援完善、與 Gemini SDK 及 yfinance 相容性最佳 |
| **Web Framework** | FastAPI | 原生 async/await 支援、自動產生 OpenAPI 文件、效能優於 Flask、型別提示減少 bug |
| **LINE Bot SDK** | line-bot-sdk-python v3 | 官方維護、v3 支援 async client、型別安全 |
| **AI 對話** | Google Gemini 2.5 Flash API（`google-genai`） | 符合 PRD 規定；Flash 版本回應速度快、成本低，適合聊天場景 |
| **股票資料** | yfinance（MVP）| 免費、無需申請 API Key、支援台股（`.TW` suffix）與美股、易於整合 |
| **對話記憶** | Python `dict`（In-Memory） | MVP 階段無需持久化；結構簡單、存取速度快；重啟清除符合 PRD 合規性要求 |
| **環境變數管理** | python-dotenv | 標準做法、與 `.env` 檔整合、防止金鑰 hardcode |
| **ASGI 伺服器** | Uvicorn | FastAPI 官方推薦、效能優異、支援 HTTP/1.1 與 WebSocket |
| **開發 Tunnel** | ngrok | 快速建立 HTTPS tunnel，讓 LINE Webhook 可連到本機 |
| **部署平台（GA）** | Render / GCP Cloud Run | 支援 Docker 部署、免費方案可用於展示、自動 HTTPS |
| **版本控制** | Git + GitHub | 標準開發協作流程 |

---

## 4. 系統元件設計（Component Design）

### 元件關係圖

```mermaid
graph LR
    subgraph FastAPI Application
        WebhookRouter["WebhookRouter\n/webhook POST"]
        EventDispatcher["EventDispatcher\n事件分發器"]
        CommandHandler["CommandHandler\n指令處理器"]
        ChatHandler["ChatHandler\nAI 對話處理器"]
        StockHandler["StockHandler\n股票查詢處理器"]
    end

    subgraph Services
        GeminiService["GeminiService\nAI 對話服務"]
        StockService["StockService\n股票查詢服務"]
        MemoryService["MemoryService\n對話記憶服務"]
        LineService["LineService\n訊息回覆服務"]
    end

    subgraph External
        LINE_API["LINE Messaging API"]
        Gemini_API["Gemini 2.5 Flash API"]
        YFinance["yfinance"]
    end

    WebhookRouter --> EventDispatcher
    EventDispatcher --> CommandHandler
    EventDispatcher --> ChatHandler
    CommandHandler --> StockHandler
    CommandHandler --> MemoryService
    ChatHandler --> GeminiService
    ChatHandler --> MemoryService
    StockHandler --> StockService
    GeminiService --> Gemini_API
    StockService --> YFinance
    LineService --> LINE_API
    CommandHandler --> LineService
    ChatHandler --> LineService
```

### 元件詳細說明

#### C-01：WebhookRouter

| 屬性 | 說明 |
|------|------|
| **職責** | 接收 LINE Platform 的 Webhook POST 請求；驗證 `X-Line-Signature`；解析事件列表；立即回傳 `200 OK` |
| **介面** | `POST /webhook` |
| **依賴** | `line-bot-sdk WebhookParser`、EventDispatcher |
| **資料流** | LINE Platform → HTTP POST → 簽章驗證 → 解析 events → 背景派送 → 回傳 200 |

#### C-02：EventDispatcher

| 屬性 | 說明 |
|------|------|
| **職責** | 判斷事件類型（MessageEvent / FollowEvent 等）及訊息類型（Text / Image 等），路由至對應 Handler |
| **介面** | `dispatch(event)` |
| **依賴** | CommandHandler、ChatHandler |
| **資料流** | event → 類型判斷 → 路由至 Handler |

#### C-03：CommandHandler

| 屬性 | 說明 |
|------|------|
| **職責** | 解析 `/` 開頭的指令（`/stock`、`/clear`、`/help`）並執行對應邏輯 |
| **介面** | `handle_command(text, user_id, reply_token)` |
| **依賴** | StockHandler、MemoryService、LineService |
| **資料流** | 文字指令 → 解析指令類型 → 呼叫子服務 → 透過 LineService 回覆 |

#### C-04：ChatHandler

| 屬性 | 說明 |
|------|------|
| **職責** | 處理一般對話文字；從 MemoryService 取得歷史；呼叫 GeminiService；更新記憶；回覆使用者 |
| **介面** | `handle_chat(text, user_id, reply_token)` |
| **依賴** | GeminiService、MemoryService、LineService |
| **資料流** | 文字 → 讀取歷史 → 呼叫 Gemini → 更新記憶 → 回覆 |

#### C-05：GeminiService

| 屬性 | 說明 |
|------|------|
| **職責** | 封裝 Google Gemini 2.5 Flash API 呼叫；管理系統提示詞；截斷超長回應 |
| **介面** | `chat(user_id, user_text, history) -> str` |
| **依賴** | `google-genai` SDK、Gemini 2.5 Flash API |
| **資料流** | 文字 + 歷史 → Gemini API → AI 回應文字 |

#### C-06：StockService

| 屬性 | 說明 |
|------|------|
| **職責** | 封裝 yfinance 股票查詢；處理台股（加 `.TW`）與美股 Ticker；格式化回傳字串 |
| **介面** | `query_stock(symbol) -> str` |
| **依賴** | `yfinance` |
| **資料流** | 股票代碼 → yfinance 查詢 → 格式化字串 |

#### C-07：MemoryService

| 屬性 | 說明 |
|------|------|
| **職責** | 以 `user_id` 為 key 維護對話歷史（最多 10 輪，滑動視窗）；提供清除介面 |
| **介面** | `get(user_id)`, `append(user_id, role, text)`, `clear(user_id)` |
| **依賴** | Python `dict`（In-Memory） |
| **資料流** | user_id → 讀取/寫入/清除記憶體中的對話列表 |

#### C-08：LineService

| 屬性 | 說明 |
|------|------|
| **職責** | 封裝 LINE Reply API 呼叫；統一訊息長度截斷（5000 字元上限）；錯誤時 fallback |
| **介面** | `reply(reply_token, text)` |
| **依賴** | `line-bot-sdk v3 AsyncMessagingApi` |
| **資料流** | reply_token + text → LINE Reply API → 使用者收到訊息 |

---

## 5. 資料架構（Data Architecture）

### 核心資料模型

#### 對話記憶（In-Memory）

```mermaid
erDiagram
    USER_MEMORY {
        string user_id PK
        list history
        datetime last_updated
    }
    CONVERSATION_TURN {
        string role "user 或 model"
        string content
        datetime timestamp
    }
    USER_MEMORY ||--o{ CONVERSATION_TURN : "contains (max 10)"
```

**儲存結構（Python dict）：**
```
{
  "U1234567890abcdef": [
    {"role": "user",  "content": "台積電股價多少？"},
    {"role": "model", "content": "台積電（2330）現價 $1,020 TWD ..."},
    ...  // 最多 10 筆，FIFO 滑動視窗
  ]
}
```

### 資料儲存策略

| 資料類型 | 儲存位置 | 生命週期 | 說明 |
|---------|---------|---------|------|
| 對話歷史 | In-Memory dict | 服務執行期間 | 重啟後清除，符合隱私合規 |
| 環境變數（API Keys） | `.env` + OS 環境變數 | 永久（部署設定） | 禁止寫入資料庫或程式碼 |
| 股票即時資料 | 不儲存（即查即用） | 無 | 直接從 yfinance 取得，不快取 |

### API 呼叫序列圖

```mermaid
sequenceDiagram
    participant User as 👤 使用者
    participant LINE as ☁️ LINE Platform
    participant Bot as 🖥️ FastAPI Bot
    participant Gemini as 🤖 Gemini API
    participant Stock as 📈 yfinance

    User->>LINE: 傳送訊息「台積電股價？」
    LINE->>Bot: POST /webhook（X-Line-Signature）
    Bot-->>LINE: 200 OK（立即回傳）
    Note over Bot: 背景 asyncio.create_task()
    Bot->>Bot: 驗證簽章 → 解析事件
    Bot->>Bot: 判斷為一般對話（非指令）
    Bot->>Bot: MemoryService.get(user_id)
    Bot->>Gemini: 傳送訊息 + 對話歷史
    Gemini-->>Bot: AI 回應文字
    Bot->>Bot: MemoryService.append(...)
    Bot->>LINE: Reply API（reply_token, 回應文字）
    LINE->>User: 顯示 AI 回應

    User->>LINE: 傳送「/stock AAPL」
    LINE->>Bot: POST /webhook
    Bot-->>LINE: 200 OK
    Bot->>Bot: 解析為 /stock 指令
    Bot->>Stock: yfinance.Ticker("AAPL").fast_info
    Stock-->>Bot: 股價資料
    Bot->>Bot: 格式化股票字串
    Bot->>LINE: Reply API（格式化訊息）
    LINE->>User: 顯示股票資訊
```

---

## 6. API 設計（API Design）

Bot 本身僅對 LINE Platform 暴露一個 Webhook 端點，及一個健康檢查端點。

| 方法 | 路徑 | 描述 | 請求 Header | 回應 |
|------|------|------|------------|------|
| `POST` | `/webhook` | 接收 LINE Webhook 事件 | `X-Line-Signature: <HMAC-SHA256>` | `200 OK` / `400 Bad Request` |
| `GET` | `/health` | 服務健康檢查（部署平台使用） | — | `{ "status": "ok" }` |

### 統一錯誤回應（LINE 端）

Bot 對使用者的錯誤回應統一格式：

```
⚠️ <錯誤說明>，<具體建議行動>。
```

範例：
- `⚠️ 查無此股票代碼，請確認後重試。`
- `⚠️ AI 服務暫時無法使用，請稍後再試。`
- `⚠️ 不認識這個指令，輸入 /help 查看支援的指令。`

---

## 7. 安全性設計（Security Design）

| 面向 | 設計決策 |
|------|---------|
| **Webhook 簽章驗證** | 使用 `LINE_CHANNEL_SECRET` 對每個 Webhook 請求驗證 `X-Line-Signature`（HMAC-SHA256）；驗證失敗立即回傳 HTTP 400 |
| **API 金鑰保護** | 所有金鑰（LINE Token、Gemini Key）僅透過環境變數讀取，嚴禁 hardcode；`.env` 加入 `.gitignore` |
| **個資保護** | 對話歷史僅存於記憶體，不寫入任何持久化儲存；服務重啟後自動清除 |
| **傳輸層加密** | 所有對外通訊（LINE API、Gemini API）均使用 HTTPS/TLS |
| **輸入驗證** | 股票代碼查詢前先過濾特殊字元；指令解析使用白名單而非黑名單 |
| **Rate Limiting（GA）** | 未來可於 Nginx / Cloud Run 前端加入 Rate Limiting，防止惡意刷訊息 |

---

## 8. 部署架構（Deployment Architecture）

### 環境規劃

| 環境 | 用途 | 部署方式 |
|------|------|---------|
| **Development** | 本機開發、功能測試 | Uvicorn + ngrok tunnel |
| **Staging** | 整合測試、驗收 | Render Free Plan / ngrok 固定域名 |
| **Production（GA）** | 正式對外服務 | GCP Cloud Run / Render Paid |

### 基礎設施圖

```mermaid
graph TD
    subgraph 開發環境
        Dev["💻 本機\nUvicorn :8000"]
        Ngrok["🌐 ngrok\nHTTPS Tunnel"]
        Dev <--> Ngrok
    end

    subgraph 生產環境
        CloudRun["☁️ GCP Cloud Run\n或 Render"]
        HTTPS["🔒 HTTPS\n自動 TLS"]
        CloudRun <--> HTTPS
    end

    LINE_P["☁️ LINE Platform"]
    Gemini_P["🤖 Gemini API"]
    YF["📈 yfinance"]

    Ngrok -->|"Webhook"| LINE_P
    HTTPS -->|"Webhook"| LINE_P
    Dev --> Gemini_P
    Dev --> YF
    CloudRun --> Gemini_P
    CloudRun --> YF
```

### 專案目錄結構

```
w11_line_chatbot/
├── app/
│   ├── main.py              # FastAPI 進入點、Webhook 路由
│   ├── config.py            # 環境變數讀取與驗證
│   ├── handlers/
│   │   ├── __init__.py
│   │   ├── dispatcher.py    # 事件分發器
│   │   ├── command.py       # 指令處理器
│   │   └── chat.py          # AI 對話處理器
│   └── services/
│       ├── __init__.py
│       ├── gemini.py        # Gemini API 整合
│       ├── stock.py         # 股票查詢（yfinance）
│       ├── memory.py        # In-Memory 對話記憶
│       └── line_api.py      # LINE Reply API 封裝
├── docs/
│   ├── PRD.md
│   └── architecture.md
├── .env                     # 環境變數（不可 commit）
├── .env.example             # 環境變數範本（可 commit）
├── .gitignore
├── requirements.txt
└── README.md
```

---

## 9. 非功能性考量（Non-Functional Considerations）

| 面向 | 設計決策 |
|------|---------|
| **效能** | Webhook 路由使用 `asyncio.create_task()` 非同步處理，確保 P95 ≤ 5 秒；yfinance 查詢可加入 5 秒 timeout |
| **可靠性** | 所有外部 API 呼叫（Gemini、yfinance）包裹 `try/except`，失敗時回傳友善錯誤訊息；不讓例外傳播至 Webhook 路由 |
| **可觀測性** | 使用 Python `logging` 記錄每個 Webhook 事件、指令類型、外部 API 呼叫結果與耗時；GA 階段接入 Cloud Logging |
| **可維護性** | 嚴格遵守三層分層（Webhook 層 / Handler 層 / Service 層）；每個 Service 可獨立替換（e.g., 未來換股票 API 供應商只需改 StockService） |
| **可測試性** | Service 層以純函式設計，方便 Mock 外部 API；Handler 層可透過注入 Mock Service 進行單元測試 |
| **可擴展性** | 新增指令只需在 CommandHandler 的 dispatch dict 中加入對應 handler；新增訊息類型只需在 EventDispatcher 中擴充判斷 |

---

## 10. 架構決策紀錄（Architecture Decision Records, ADR）

### ADR-01：選擇 FastAPI 而非 Flask

| 項目 | 內容 |
|------|------|
| **背景** | 需要選擇 Python Web Framework 處理 LINE Webhook；主要候選為 Flask 與 FastAPI |
| **決策** | 選擇 FastAPI |
| **理由** | FastAPI 原生支援 `async/await`，可直接使用 `asyncio.create_task()` 背景處理耗時操作；Flask 需額外引入 `threading` 或 `gevent` 等複雜機制。FastAPI 亦有自動型別驗證與 OpenAPI 文件，有助維護性。 |
| **後果** | 需要 Uvicorn 作為 ASGI 伺服器（Flask 使用 WSGI）；學習曲線略高於 Flask，但對本專案規模影響極小 |

### ADR-02：對話歷史儲存於 In-Memory 而非資料庫

| 項目 | 內容 |
|------|------|
| **背景** | 需要為每位使用者保留最近 10 輪對話以支援多輪對話（F-02）；候選方案為 In-Memory dict、Redis、SQLite |
| **決策** | MVP 使用 In-Memory Python dict |
| **理由** | 課程展示場景下使用者數量少，記憶體壓力極低；無需額外基礎設施（Redis server）；符合 PRD 合規性要求（重啟清除個資）；開發速度最快 |
| **後果** | 服務重啟後歷史消失（已為 PRD 接受的行為）；若未來需跨重啟保留，需引入 Redis 或 SQLite，但介面設計已預留替換空間（MemoryService 抽象層） |

### ADR-03：股票資料使用 yfinance 而非付費 API

| 項目 | 內容 |
|------|------|
| **背景** | 需查詢台股與美股即時（或接近即時）股價；候選方案為 yfinance（免費）、Alpha Vantage（免費限流）、Finnhub（付費） |
| **決策** | MVP 使用 yfinance |
| **理由** | 完全免費、無需申請 API Key、台股支援（`.TW` suffix）與美股均可查詢；對於課程展示用途，資料延遲 15 分鐘可接受；安裝與使用門檻極低 |
| **後果** | yfinance 依賴 Yahoo Finance 非官方 API，穩定性非 100% 保證；若需即時資料需升級至付費 API（只需替換 StockService 內部實作，介面不變） |

### ADR-04：不引入訊息佇列（Message Queue）

| 項目 | 內容 |
|------|------|
| **背景** | 考慮是否引入 Celery + Redis 處理背景任務 |
| **決策** | 不引入，使用 `asyncio.create_task()` |
| **理由** | 本專案為課程展示規模，並發使用者數極少（< 100 人）；`asyncio` 的協程模型已足夠；引入 Celery 增加部署複雜度與成本，不符合 MVP 原則 |
| **後果** | 若未來日活躍使用者大幅成長，需評估引入 Celery 或 Cloud Tasks；目前架構可在不改動 Handler 層的情況下替換底層執行機制 |

---

## 11. 開放問題（Open Questions）

| # | 問題 | 建議 | 狀態 |
|---|------|------|------|
| OQ-01 | 股票 API 是否需要升級為即時資料（付費）？ | MVP 使用 yfinance；若使用者反映延遲影響體驗再升級 | 待決策 |
| OQ-02 | 是否需要 Gemini API 每日 token 用量上限防護？ | 建議在 GeminiService 加入計數器或改用 Gemini API 的 quota 設定 | 待確認 |
| OQ-03 | 正式部署平台選擇？ | 課程展示用 Render Free；長期使用建議 GCP Cloud Run（計量付費） | 待決策 |
| OQ-04 | 是否需要支援群組聊天（Group Chat）? | 目前設計僅針對一對一聊天；群組需額外處理 `source.type == "group"` 邏輯 | Out of Scope（v1.0） |
