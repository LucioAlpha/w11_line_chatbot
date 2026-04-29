"""
database.py — SQLite 資料庫管理模組
負責：
  1. 使用者資料（user_id、首次互動時間）
  2. 互動紀錄（每次對話 log）
  3. 股票追蹤清單（每位使用者自訂的股票清單）
"""
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "bot.db"

# SQLite 連線每個 thread 獨立（check_same_thread=False 搭配 lock 保護）
_local = threading.local()
_lock = threading.Lock()


def get_conn() -> sqlite3.Connection:
    """取得當前 thread 的 SQLite 連線（Lazy init）。"""
    if not hasattr(_local, "conn") or _local.conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _local.conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        _local.conn.row_factory = sqlite3.Row
        _local.conn.execute("PRAGMA journal_mode=WAL;")  # 提升並發寫入性能
        _local.conn.execute("PRAGMA foreign_keys=ON;")
    return _local.conn


def init_db() -> None:
    """建立資料庫 schema（若不存在則建立）。"""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")

    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id     TEXT PRIMARY KEY,
            first_seen  TEXT NOT NULL,
            last_seen   TEXT NOT NULL,
            msg_count   INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS interactions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     TEXT NOT NULL,
            direction   TEXT NOT NULL CHECK(direction IN ('user', 'bot')),
            content     TEXT NOT NULL,
            created_at  TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        );

        CREATE INDEX IF NOT EXISTS idx_interactions_user
            ON interactions(user_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS watchlist (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     TEXT NOT NULL,
            symbol      TEXT NOT NULL,
            added_at    TEXT NOT NULL,
            UNIQUE(user_id, symbol),
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        );

        CREATE INDEX IF NOT EXISTS idx_watchlist_user
            ON watchlist(user_id);
    """)
    conn.commit()
    conn.close()


# ── 使用者管理 ─────────────────────────────────────────────────

def upsert_user(user_id: str) -> None:
    """記錄使用者首次互動，或更新最後互動時間。"""
    now = datetime.utcnow().isoformat()
    with _lock:
        conn = get_conn()
        conn.execute("""
            INSERT INTO users (user_id, first_seen, last_seen, msg_count)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(user_id) DO UPDATE SET
                last_seen = excluded.last_seen,
                msg_count = msg_count + 1
        """, (user_id, now, now))
        conn.commit()


def get_user_stats(user_id: str) -> dict | None:
    """取得使用者統計資料。"""
    with _lock:
        conn = get_conn()
        row = conn.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
    return dict(row) if row else None


# ── 互動紀錄 ───────────────────────────────────────────────────

def log_interaction(user_id: str, direction: str, content: str) -> None:
    """記錄一筆互動（direction: 'user' 或 'bot'）。"""
    now = datetime.utcnow().isoformat()
    with _lock:
        conn = get_conn()
        conn.execute("""
            INSERT INTO interactions (user_id, direction, content, created_at)
            VALUES (?, ?, ?, ?)
        """, (user_id, direction, content[:2000], now))  # 限制 content 長度
        conn.commit()


def get_recent_interactions(user_id: str, limit: int = 20) -> list[dict]:
    """取得使用者最近的互動紀錄。"""
    with _lock:
        conn = get_conn()
        rows = conn.execute("""
            SELECT direction, content, created_at
            FROM interactions
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT ?
        """, (user_id, limit)).fetchall()
    return [dict(r) for r in rows]


# ── 股票追蹤清單 ───────────────────────────────────────────────

def watchlist_add(user_id: str, symbol: str) -> bool:
    """新增股票至追蹤清單。回傳 True 表示新增成功，False 表示已存在。"""
    now = datetime.utcnow().isoformat()
    symbol = symbol.upper()
    with _lock:
        conn = get_conn()
        try:
            conn.execute("""
                INSERT INTO watchlist (user_id, symbol, added_at)
                VALUES (?, ?, ?)
            """, (user_id, symbol, now))
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False  # UNIQUE 衝突 → 已存在


def watchlist_remove(user_id: str, symbol: str) -> bool:
    """從追蹤清單移除股票。回傳 True 表示刪除成功。"""
    symbol = symbol.upper()
    with _lock:
        conn = get_conn()
        cursor = conn.execute("""
            DELETE FROM watchlist WHERE user_id = ? AND symbol = ?
        """, (user_id, symbol))
        conn.commit()
    return cursor.rowcount > 0


def watchlist_get(user_id: str) -> list[str]:
    """取得使用者的追蹤清單（股票代碼列表）。"""
    with _lock:
        conn = get_conn()
        rows = conn.execute("""
            SELECT symbol FROM watchlist
            WHERE user_id = ?
            ORDER BY added_at ASC
        """, (user_id,)).fetchall()
    return [row["symbol"] for row in rows]


def watchlist_count(user_id: str) -> int:
    """取得追蹤清單數量。"""
    with _lock:
        conn = get_conn()
        row = conn.execute(
            "SELECT COUNT(*) as cnt FROM watchlist WHERE user_id = ?", (user_id,)
        ).fetchone()
    return row["cnt"] if row else 0
