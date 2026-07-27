import json
import sqlite3
import threading
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import Position, Signal
from .settings import DEFAULT_CONFIG_PATH, load_defaults


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runtime_state (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    contract TEXT NOT NULL,
    price TEXT NOT NULL,
    session TEXT NOT NULL,
    value TEXT NOT NULL,
    threshold TEXT NOT NULL,
    volume_60s INTEGER NOT NULL,
    source TEXT NOT NULL,
    notification_status TEXT NOT NULL DEFAULT 'disabled',
    notification_error TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    details_json TEXT NOT NULL,
    occurred_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS position (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    enabled INTEGER NOT NULL,
    side TEXT NOT NULL,
    cost_price TEXT NOT NULL,
    loss_threshold TEXT NOT NULL,
    notified INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS consent (
    eula_version TEXT PRIMARY KEY,
    user_name TEXT NOT NULL,
    accepted_at TEXT NOT NULL,
    app_version TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trial (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    activated_at TEXT NOT NULL
);
"""


def utc_iso() -> str:
    return datetime.now().astimezone().isoformat()


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._local = threading.local()
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.path), timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=10000")
        return connection

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript(SCHEMA)
            count = connection.execute("SELECT COUNT(*) FROM settings").fetchone()[0]
            if count == 0:
                now = utc_iso()
                defaults = load_defaults(DEFAULT_CONFIG_PATH)
                connection.executemany(
                    "INSERT INTO settings(key, value_json, updated_at) VALUES (?, ?, ?)",
                    [(key, json.dumps(value), now) for key, value in defaults.items()],
                )

    def get_settings(self) -> Dict[str, Any]:
        with self.connect() as connection:
            rows = connection.execute("SELECT key, value_json FROM settings").fetchall()
        return {row["key"]: json.loads(row["value_json"]) for row in rows}

    def update_settings(self, values: Dict[str, Any]) -> None:
        now = utc_iso()
        with self.connect() as connection:
            connection.executemany(
                """
                INSERT INTO settings(key, value_json, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
                    updated_at=excluded.updated_at
                """,
                [(key, json.dumps(value), now) for key, value in values.items()],
            )
        self.audit("settings_changed", {"keys": sorted(values)})

    def set_state(self, key: str, value: Any) -> None:
        now = utc_iso()
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO runtime_state(key, value_json, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
                    updated_at=excluded.updated_at
                """,
                (key, json.dumps(value), now),
            )

    def get_state(self) -> Dict[str, Dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT key, value_json, updated_at FROM runtime_state"
            ).fetchall()
        return {
            row["key"]: {
                "value": json.loads(row["value_json"]),
                "updated_at": row["updated_at"],
            }
            for row in rows
        }

    def audit(self, action: str, details: Dict[str, Any]) -> None:
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO audit_log(action, details_json, occurred_at) VALUES (?, ?, ?)",
                (action, json.dumps(details, ensure_ascii=False), utc_iso()),
            )

    def add_event(self, signal: Signal) -> int:
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO events(
                    kind, occurred_at, contract, price, session, value,
                    threshold, volume_60s, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    signal.kind,
                    signal.timestamp.isoformat(),
                    signal.contract,
                    str(signal.price),
                    signal.session,
                    str(signal.value),
                    str(signal.threshold),
                    signal.volume_60s,
                    signal.source,
                ),
            )
            return int(cursor.lastrowid)

    def set_notification(self, event_id: int, status: str, error: Optional[str] = None) -> None:
        safe_error = error[:500] if error else None
        with self.connect() as connection:
            connection.execute(
                "UPDATE events SET notification_status=?, notification_error=? WHERE id=?",
                (status, safe_error, event_id),
            )

    def recent_events(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]

    def get_position(self) -> Optional[Position]:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM position WHERE singleton=1").fetchone()
        if not row:
            return None
        return Position(
            enabled=bool(row["enabled"]),
            side=row["side"],
            cost_price=Decimal(row["cost_price"]),
            loss_threshold=Decimal(row["loss_threshold"]),
            notified=bool(row["notified"]),
        )

    def save_position(self, position: Position) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO position(
                    singleton, enabled, side, cost_price, loss_threshold, notified, updated_at
                ) VALUES (1, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(singleton) DO UPDATE SET
                    enabled=excluded.enabled, side=excluded.side,
                    cost_price=excluded.cost_price,
                    loss_threshold=excluded.loss_threshold,
                    notified=excluded.notified, updated_at=excluded.updated_at
                """,
                (
                    int(position.enabled),
                    position.side,
                    str(position.cost_price),
                    str(position.loss_threshold),
                    int(position.notified),
                    utc_iso(),
                ),
            )
        self.audit("position_changed", {"enabled": position.enabled, "side": position.side})

    def mark_position_notified(self) -> None:
        with self.connect() as connection:
            connection.execute(
                "UPDATE position SET notified=1, updated_at=? WHERE singleton=1", (utc_iso(),)
            )

    def clear_position(self) -> None:
        with self.connect() as connection:
            connection.execute("DELETE FROM position WHERE singleton=1")
        self.audit("position_cleared", {})

    def accept_eula(self, version: str, user_name: str, app_version: str) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO consent(eula_version, user_name, accepted_at, app_version)
                VALUES (?, ?, ?, ?)
                """,
                (version, user_name, utc_iso(), app_version),
            )
        self.audit("eula_accepted", {"version": version, "user_name": user_name})

    def has_consent(self, version: str) -> bool:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM consent WHERE eula_version=?", (version,)
            ).fetchone()
        return row is not None

    def activate_trial(self, activated_at: datetime) -> None:
        with self.connect() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO trial(singleton, activated_at) VALUES (1, ?)",
                (activated_at.isoformat(),),
            )

    def trial_started_at(self) -> Optional[datetime]:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT activated_at FROM trial WHERE singleton=1"
            ).fetchone()
        return datetime.fromisoformat(row["activated_at"]) if row else None

