"""
LINE Bot 智慧股票查詢聊天機器人
使用 line-bot-sdk-python v3 + FastAPI + Gemini 2.5 Flash + yfinance
"""
import asyncio
import logging
import os
from collections import defaultdict

import yfinance as yf
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from google import genai
from google.genai import types
from linebot.v3 import WebhookParser
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    AsyncApiClient,
    AsyncMessagingApi,
    Configuration,
    ReplyMessageRequest,
    TextMessage,
)
from linebot.v3.webhooks import FollowEvent, MessageEvent, TextMessageContent

# ── 環境變數 ────────────────────────────────────────────────
load_dotenv()

LINE_CHANNEL_ACCESS_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
LINE_CHANNEL_SECRET = os.environ.get("LINE_CHANNEL_SECRET", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

assert LINE_CHANNEL_ACCESS_TOKEN, "Missing LINE_CHANNEL_ACCESS_TOKEN"
assert LINE_CHANNEL_SECRET,       "Missing LINE_CHANNEL_SECRET"
assert GEMINI_API_KEY,            "Missing GEMINI_API_KEY"

# ── 初始化 ──────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

app        = FastAPI(title="LINE Bot 智慧股票查詢聊天機器人")
parser     = WebhookParser(LINE_CHANNEL_SECRET)
line_cfg   = Configuration(access_token=LINE_CHANNEL_ACCESS_TOKEN)
gemini     = genai.Client(api_key=GEMINI_API_KEY)
MODEL      = "gemini-2.5-flash"
MAX_TURNS  = 10  # 每位使用者最多保留 10 輪對話

# { user_id: [ {"role": "user"|"model", "parts": [{"text": "..."}]}, ... ] }
memory: dict[str, list] = defaultdict(list)

SYSTEM_PROMPT = (
    "你是一個繁體中文的智慧助理，專長是台灣與美國股票市場及投資知識。"
    "請使用繁體中文回答，語氣友善且簡潔。"
    "若使用者想查詢股票即時資訊，請提示他使用 /stock <代碼> 指令。"
)

# ── LINE 回覆 ───────────────────────────────────────────────
async def reply(reply_token: str, text: str) -> None:
    """統一回覆，自動截斷超過 5000 字元的回應。"""
    if len(text) > 5000:
        text = text[:5000] + "\n\n⚠️ 回應過長，已截斷顯示。"
    async with AsyncApiClient(line_cfg) as client:
        api = AsyncMessagingApi(client)
        await api.reply_message(
            ReplyMessageRequest(
                reply_token=reply_token,
                messages=[TextMessage(text=text)],
            )
        )

# ── 股票查詢 ────────────────────────────────────────────────
async def query_stock(symbol: str) -> str:
    """使用 yfinance 查詢台股（自動加 .TW）或美股。"""
    ticker_sym = f"{symbol}.TW" if symbol.isdigit() else symbol.upper()
    try:
        tk   = yf.Ticker(ticker_sym)
        fi   = tk.fast_info
        info = tk.info
        price = fi.last_price
        if price is None:
            return f"⚠️ 查無「{symbol}」的股票資料，請確認代碼後重試。"

        prev  = fi.previous_close or price
        chg   = price - prev
        pct   = (chg / prev * 100) if prev else 0
        arrow = "▲" if chg >= 0 else "▼"
        name  = info.get("longName") or info.get("shortName") or ticker_sym
        curr  = info.get("currency", "")
        vol   = getattr(fi, "last_volume", None) or getattr(fi, "day_volume", None) or 0

        return (
            f"📈 {name}（{ticker_sym}）\n"
            f"現價：{price:.2f} {curr}\n"
            f"漲跌：{arrow} {chg:+.2f}（{pct:+.2f}%）\n"
            f"成交量：{int(vol):,}\n"
            f"⚠️ 資料延遲約 15 分鐘（Yahoo Finance）"
        )
    except Exception as e:
        logger.error("Stock query error [%s]: %s", ticker_sym, e)
        return f"⚠️ 查詢「{symbol}」失敗，請確認代碼後重試。"

# ── Gemini AI 對話 ──────────────────────────────────────────
async def chat_with_gemini(user_id: str, user_text: str) -> str:
    """帶入歷史記憶後呼叫 Gemini，並更新記憶（滑動視窗）。"""
    hist = memory[user_id]
    hist.append({"role": "user", "parts": [{"text": user_text}]})

    # 滑動視窗：超過上限時移除最舊一輪（兩條）
    while len(hist) > MAX_TURNS * 2:
        hist.pop(0)
        hist.pop(0)

    for attempt in range(2):  # 最多重試一次（應對 503 暫時性錯誤）
        try:
            response = await gemini.aio.models.generate_content(
                model=MODEL,
                contents=hist,
                config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT),
            )
            ai_text = response.text
            break
        except Exception as e:
            logger.error("Gemini error (attempt %d): %s", attempt + 1, e)
            if attempt == 1:  # 兩次都失敗
                hist.pop()  # 移除剛加入的使用者訊息，避免汙染歷史
                return "⚠️ 抱歉，AI 服務暫時無法使用，請稍後再試。"
            await asyncio.sleep(1)  # 等 1 秒後重試

    hist.append({"role": "model", "parts": [{"text": ai_text}]})
    return ai_text

# ── 指令處理 ────────────────────────────────────────────────
async def handle_command(text: str, user_id: str) -> str:
    parts = text.strip().split(maxsplit=1)
    cmd   = parts[0].lower()
    arg   = parts[1].strip() if len(parts) > 1 else ""

    if cmd == "/help":
        return (
            "📋 支援的指令：\n\n"
            "/stock <代碼> — 查詢股票\n"
            "  台股：/stock 2330\n"
            "  美股：/stock AAPL\n\n"
            "/clear — 清除對話記憶\n"
            "/help  — 顯示此說明\n\n"
            "💬 直接輸入文字即可與 AI 聊天！"
        )
    elif cmd == "/clear":
        memory[user_id].clear()
        logger.info("Memory cleared for user %s", user_id[:8])
        return "✅ 對話記憶已清除，我們重新開始吧！"
    elif cmd == "/stock":
        if not arg:
            return "⚠️ 請提供股票代碼，例如：/stock 2330 或 /stock AAPL"
        return await query_stock(arg)
    else:
        return f"⚠️ 不認識「{cmd}」，輸入 /help 查看支援的指令。"

# ── 事件處理 ────────────────────────────────────────────────
async def handle_message(event: MessageEvent) -> None:
    """文字訊息事件主入口（背景執行）。"""
    token   = event.reply_token
    user_id = event.source.user_id

    if not isinstance(event.message, TextMessageContent):
        await reply(token, "⚠️ 目前僅支援文字訊息。")
        return

    text = event.message.text.strip()
    logger.info("User %s: %s", user_id[:8], text[:60])

    try:
        if text.startswith("/"):
            response = await handle_command(text, user_id)
        else:
            response = await chat_with_gemini(user_id, text)
        await reply(token, response)
    except Exception as e:
        logger.error("Unhandled error: %s", e)
        await reply(token, f"⚠️ 發生錯誤，請稍後再試。（{type(e).__name__}）")


async def handle_follow(event: FollowEvent) -> None:
    """使用者加入好友時送出歡迎訊息。"""
    await reply(
        event.reply_token,
        "👋 歡迎使用 LINE 智慧股票查詢機器人！\n\n"
        "你可以：\n"
        "• 直接輸入問題與 AI 聊天\n"
        "• /stock 2330 查詢台積電股價\n"
        "• /help 查看所有指令\n\n"
        "開始使用吧！📈",
    )

# ── FastAPI 路由 ─────────────────────────────────────────────
@app.post("/webhook")
async def webhook(request: Request):
    """接收 LINE Webhook，驗證簽章後背景派送事件。"""
    signature = request.headers.get("X-Line-Signature", "")
    body = await request.body()

    try:
        events = parser.parse(body.decode("utf-8"), signature)
    except InvalidSignatureError:
        logger.warning("Invalid LINE signature")
        raise HTTPException(status_code=400, detail="Invalid signature")

    for event in events:
        if isinstance(event, MessageEvent):
            asyncio.create_task(handle_message(event))
        elif isinstance(event, FollowEvent):
            asyncio.create_task(handle_follow(event))

    return "OK"


@app.get("/health")
async def health():
    return {"status": "ok", "model": MODEL}


@app.get("/")
async def root():
    return {"message": "LINE Bot is running. Webhook: POST /webhook"}
