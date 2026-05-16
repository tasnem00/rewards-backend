"""
database.py — Rewards Hub Backend
"""

import sqlite3
import os

DB_PATH = os.getenv("DB_PATH", "bank.db")


def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            username   TEXT    UNIQUE,
            email      TEXT    UNIQUE,
            name       TEXT,
            balance    REAL    NOT NULL DEFAULT 0.0,
            created_at TEXT    NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS transactions (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER NOT NULL,
            type            TEXT    NOT NULL
                                CHECK(type IN ('deposit','withdrawal','transfer','offer_reward')),
            amount          REAL    NOT NULL CHECK(amount > 0),
            description     TEXT,
            external_tx_id  TEXT    UNIQUE,
            created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS postback_logs (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            external_tx_id TEXT    NOT NULL UNIQUE,
            user_id        INTEGER NOT NULL,
            offer_id       TEXT    NOT NULL,
            amount         REAL    NOT NULL,
            currency       TEXT    NOT NULL DEFAULT 'USD',
            status         TEXT    NOT NULL
                               CHECK(status IN ('success','duplicate','invalid_sig','user_not_found','error')),
            raw_params     TEXT,
            ip_address     TEXT,
            created_at     TEXT    NOT NULL DEFAULT (datetime('now'))
        );

        CREATE INDEX IF NOT EXISTS idx_users_username    ON users(username);
        CREATE INDEX IF NOT EXISTS idx_users_email       ON users(email);
        CREATE INDEX IF NOT EXISTS idx_transactions_user ON transactions(user_id);
        CREATE INDEX IF NOT EXISTS idx_transactions_ext  ON transactions(external_tx_id);
    """)
    conn.commit()
    conn.close()


def get_user_by_id(conn, user_id: int):
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

def get_user_by_username(conn, username: str):
    return conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

def get_user_by_email(conn, email: str):
    return conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

def get_all_users(conn):
    return conn.execute("SELECT * FROM users ORDER BY id").fetchall()

def create_user(conn, username: str, email: str = None,
                name: str = None, balance: float = 0.0) -> int:
    cursor = conn.execute(
        "INSERT INTO users (username, email, name, balance) VALUES (?, ?, ?, ?)",
        (username, email, name or username, balance)
    )
    conn.commit()
    return cursor.lastrowid

def is_duplicate(conn, external_tx_id: str) -> bool:
    row = conn.execute(
        "SELECT id FROM postback_logs WHERE external_tx_id = ?", (external_tx_id,)
    ).fetchone()
    return row is not None

def credit_offer_reward(conn, user_id, amount, offer_id,
                        external_tx_id, currency, raw_params, ip_address):
    user = get_user_by_id(conn, user_id)
    if not user:
        _log(conn, external_tx_id, user_id, offer_id, amount,
             currency, "user_not_found", raw_params, ip_address)
        return {"status": "user_not_found"}
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE users SET balance = balance + ? WHERE id = ?", (amount, user_id))
        conn.execute(
            "INSERT INTO transactions (user_id, type, amount, description, external_tx_id) "
            "VALUES (?, 'offer_reward', ?, ?, ?)",
            (user_id, amount, f"Offer reward: {offer_id}", external_tx_id)
        )
        conn.execute(
            "INSERT INTO postback_logs "
            "(external_tx_id, user_id, offer_id, amount, currency, status, raw_params, ip_address) "
            "VALUES (?, ?, ?, ?, ?, 'success', ?, ?)",
            (external_tx_id, user_id, offer_id, amount, currency, raw_params, ip_address)
        )
        conn.commit()
        new_bal = conn.execute("SELECT balance FROM users WHERE id = ?", (user_id,)).fetchone()["balance"]
        return {"status": "success", "user_id": user_id, "credited": amount, "new_balance": new_bal}
    except Exception as e:
        conn.rollback()
        _log(conn, external_tx_id, user_id, offer_id, amount, currency, "error", raw_params, ip_address)
        raise e

def _log(conn, external_tx_id, user_id, offer_id, amount,
         currency, status, raw_params, ip_address):
    try:
        conn.execute(
            "INSERT OR IGNORE INTO postback_logs "
            "(external_tx_id, user_id, offer_id, amount, currency, status, raw_params, ip_address) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (external_tx_id, user_id, offer_id, amount, currency, status, raw_params, ip_address)
        )
        conn.commit()
    except Exception:
        pass

def get_user_transactions(conn, user_id: int):
    return conn.execute(
        "SELECT id, type, amount, description, external_tx_id, created_at "
        "FROM transactions WHERE user_id = ? ORDER BY id DESC", (user_id,)
    ).fetchall()

def get_postback_logs(conn, limit: int = 50):
    return conn.execute(
        "SELECT pl.*, u.username AS user_name FROM postback_logs pl "
        "LEFT JOIN users u ON pl.user_id = u.id ORDER BY pl.id DESC LIMIT ?", (limit,)
    ).fetchall()
