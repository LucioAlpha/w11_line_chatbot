---
name: linebot-dev
description: 指導 AI 使用 line-bot-sdk-python v3 + FastAPI 撰寫 LINE Bot 程式碼。涵蓋 Webhook 標準寫法、常見地雷、事件與訊息類型列表、開發前 checklist。當使用者需要實作 LINE Bot 功能時，使用此技能。
license: Apache-2.0
metadata:
  author: antigravity
  version: "1.0"
---

# LINE Bot 開發技能（linebot-dev Skill）

## Overview

此技能指導 AI agent 使用 **line-bot-sdk-python v3** 搭配 **FastAPI** 撰寫符合生產品質的 LINE Bot 程式碼。包含 SDK 版本差異對照、標準 Webhook 寫法、常見陷阱防範，以及所有支援的事件與訊息類型。

---

## 1. SDK 版本對照：v2 vs v3

> **重要**：本專案一律使用 v3。遇到 v2 寫法時必須主動升級。

| 面向 | v2（棄用） | v3（現行） |
|------|-----------|-----------|
| 安裝套件 | `line-bot-sdk` | `line-bot-sdk>=3.0.0` |
| import 路徑 | `from linebot import LineBotApi, WebhookHandler` | `from linebot.v3.messaging import ...` |
| API 客戶端 | `LineBotApi(token)` | `MessagingApi(ApiClient(configuration))` |
| 簽章驗證 | `WebhookHandler(secret)` | `WebhookParser(secret)` 或 middleware |
| 事件物件 | `TextMessage`, `MessageEvent` | `linebot.v3.webhooks.TextMessageContent`, `MessageEvent` |
| 回覆訊息 | `line_bot_api.reply_message(token, messages)` | `api.reply_message(ReplyMessageRequest(...))` |
| Push 訊息 | `line_bot_api.push_message(user_id, messages)` | `api.push_message(PushMessageRequest(...))` |
| 設定物件 | 無 | `Configuration(access_token=...)` |
| 例外處理 | `LineBotApiError` | `ApiException` |

### 安裝指令

```bash
pip install "line-bot-sdk>=3.0.0" fastapi uvicorn python-dotenv
```

---

## 2. Webhook + Handler 標準寫法（FastAPI）

### 2.1 專案基礎結構

```
app/
├── main.py          # FastAPI 進入點、Webhook 路由
├── handler.py       # 事件處理邏輯（handler functions）
├── services/
│   ├── gemini.py    # Gemini AI 整合
│   └── stock.py     # 股票查詢整合
├── config.py        # 環境變數讀取
└── .env             # 環境變數（絕對不可 commit）
```

### 2.2 config.py — 環境變數集中管理

```python
# config.py
import os
from dotenv import load_dotenv

load_dotenv()

LINE_CHANNEL_ACCESS_TOKEN = os.environ["LINE_CHANNEL_ACCESS_TOKEN"]
LINE_CHANNEL_SECRET = os.environ["LINE_CHANNEL_SECRET"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

# 啟動時即驗證，避免執行期才發現缺少設定
assert LINE_CHANNEL_ACCESS_TOKEN, "LINE_CHANNEL_ACCESS_TOKEN is not set"
assert LINE_CHANNEL_SECRET, "LINE_CHANNEL_SECRET is not set"
assert GEMINI_API_KEY, "GEMINI_API_KEY is not set"
```

### 2.3 main.py — Webhook 路由標準寫法

```python
# main.py
import asyncio
from fastapi import FastAPI, Request, HTTPException
from linebot.v3 import WebhookParser
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.webhooks import MessageEvent, TextMessageContent
from config import LINE_CHANNEL_SECRET
from handler import handle_message_event

app = FastAPI()
parser = WebhookParser(LINE_CHANNEL_SECRET)


@app.post("/webhook")
async def webhook(request: Request):
    signature = request.headers.get("X-Line-Signature", "")
    body = await request.body()

    try:
        events = parser.parse(body.decode("utf-8"), signature)
    except InvalidSignatureError:
        raise HTTPException(status_code=400, detail="Invalid signature")

    for event in events:
        # 耗時操作使用背景 task，立即回傳 200 給 LINE
        if isinstance(event, MessageEvent) and isinstance(event.message, TextMessageContent):
            asyncio.create_task(handle_message_event(event))

    return "OK"


@app.get("/health")
async def health():
    return {"status": "ok"}
```

### 2.4 handler.py — 事件處理邏輯

```python
# handler.py
from linebot.v3.messaging import (
    AsyncApiClient,
    AsyncMessagingApi,
    Configuration,
    ReplyMessageRequest,
    TextMessage,
)
from linebot.v3.webhooks import MessageEvent, TextMessageContent
from config import LINE_CHANNEL_ACCESS_TOKEN

configuration = Configuration(access_token=LINE_CHANNEL_ACCESS_TOKEN)


async def reply(reply_token: str, text: str):
    """統一回覆入口，限制訊息長度避免超過 LINE 上限。"""
    MAX_LEN = 5000
    if len(text) > MAX_LEN:
        text = text[:MAX_LEN] + "\n\n⚠️ 回應過長，已截斷顯示。"

    async with AsyncApiClient(configuration) as client:
        api = AsyncMessagingApi(client)
        await api.reply_message(
            ReplyMessageRequest(
                reply_token=reply_token,
                messages=[TextMessage(text=text)],
            )
        )


async def handle_message_event(event: MessageEvent):
    """處理文字訊息事件的主入口。"""
    user_text = event.message.text.strip()
    reply_token = event.reply_token

    try:
        if user_text.startswith("/"):
            response = await handle_command(user_text, event.source.user_id)
        else:
            response = await handle_chat(user_text, event.source.user_id)

        await reply(reply_token, response)

    except Exception as e:
        await reply(reply_token, f"⚠️ 發生錯誤，請稍後再試。\n（{type(e).__name__}）")


async def handle_command(text: str, user_id: str) -> str:
    """處理 / 開頭的指令。"""
    parts = text.lower().split()
    cmd = parts[0]

    if cmd == "/help":
        return (
            "📋 支援的指令：\n"
            "/stock <代碼> — 查詢股票（如 /stock 2330）\n"
            "/clear — 清除對話記憶\n"
            "/help — 顯示此說明"
        )
    elif cmd == "/clear":
        # 清除對話記憶（實作於 services/memory.py）
        return "✅ 對話記憶已清除。"
    elif cmd == "/stock" and len(parts) > 1:
        from services.stock import query_stock
        return await query_stock(parts[1])
    else:
        return "⚠️ 不認識這個指令，輸入 /help 查看支援的指令。"


async def handle_chat(text: str, user_id: str) -> str:
    """一般對話，呼叫 Gemini AI。"""
    from services.gemini import chat
    return await chat(user_id, text)
```

---

## 3. 常見地雷（⚠️ 必讀）

### 地雷 1：Reply Token 只能使用一次且有時效

- **限制**：每個 `reply_token` 只能呼叫 `reply_message` **一次**，且在 Webhook 事件發生後約 **30 秒內**有效。
- **錯誤表現**：回傳 `400 Bad Request` 或 `The reply token has already been used`。
- **正確做法**：
  - 若處理時間可能超過 30 秒，改用 `push_message`（需 user_id）。
  - 耗時操作一律透過 `asyncio.create_task()` 背景執行，Webhook 路由立即回傳 `200 OK`。

```python
# ❌ 錯誤：同步阻塞，LINE 等待逾時後 reply token 失效
@app.post("/webhook")
async def webhook(request: Request):
    ...
    await handle_message_event(event)  # 若 Gemini 慢，token 會過期
    return "OK"

# ✅ 正確：背景執行，立即回傳 200
@app.post("/webhook")
async def webhook(request: Request):
    ...
    asyncio.create_task(handle_message_event(event))
    return "OK"
```

### 地雷 2：API 金鑰與 Secret 絕對不能寫死

- **禁止**：將 `ACCESS_TOKEN`、`CHANNEL_SECRET`、`API_KEY` 直接寫在程式碼中。
- **正確做法**：統一從環境變數讀取，透過 `.env` 檔管理，並將 `.env` 加入 `.gitignore`。

```bash
# .gitignore（必須包含）
.env
*.env
```

```python
# ❌ 錯誤
api = MessagingApi(access_token="UcXXXXXXXXXXXXXX")

# ✅ 正確
import os
api = MessagingApi(access_token=os.environ["LINE_CHANNEL_ACCESS_TOKEN"])
```

### 地雷 3：耗時操作必須背景處理

呼叫 Gemini API、股票 API 等網路請求耗時不定，必須在背景執行：

```python
# ✅ 使用 asyncio.create_task（FastAPI async 環境）
asyncio.create_task(handle_message_event(event))

# ✅ 或使用 BackgroundTasks（FastAPI 內建）
from fastapi import BackgroundTasks

@app.post("/webhook")
async def webhook(request: Request, background_tasks: BackgroundTasks):
    ...
    background_tasks.add_task(handle_message_event, event)
    return "OK"
```

### 地雷 4：一次 Webhook 可能包含多個事件

```python
# ✅ 正確：迭代所有 events
for event in events:
    asyncio.create_task(handle_message_event(event))

# ❌ 錯誤：只處理第一個
handle_message_event(events[0])
```

### 地雷 5：訊息長度上限

- LINE 單則訊息上限為 **5,000 字元**。
- 超過時 API 會回傳錯誤，必須在 `reply()` 前截斷。

### 地雷 6：Webhook 驗證失敗要回 400，不是 200

```python
# ✅ 正確
except InvalidSignatureError:
    raise HTTPException(status_code=400, detail="Invalid signature")

# ❌ 錯誤（靜默忽略，安全風險）
except InvalidSignatureError:
    return "OK"
```

---

## 4. 所有事件類型（Event Types）

LINE Webhook 可能送出以下事件，均透過 `linebot.v3.webhooks` import：

| 事件類別 | Python 類別 | 說明 |
|---------|------------|------|
| 訊息事件 | `MessageEvent` | 使用者傳送訊息 |
| 追蹤事件 | `FollowEvent` | 使用者加入好友 / 解除封鎖 |
| 取消追蹤 | `UnfollowEvent` | 使用者封鎖 Bot |
| 加入群組 | `JoinEvent` | Bot 被加入群組 / 聊天室 |
| 離開群組 | `LeaveEvent` | Bot 被踢出群組 / 聊天室 |
| 成員加入 | `MemberJoinedEvent` | 群組成員加入 |
| 成員離開 | `MemberLeftEvent` | 群組成員離開 |
| 回傳事件 | `PostbackEvent` | 使用者點選 Postback 按鈕 |
| 信標事件 | `BeaconEvent` | 使用者進入 Beacon 範圍 |
| 帳號連結 | `AccountLinkEvent` | 帳號連結完成 |

### 判斷事件類型範例

```python
from linebot.v3.webhooks import (
    MessageEvent, FollowEvent, UnfollowEvent,
    PostbackEvent, JoinEvent, LeaveEvent,
)

for event in events:
    if isinstance(event, MessageEvent):
        asyncio.create_task(handle_message_event(event))
    elif isinstance(event, FollowEvent):
        asyncio.create_task(handle_follow(event))
    elif isinstance(event, PostbackEvent):
        asyncio.create_task(handle_postback(event))
```

---

## 5. 所有訊息類型（Message Content Types）

`MessageEvent.message` 可能是以下類型，均在 `linebot.v3.webhooks` 中：

| 訊息類型 | Python 類別 | `message.type` | 說明 |
|---------|------------|----------------|------|
| 文字 | `TextMessageContent` | `"text"` | 純文字，最常見 |
| 圖片 | `ImageMessageContent` | `"image"` | 使用者傳送圖片 |
| 影片 | `VideoMessageContent` | `"video"` | 使用者傳送影片 |
| 音訊 | `AudioMessageContent` | `"audio"` | 使用者傳送語音 |
| 檔案 | `FileMessageContent` | `"file"` | 使用者傳送檔案 |
| 位置 | `LocationMessageContent` | `"location"` | 使用者分享位置 |
| 貼圖 | `StickerMessageContent` | `"sticker"` | 使用者傳送貼圖 |

### 判斷訊息類型範例

```python
from linebot.v3.webhooks import (
    TextMessageContent, ImageMessageContent,
    StickerMessageContent, LocationMessageContent,
)

async def handle_message_event(event: MessageEvent):
    msg = event.message

    if isinstance(msg, TextMessageContent):
        # 處理文字
        await handle_text(event)
    elif isinstance(msg, ImageMessageContent):
        await reply(event.reply_token, "📷 收到圖片！目前僅支援文字訊息。")
    elif isinstance(msg, StickerMessageContent):
        await reply(event.reply_token, "😊 收到貼圖！有什麼我可以幫你的嗎？")
    else:
        await reply(event.reply_token, "⚠️ 目前僅支援文字訊息。")
```

---

## 6. 回覆訊息類型（Reply Message Types）

傳回給使用者時，可使用以下訊息物件（`linebot.v3.messaging`）：

| 回覆類型 | Python 類別 | 說明 |
|---------|------------|------|
| 文字 | `TextMessage(text="...")` | 純文字回覆 |
| 貼圖 | `StickerMessage(package_id, sticker_id)` | 傳送貼圖 |
| 圖片 | `ImageMessage(original_content_url, preview_image_url)` | 傳送圖片 |
| 影片 | `VideoMessage(original_content_url, preview_image_url)` | 傳送影片 |
| 音訊 | `AudioMessage(original_content_url, duration)` | 傳送音訊 |
| 位置 | `LocationMessage(title, address, latitude, longitude)` | 傳送位置 |
| 確認範本 | `TemplateMessage` + `ConfirmTemplate` | 是/否確認按鈕 |
| 按鈕範本 | `TemplateMessage` + `ButtonsTemplate` | 多個按鈕 |
| Flex Message | `FlexMessage` + `FlexContainer` | 高度客製化卡片 |

---

## 7. 開發前 Checklist

在開始寫任何 LINE Bot 程式碼前，請確認以下所有項目：

### 📋 環境設定

- [ ] 已在 [LINE Developers Console](https://developers.line.biz/) 建立 Messaging API Channel
- [ ] 已取得 `Channel Access Token`（Long-lived token）
- [ ] 已取得 `Channel Secret`
- [ ] 已建立 `.env` 檔並填入所有必要環境變數
- [ ] 已將 `.env` 加入 `.gitignore`
- [ ] 已安裝 `line-bot-sdk>=3.0.0`（確認非 v2）

### 📋 Webhook 設定

- [ ] Webhook URL 已設定為 HTTPS（LINE 不接受 HTTP）
- [ ] 本機開發使用 ngrok 或 equivalent tunnel 工具
- [ ] LINE Console 中已啟用「Use webhook」選項
- [ ] Webhook URL 通過 LINE Console 的「Verify」測試
- [ ] 已停用「Auto-reply messages」（避免官方自動回覆干擾測試）
- [ ] 已停用「Greeting messages」（可選）

### 📋 程式碼品質

- [ ] 所有 API 金鑰從環境變數讀取，無任何 hardcode
- [ ] Webhook 路由在事件處理前已回傳 `200 OK`（耗時操作使用背景 task）
- [ ] 已實作簽章驗證（`InvalidSignatureError` → HTTP 400）
- [ ] 已處理 Reply Token 一次性限制（必要時改用 Push Message）
- [ ] 訊息長度超過 5000 字元時有截斷機制
- [ ] 非文字訊息類型有 fallback 回應
- [ ] 所有外部 API 呼叫（Gemini、股票）有 try/except 錯誤處理

### 📋 本機測試流程

```bash
# 1. 啟動 FastAPI 開發伺服器
uvicorn app.main:app --reload --port 8000

# 2. 啟動 ngrok tunnel（另開終端機）
ngrok http 8000

# 3. 複製 ngrok HTTPS URL，貼入 LINE Console Webhook URL
#    格式：https://xxxx.ngrok-free.app/webhook

# 4. 點擊 LINE Console 的「Verify」確認連線正常

# 5. 用手機 LINE 掃描 Bot QR Code 加入好友並測試
```

---

## 8. 參考資源

- [LINE Messaging API 官方文件](https://developers.line.biz/en/docs/messaging-api/)
- [line-bot-sdk-python v3 GitHub](https://github.com/line/line-bot-sdk-python)
- [line-bot-sdk-python v3 遷移指南](https://github.com/line/line-bot-sdk-python/blob/master/MIGRATION.md)
- [LINE Bot Designer（訊息設計工具）](https://developers.line.biz/en/services/bot-designer/)
- [Flex Message Simulator](https://developers.line.biz/flex-simulator/)
