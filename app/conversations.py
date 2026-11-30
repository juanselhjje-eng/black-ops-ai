"""Persistent conversation state and message history backed by SQLite."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import get_settings


@contextmanager
def _connection():
    """Commit or roll back each unit of work and always close the SQLite handle."""
    connection = _connect()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    database = Path(get_settings().database_path)
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=15000")
    return connection


def init_database() -> None:
    with _connection() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                phone TEXT PRIMARY KEY,
                mode TEXT NOT NULL DEFAULT 'automatic'
                    CHECK (mode IN ('automatic', 'human')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('customer', 'assistant', 'human', 'system')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(phone) REFERENCES conversations(phone) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_messages_phone_id ON messages(phone, id);
            """
        )


def _ensure_conversation(connection: sqlite3.Connection, phone: str) -> None:
    now = _now()
    connection.execute(
        """INSERT INTO conversations(phone, mode, created_at, updated_at)
        VALUES (?, 'automatic', ?, ?) ON CONFLICT(phone) DO NOTHING""",
        (phone, now, now),
    )


def get_mode(phone: str) -> str:
    init_database()
    with _connection() as connection:
        row = connection.execute("SELECT mode FROM conversations WHERE phone = ?", (phone,)).fetchone()
        return row["mode"] if row else "automatic"


def set_mode(phone: str, mode: str) -> str:
    if mode not in {"automatic", "human"}:
        raise ValueError("mode must be 'automatic' or 'human'")
    init_database()
    now = _now()
    with _connection() as connection:
        _ensure_conversation(connection, phone)
        connection.execute("UPDATE conversations SET mode = ?, updated_at = ? WHERE phone = ?", (mode, now, phone))
    return mode


def record_message(phone: str, role: str, content: str) -> int:
    if role not in {"customer", "assistant", "human", "system"}:
        raise ValueError("unsupported message role")
    init_database()
    with _connection() as connection:
        _ensure_conversation(connection, phone)
        cursor = connection.execute(
            "INSERT INTO messages(phone, role, content, created_at) VALUES (?, ?, ?, ?)",
            (phone, role, content, _now()),
        )
        connection.execute("UPDATE conversations SET updated_at = ? WHERE phone = ?", (_now(), phone))
        return int(cursor.lastrowid)


def get_messages(phone: str, limit: int = 50) -> list[dict[str, Any]]:
    if not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200")
    init_database()
    with _connection() as connection:
        rows = connection.execute(
            "SELECT id, role, content, created_at FROM messages WHERE phone = ? ORDER BY id DESC LIMIT ?",
            (phone, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def get_recent_context(phone: str, limit: int = 8) -> list[dict[str, str]]:
    """Return a small chronological context window, excluding internal audit events."""
    if not 1 <= limit <= 20:
        raise ValueError("context limit must be between 1 and 20")
    init_database()
    with _connection() as connection:
        rows = connection.execute(
            """SELECT role, content FROM messages
            WHERE phone = ? AND role IN ('customer', 'assistant', 'human')
            ORDER BY id DESC LIMIT ?""",
            (phone, limit),
        ).fetchall()
    return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]


def get_conversation(phone: str) -> dict[str, Any]:
    init_database()
    with _connection() as connection:
        row = connection.execute(
            "SELECT phone, mode, created_at, updated_at FROM conversations WHERE phone = ?",
            (phone,),
        ).fetchone()
    if row is None:
        return {"phone": phone, "mode": "automatic", "created_at": None, "updated_at": None}
    return dict(row)


def record_assistant_if_automatic(phone: str, content: str) -> bool:
    """Atomically persist an assistant draft only if human takeover is still off."""
    init_database()
    now = _now()
    with _connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        _ensure_conversation(connection, phone)
        row = connection.execute(
            "SELECT mode FROM conversations WHERE phone = ?", (phone,)
        ).fetchone()
        if row["mode"] != "automatic":
            return False
        connection.execute(
            "INSERT INTO messages(phone, role, content, created_at) VALUES (?, 'assistant', ?, ?)",
            (phone, content, now),
        )
        connection.execute(
            "UPDATE conversations SET updated_at = ? WHERE phone = ?", (now, phone)
        )
        return True


def check_database() -> None:
    """Raise sqlite errors when storage is unavailable or corrupted."""
    init_database()
    with _connection() as connection:
        result = connection.execute("PRAGMA quick_check").fetchone()
        if result is None or result[0] != "ok":
            raise sqlite3.DatabaseError("SQLite integrity check failed")


def begin_customer_turn(
    phone: str, content: str, limit: int = 8
) -> tuple[str, list[dict[str, str]]]:
    """Atomically read the mode/context and persist the incoming customer message."""
    if not 1 <= limit <= 20:
        raise ValueError("context limit must be between 1 and 20")
    init_database()
    with _connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        _ensure_conversation(connection, phone)
        state = connection.execute(
            "SELECT mode FROM conversations WHERE phone = ?", (phone,)
        ).fetchone()
        rows = connection.execute(
            """SELECT role, content FROM messages
            WHERE phone = ? AND role IN ('customer', 'assistant', 'human')
            ORDER BY id DESC LIMIT ?""",
            (phone, limit),
        ).fetchall()
        history = [
            {"role": row["role"], "content": row["content"]}
            for row in reversed(rows)
        ]
        now = _now()
        connection.execute(
            "INSERT INTO messages(phone, role, content, created_at) VALUES (?, 'customer', ?, ?)",
            (phone, content, now),
        )
        connection.execute(
            "UPDATE conversations SET updated_at = ? WHERE phone = ?", (now, phone)
        )
        return state["mode"], history
