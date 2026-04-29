"""
LINE Bot 智慧股票查詢聊天機器人 v2.0
新增功能：
  - SQLite 記錄 userId 與互動紀錄
  - 使用者自訂股票追蹤清單（/watch 系列指令）
  - 一鍵查詢追蹤清單所有股票（/watch list）
  - 聊天功能強化（自身功能簡介、日常對話）
  - 股票近期表現 AI 分析（/analyze <代碼>）

使用技術：line-bot-sdk-python v3 + FastAPI + Gemini 2.5 Flash + yfinance + SQLite
"""
import asyncio
import logging
import os
from collections import defaultdict
from contextlib import asynccontextmanager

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

import database as db

# ── 環境變數 ────────────────────────────────────────────────────
load_dotenv()

LINE_CHANNEL_ACCESS_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
LINE_CHANNEL_SECRET       = os.environ.get("LINE_CHANNEL_SECRET", "")
GEMINI_API_KEY            = os.environ.get("GEMINI_API_KEY", "")

assert LINE_CHANNEL_ACCESS_TOKEN, "Missing LINE_CHANNEL_ACCESS_TOKEN"
assert LINE_CHANNEL_SECRET,       "Missing LINE_CHANNEL_SECRET"
assert GEMINI_API_KEY,            "Missing GEMINI_API_KEY"

# ── 初始化 ──────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI lifespan：啟動時初始化 DB schema。"""
    logger.info("Initializing SQLite database...")
    db.init_db()
    logger.info("Database ready at: %s", db.DB_PATH)
    yield


app      = FastAPI(title="LINE Bot 智慧股票查詢聊天機器人 v2", lifespan=lifespan)
parser   = WebhookParser(LINE_CHANNEL_SECRET)
line_cfg = Configuration(access_token=LINE_CHANNEL_ACCESS_TOKEN)
gemini   = genai.Client(api_key=GEMINI_API_KEY)
MODEL    = "gemini-2.5-flash"
MAX_TURNS = 10  # 每位使用者最多保留 10 輪對話

# { user_id: [ {role, parts}, ... ] }
memory: dict[str, list] = defaultdict(list)

WATCH_LIMIT = 10  # 每人最多追蹤 10 支股票

SYSTEM_PROMPT = (
    "你是「股小智」，一個繁體中文的智慧股票助理 LINE Bot。\n"
    "你的主要功能包括：\n"
    "1. 查詢台灣與美國股票即時（延遲約15分鐘）價格與漲跌資訊\n"
    "2. 管理使用者的個人股票追蹤清單（最多10支）\n"
    "3. 對個股近期表現進行 AI 智能分析\n"
    "4. 與使用者進行日常對話與股市相關問答\n\n"
    "支援的指令：\n"
    "/stock <代碼> — 查詢單一股票\n"
    "/watch list   — 顯示追蹤清單並查詢所有股票\n"
    "/watch add <代碼> — 新增至追蹤清單\n"
    "/watch remove <代碼> — 從追蹤清單移除\n"
    "/analyze <代碼> — AI 分析該股票近期表現\n"
    "/clear — 清除對話記憶\n"
    "/help  — 顯示說明\n\n"
    "請使用繁體中文回答，語氣友善、簡潔專業。"
    "若使用者詢問股票即時資料，請提示他使用相應指令。"
)


# ── LINE 回覆 ────────────────────────────────────────────────────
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


# ── 股票查詢 ─────────────────────────────────────────────────────
def _ticker_sym(symbol: str) -> str:
    """自動判斷台股（純數字）加 .TW suffix，美股保持大寫。"""
    # 支援使用者輸入帶 .TW 或不帶
    s = symbol.upper().replace(".TW", "").replace(".TWO", "")
    return f"{s}.TW" if s.isdigit() else s


async def query_stock(symbol: str) -> str:
    """使用 yfinance 查詢台股或美股。"""
    ticker_sym = _ticker_sym(symbol)
    try:
        tk    = yf.Ticker(ticker_sym)
        fi    = tk.fast_info
        info  = tk.info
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


# ── 追蹤清單 ──────────────────────────────────────────────────────
async def handle_watchlist(user_id: str, args: str) -> str:
    """處理 /watch 系列指令。"""
    parts = args.strip().split(maxsplit=1)
    sub   = parts[0].lower() if parts else ""
    arg   = parts[1].strip() if len(parts) > 1 else ""

    # /watch list
    if sub in ("list", "ls", ""):
        symbols = db.watchlist_get(user_id)
        if not symbols:
            return (
                "📋 你的追蹤清單目前是空的！\n\n"
                "使用 /watch add <代碼> 新增股票\n"
                "例如：/watch add 2330 或 /watch add AAPL"
            )
        # 一次查詢所有追蹤股票
        results = []
        for sym in symbols:
            results.append(await query_stock(sym))
        header = f"📋 你的追蹤清單（{len(symbols)}/{WATCH_LIMIT} 支）\n" + "─" * 24 + "\n"
        return header + "\n\n".join(results)

    # /watch add <代碼>
    elif sub == "add":
        if not arg:
            return "⚠️ 請提供股票代碼，例如：/watch add 2330"
        count = db.watchlist_count(user_id)
        if count >= WATCH_LIMIT:
            return f"⚠️ 追蹤清單已達上限（{WATCH_LIMIT} 支），請先移除不需要的股票再新增。"
        symbol = _ticker_sym(arg)
        # 先確認股票存在
        try:
            fi = yf.Ticker(symbol).fast_info
            if fi.last_price is None:
                return f"⚠️ 查無「{arg}」的股票資料，請確認代碼後重試。"
        except Exception:
            return f"⚠️ 查詢「{arg}」失敗，請確認代碼格式正確。"

        added = db.watchlist_add(user_id, symbol)
        if added:
            count_now = db.watchlist_count(user_id)
            return f"✅ 已將 {symbol} 加入追蹤清單！（目前 {count_now}/{WATCH_LIMIT} 支）"
        else:
            return f"ℹ️ {symbol} 已在追蹤清單中，無需重複新增。"

    # /watch remove <代碼>
    elif sub in ("remove", "rm", "del", "delete"):
        if not arg:
            return "⚠️ 請提供要移除的股票代碼，例如：/watch remove 2330"
        symbol = _ticker_sym(arg)
        removed = db.watchlist_remove(user_id, symbol)
        if removed:
            return f"✅ 已將 {symbol} 從追蹤清單移除。"
        else:
            return f"ℹ️ 找不到 {symbol}，它可能不在你的追蹤清單中。"

    else:
        return (
            "📋 /watch 追蹤清單指令說明：\n\n"
            "/watch list          — 查詢並顯示所有追蹤股票\n"
            "/watch add <代碼>    — 新增股票至追蹤清單\n"
            "/watch remove <代碼> — 從追蹤清單移除股票\n\n"
            "支援台股（數字代碼）與美股（英文代碼）\n"
            f"每人最多追蹤 {WATCH_LIMIT} 支股票"
        )


# ── AI 股票分析 ────────────────────────────────────────────────────
async def analyze_stock(symbol: str) -> str:
    """抓取近期股價資料，用 Gemini 進行分析並回傳摘要。"""
    ticker_sym = _ticker_sym(symbol)
    try:
        tk   = yf.Ticker(ticker_sym)
        info = tk.info
        fi   = tk.fast_info
        name = info.get("longName") or info.get("shortName") or ticker_sym

        # 取得近 30 天歷史資料
        hist = tk.history(period="1mo")
        if hist.empty:
            return f"⚠️ 查無「{symbol}」的歷史資料，無法進行分析。"

        # 整理基本指標
        price_now   = fi.last_price or hist["Close"].iloc[-1]
        price_start = hist["Close"].iloc[0]
        month_chg   = ((price_now - price_start) / price_start * 100) if price_start else 0
        high_30d    = hist["High"].max()
        low_30d     = hist["Low"].min()
        avg_vol     = int(hist["Volume"].mean())
        curr        = info.get("currency", "")

        # 計算簡易 MA
        hist["MA5"]  = hist["Close"].rolling(5).mean()
        hist["MA20"] = hist["Close"].rolling(20).mean()
        ma5  = hist["MA5"].iloc[-1]
        ma20 = hist["MA20"].iloc[-1]

        # 額外基本面資料
        pe     = info.get("trailingPE", "N/A")
        market = info.get("marketCap")
        market_str = f"{market/1e8:.1f} 億" if market else "N/A"

        data_summary = (
            f"股票：{name}（{ticker_sym}）\n"
            f"現價：{price_now:.2f} {curr}\n"
            f"近30日漲跌：{month_chg:+.2f}%\n"
            f"近30日最高：{high_30d:.2f} / 最低：{low_30d:.2f}\n"
            f"平均成交量：{avg_vol:,}\n"
            f"5日均線：{ma5:.2f} / 20日均線：{ma20:.2f}\n"
            f"本益比（P/E）：{pe}\n"
            f"市值：{market_str}"
        )

        # 讓 Gemini 分析
        prompt = (
            f"以下是 {name}（{ticker_sym}）的近期股票資料：\n\n"
            f"{data_summary}\n\n"
            "請用繁體中文針對以下面向進行簡明分析（共約 200-300 字）：\n"
            "1. 近期價格趨勢（強勢/弱勢/震盪）\n"
            "2. 均線多空關係解讀（MA5 vs MA20）\n"
            "3. 成交量意義分析\n"
            "4. 潛在注意事項或機會\n"
            "5. 一句話總結當前態勢\n\n"
            "⚠️ 免責聲明：此為 AI 輔助分析，不構成投資建議。"
        )

        response = await gemini.aio.models.generate_content(
            model=MODEL,
            contents=[{"role": "user", "parts": [{"text": prompt}]}],
            config=types.GenerateContentConfig(
                system_instruction="你是一位專業的股票分析師，擅長用簡單易懂的語言解說股票資料。",
            ),
        )
        ai_analysis = response.text

        return (
            f"🔍 {name}（{ticker_sym}）近期分析\n"
            f"{'─' * 24}\n"
            f"{data_summary}\n"
            f"{'─' * 24}\n"
            f"📊 AI 分析：\n{ai_analysis}\n\n"
            f"⚠️ 本分析僅供參考，不構成投資建議。"
        )

    except Exception as e:
        logger.error("Stock analyze error [%s]: %s", ticker_sym, e)
        return f"⚠️ 分析「{symbol}」時發生錯誤，請確認代碼後重試。"


# ── Gemini AI 對話 ───────────────────────────────────────────────
async def chat_with_gemini(user_id: str, user_text: str) -> str:
    """帶入歷史記憶後呼叫 Gemini，並更新記憶（滑動視窗）。"""
    hist = memory[user_id]
    hist.append({"role": "user", "parts": [{"text": user_text}]})

    # 滑動視窗：超過上限時移除最舊一輪
    while len(hist) > MAX_TURNS * 2:
        hist.pop(0)
        hist.pop(0)

    for attempt in range(2):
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
            if attempt == 1:
                hist.pop()
                return "⚠️ 抱歉，AI 服務暫時無法使用，請稍後再試。"
            await asyncio.sleep(1)

    hist.append({"role": "model", "parts": [{"text": ai_text}]})
    return ai_text


# ── 指令處理 ─────────────────────────────────────────────────────
async def handle_command(text: str, user_id: str) -> str:
    """處理 / 開頭的指令。"""
    parts = text.strip().split(maxsplit=1)
    cmd   = parts[0].lower()
    arg   = parts[1].strip() if len(parts) > 1 else ""

    if cmd == "/help":
        return (
            "🤖 股小智 — 智慧股票助理\n\n"
            "📈 股票查詢：\n"
            "/stock <代碼>  查詢即時股價\n"
            "  台股：/stock 2330\n"
            "  美股：/stock AAPL\n\n"
            "📋 追蹤清單：\n"
            "/watch list          一鍵查詢清單所有股票\n"
            "/watch add <代碼>    新增追蹤股票\n"
            "/watch remove <代碼> 移除追蹤股票\n\n"
            "🔍 AI 分析：\n"
            "/analyze <代碼>  分析近期走勢\n\n"
            "💬 其他：\n"
            "/clear  清除對話記憶\n"
            "/help   顯示此說明\n\n"
            "💡 直接輸入文字即可與 AI 聊天！"
        )

    elif cmd == "/clear":
        memory[user_id].clear()
        logger.info("Memory cleared for user %s", user_id[:8])
        return "✅ 對話記憶已清除，我們重新開始吧！"

    elif cmd == "/stock":
        if not arg:
            return "⚠️ 請提供股票代碼，例如：/stock 2330 或 /stock AAPL"
        return await query_stock(arg)

    elif cmd == "/watch":
        return await handle_watchlist(user_id, arg)

    elif cmd == "/analyze":
        if not arg:
            return "⚠️ 請提供股票代碼，例如：/analyze 2330 或 /analyze TSLA"
        return await analyze_stock(arg)

    else:
        return f"⚠️ 不認識「{cmd}」，輸入 /help 查看支援的指令。"


# ── 事件處理 ─────────────────────────────────────────────────────
async def handle_message(event: MessageEvent) -> None:
    """文字訊息事件主入口（背景執行）。"""
    token   = event.reply_token
    user_id = event.source.user_id

    # 記錄 / 更新使用者資料（SQLite）
    db.upsert_user(user_id)

    if not isinstance(event.message, TextMessageContent):
        await reply(token, "⚠️ 目前僅支援文字訊息，請輸入 /help 查看說明。")
        return

    text = event.message.text.strip()
    logger.info("User %s: %s", user_id[:8], text[:60])

    # 記錄使用者訊息（SQLite）
    db.log_interaction(user_id, "user", text)

    try:
        if text.startswith("/"):
            response = await handle_command(text, user_id)
        else:
            response = await chat_with_gemini(user_id, text)

        # 記錄 Bot 回覆（SQLite）
        db.log_interaction(user_id, "bot", response)

        await reply(token, response)

    except Exception as e:
        logger.error("Unhandled error for user %s: %s", user_id[:8], e)
        await reply(token, f"⚠️ 發生錯誤，請稍後再試。（{type(e).__name__}）")


async def handle_follow(event: FollowEvent) -> None:
    """使用者加入好友時送出歡迎訊息，並記錄至 DB。"""
    user_id = event.source.user_id
    db.upsert_user(user_id)
    db.log_interaction(user_id, "bot", "[FOLLOW_EVENT]")

    await reply(
        event.reply_token,
        "👋 歡迎使用股小智 — LINE 智慧股票助理！\n\n"
        "我可以幫你：\n"
        "📈 查詢台股與美股即時股價\n"
        "📋 管理個人股票追蹤清單\n"
        "🔍 分析個股近期走勢\n"
        "💬 回答股市相關問題\n\n"
        "輸入 /help 查看所有指令\n"
        "或直接告訴我你想問什麼！📊",
    )


# ── FastAPI 路由 ──────────────────────────────────────────────────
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
    return {"status": "ok", "model": MODEL, "db": str(db.DB_PATH)}


@app.get("/")
async def root():
    return {"message": "股小智 LINE Bot v2 is running. Webhook: POST /webhook"}
