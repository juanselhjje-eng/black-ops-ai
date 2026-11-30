"""Booking persistence isolated from conversation history, using the shared SQLite file."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import get_settings


class BookingConflictError(Exception):
    """Raised when the requested date and time slot is already occupied."""


@contextmanager
def _booking_connection():
    connection = _connect()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _connect() -> sqlite3.Connection:
    database = Path(get_settings().database_path)
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=15000")
    return connection


def _validate_date(value: str) -> str:
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
    except (TypeError, ValueError) as exc:
        raise ValueError("date must use YYYY-MM-DD format") from exc
    if parsed.strftime("%Y-%m-%d") != value:
        raise ValueError("date must use YYYY-MM-DD format")
    return value


def _validate_time_slot(value: str) -> str:
    try:
        parsed = datetime.strptime(value, "%H:%M")
    except (TypeError, ValueError) as exc:
        raise ValueError("time_slot must use HH:MM format") from exc
    if parsed.strftime("%H:%M") != value:
        raise ValueError("time_slot must use HH:MM format")
    return value


def init_bookings_db() -> None:
    with _booking_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT NOT NULL,
                customer_name TEXT NOT NULL,
                date TEXT NOT NULL,
                time_slot TEXT NOT NULL,
                package TEXT NOT NULL,
                players INTEGER NOT NULL CHECK (players BETWEEN 2 AND 10),
                status TEXT NOT NULL DEFAULT 'pending_payment',
                created_at TEXT NOT NULL,
                UNIQUE(date, time_slot)
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_bookings_date ON bookings(date)"
        )


def get_availability(date: str, time_slot: str | None = None) -> dict[str, Any]:
    date = _validate_date(date)
    if time_slot is not None:
        time_slot = _validate_time_slot(time_slot)
    init_bookings_db()
    with _booking_connection() as connection:
        rows = connection.execute(
            "SELECT time_slot FROM bookings WHERE date = ? ORDER BY time_slot",
            (date,),
        ).fetchall()
    occupied = [row["time_slot"] for row in rows]
    result: dict[str, Any] = {"date": date, "occupied_slots": occupied}
    if time_slot is not None:
        result["time_slot"] = time_slot
        result["available"] = time_slot not in occupied
    return result


def create_booking(
    phone: str,
    customer_name: str,
    date: str,
    time_slot: str,
    package: str,
    players: int,
) -> dict[str, Any]:
    date = _validate_date(date)
    time_slot = _validate_time_slot(time_slot)
    if not phone or not customer_name.strip():
        raise ValueError("phone and customer_name are required")
    if package not in {"Estándar", "Táctico", "Élite", "Personalizado"}:
        raise ValueError("package is not a supported Black Ops package")
    if isinstance(players, bool) or not 2 <= players <= 10:
        raise ValueError("players must be between 2 and 10")
    init_bookings_db()
    created_at = datetime.now(timezone.utc).isoformat()
    try:
        with _booking_connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO bookings
                    (phone, customer_name, date, time_slot, package, players, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'pending_payment', ?)
                """,
                (phone, customer_name.strip(), date, time_slot, package, players, created_at),
            )
            row = connection.execute(
                "SELECT * FROM bookings WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
            return dict(row)
    except sqlite3.IntegrityError as exc:
        if "UNIQUE constraint failed: bookings.date, bookings.time_slot" in str(exc):
            raise BookingConflictError("The requested date and time slot is already occupied") from exc
        raise


def list_bookings(date: str | None = None) -> list[dict[str, Any]]:
    if date is not None:
        date = _validate_date(date)
    init_bookings_db()
    with _booking_connection() as connection:
        if date is None:
            rows = connection.execute(
                "SELECT * FROM bookings ORDER BY date, time_slot, id"
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM bookings WHERE date = ? ORDER BY time_slot, id",
                (date,),
            ).fetchall()
    return [dict(row) for row in rows]
