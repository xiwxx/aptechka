# SQLite-база: пользователи, сессии, лекарства, напоминания, семья, Telegram.
import json
import sqlite3
from datetime import datetime, timedelta, timezone

from . import config


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_db() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS medicines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                purpose TEXT DEFAULT '',
                quantity REAL DEFAULT 0,
                unit TEXT DEFAULT 'таб.',
                expiry TEXT DEFAULT '',
                dosage TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                medicine TEXT NOT NULL,
                time TEXT NOT NULL,
                note TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS family (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                role TEXT DEFAULT '',
                avatar TEXT DEFAULT '👤'
            );
            CREATE TABLE IF NOT EXISTS telegram_links (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                chat_id TEXT NOT NULL,
                linked_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS telegram_codes (
                code TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS snoozes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                reminder_id INTEGER NOT NULL REFERENCES reminders(id) ON DELETE CASCADE,
                fire_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notifications_log (
                user_id INTEGER NOT NULL,
                kind TEXT NOT NULL,      -- 'reminder' | 'expiry'
                item_id TEXT NOT NULL,   -- id напоминания или лекарства
                day TEXT NOT NULL,       -- дата отправки 'YYYY-MM-DD'
                PRIMARY KEY (user_id, kind, item_id, day)
            );
            """
        )


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ===== пользователи и сессии =====

def create_user(name: str, email: str, password_hash: str, salt: str) -> sqlite3.Row:
    with get_db() as db:
        cur = db.execute(
            "INSERT INTO users (name, email, password_hash, salt, created_at) VALUES (?, ?, ?, ?, ?)",
            (name, email, password_hash, salt, now_iso()),
        )
        db.commit()
        return db.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()


def get_user_by_email(email: str) -> sqlite3.Row | None:
    with get_db() as db:
        return db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()


def get_user_by_id(user_id: int) -> sqlite3.Row | None:
    with get_db() as db:
        return db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def update_user(user_id: int, fields: dict) -> sqlite3.Row | None:
    if not fields:
        return get_user_by_id(user_id)
    sets = ", ".join(f"{k} = ?" for k in fields)
    with get_db() as db:
        db.execute(f"UPDATE users SET {sets} WHERE id = ?", (*fields.values(), user_id))
    return get_user_by_id(user_id)


def create_session(user_id: int, token: str) -> None:
    with get_db() as db:
        db.execute(
            "INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
            (token, user_id, now_iso()),
        )


def delete_session(token: str) -> None:
    with get_db() as db:
        db.execute("DELETE FROM sessions WHERE token = ?", (token,))


def get_user_by_token(token: str) -> sqlite3.Row | None:
    with get_db() as db:
        row = db.execute(
            """
            SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
    return row


# ===== CRUD-таблицы (лекарства / напоминания / семья) =====

def list_items(table: str, user_id: int) -> list[dict]:
    assert table in ("medicines", "reminders", "family")
    with get_db() as db:
        rows = db.execute(
            f"SELECT * FROM {table} WHERE user_id = ? ORDER BY id", (user_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def insert_item(table: str, user_id: int, data: dict) -> dict:
    assert table in ("medicines", "reminders", "family")
    cols = ", ".join(data)
    marks = ", ".join("?" for _ in data)
    with get_db() as db:
        cur = db.execute(
            f"INSERT INTO {table} (user_id, {cols}) VALUES (?, {marks})",
            (user_id, *data.values()),
        )
        row = db.execute(f"SELECT * FROM {table} WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def update_item(table: str, item_id: int, user_id: int, data: dict) -> dict | None:
    assert table in ("medicines", "reminders", "family")
    sets = ", ".join(f"{k} = ?" for k in data)
    with get_db() as db:
        cur = db.execute(
            f"UPDATE {table} SET {sets} WHERE id = ? AND user_id = ?",
            (*data.values(), item_id, user_id),
        )
        if cur.rowcount == 0:
            return None
        row = db.execute(f"SELECT * FROM {table} WHERE id = ?", (item_id,)).fetchone()
    return dict(row)


def delete_item(table: str, item_id: int, user_id: int) -> bool:
    assert table in ("medicines", "reminders", "family")
    with get_db() as db:
        cur = db.execute(f"DELETE FROM {table} WHERE id = ? AND user_id = ?", (item_id, user_id))
    return cur.rowcount > 0


# ===== Telegram: привязка чата =====

def save_link_code(user_id: int, code: str, ttl_minutes: int = 15) -> None:
    expires = (datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)).isoformat(timespec="seconds")
    with get_db() as db:
        db.execute("DELETE FROM telegram_codes WHERE user_id = ?", (user_id,))
        db.execute(
            "INSERT INTO telegram_codes (code, user_id, expires_at) VALUES (?, ?, ?)",
            (code, user_id, expires),
        )


def consume_link_code(code: str) -> int | None:
    """Возвращает user_id, если код свежий, и удаляет его."""
    with get_db() as db:
        row = db.execute("SELECT * FROM telegram_codes WHERE code = ?", (code,)).fetchone()
        if not row:
            return None
        if row["expires_at"] < now_iso():
            db.execute("DELETE FROM telegram_codes WHERE code = ?", (code,))
            return None
        db.execute("DELETE FROM telegram_codes WHERE code = ?", (code,))
        return row["user_id"]


def link_chat(user_id: int, chat_id: str) -> None:
    with get_db() as db:
        db.execute("DELETE FROM telegram_links WHERE chat_id = ?", (chat_id,))
        db.execute(
            "INSERT INTO telegram_links (user_id, chat_id, linked_at) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET chat_id = excluded.chat_id, linked_at = excluded.linked_at",
            (user_id, chat_id, now_iso()),
        )


def unlink_chat(user_id: int) -> None:
    with get_db() as db:
        db.execute("DELETE FROM telegram_links WHERE user_id = ?", (user_id,))


def get_chat_id(user_id: int) -> str | None:
    with get_db() as db:
        row = db.execute("SELECT chat_id FROM telegram_links WHERE user_id = ?", (user_id,)).fetchone()
    return row["chat_id"] if row else None


def all_linked_users() -> list[dict]:
    with get_db() as db:
        rows = db.execute(
            "SELECT u.id, u.name, u.email, l.chat_id FROM telegram_links l JOIN users u ON u.id = l.user_id"
        ).fetchall()
    return [dict(r) for r in rows]


# ===== отложенные напоминания (кнопка «Через 10 минут») =====

def add_snooze(user_id: int, reminder_id: int, minutes: int) -> None:
    import datetime
    fire_at = (datetime.datetime.now() + datetime.timedelta(minutes=minutes)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    with get_db() as db:
        db.execute(
            "INSERT INTO snoozes (user_id, reminder_id, fire_at) VALUES (?, ?, ?)",
            (user_id, reminder_id, fire_at),
        )


def due_snoozes() -> list[dict]:
    """Все отложенные напоминания, время которых уже пришло."""
    import datetime
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM snoozes WHERE fire_at <= ? ORDER BY fire_at", (now,)
        ).fetchall()
    return [dict(r) for r in rows]


def due_snoozes_for_user(user_id: int) -> list[dict]:
    """Отложенные напоминания конкретного пользователя, время которых пришло."""
    import datetime
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM snoozes WHERE user_id = ? AND fire_at <= ? ORDER BY fire_at",
            (user_id, now),
        ).fetchall()
    return [dict(r) for r in rows]


def delete_snooze(snooze_id: int) -> None:
    with get_db() as db:
        db.execute("DELETE FROM snoozes WHERE id = ?", (snooze_id,))


# ===== журнал уведомлений (чтобы не слать одно и то же) =====

def notification_sent(user_id: int, kind: str, item_id: str, day: str) -> bool:
    with get_db() as db:
        row = db.execute(
            "SELECT 1 FROM notifications_log WHERE user_id = ? AND kind = ? AND item_id = ? AND day = ?",
            (user_id, kind, str(item_id), day),
        ).fetchone()
    return bool(row)


def mark_notification(user_id: int, kind: str, item_id: str, day: str) -> None:
    with get_db() as db:
        db.execute(
            "INSERT OR IGNORE INTO notifications_log (user_id, kind, item_id, day) VALUES (?, ?, ?, ?)",
            (user_id, kind, str(item_id), day),
        )


def user_medicines_raw(user_id: int) -> list[dict]:
    return list_items("medicines", user_id)


def user_reminders_raw(user_id: int) -> list[dict]:
    return list_items("reminders", user_id)


def get_reminder_by_id(reminder_id: int) -> sqlite3.Row | None:
    with get_db() as db:
        return db.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()


def decrement_medicine(user_id: int, name: str) -> tuple[sqlite3.Row, int] | None:
    """Уменьшает запас лекарства с таким названием на 1 (не ниже нуля).

    Возвращает (лекарство, новое количество) или None, если не найдено.
    """
    with get_db() as db:
        row = db.execute(
            "SELECT * FROM medicines WHERE user_id = ? AND LOWER(name) = LOWER(?) ORDER BY id LIMIT 1",
            (user_id, name),
        ).fetchone()
        if not row:
            return None
        new_qty = max(float(row["quantity"]) - 1, 0)
        db.execute("UPDATE medicines SET quantity = ? WHERE id = ?", (new_qty, row["id"]))
        updated = dict(row)
    updated["quantity"] = new_qty
    return updated, new_qty


def dump_debug() -> str:
    """Для отладки: краткое содержимое базы."""
    with get_db() as db:
        tables = [r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()]
        out = {}
        for t in tables:
            out[t] = db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    return json.dumps(out, ensure_ascii=False)
