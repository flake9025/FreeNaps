from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Generator

# ── Event type definitions ──────────────────────────────────────────
EVENT_TYPES: dict[str, dict[str, Any]] = {
    "nap":           {"label": "Sieste",          "emoji": "😴", "has_duration": True},
    "sleep":         {"label": "Coucher",         "emoji": "🌙", "has_duration": True},
    "breastfeeding": {"label": "Allaitement",     "emoji": "🤱", "has_duration": True},
    "bottle":        {"label": "Biberon",         "emoji": "🍼", "has_duration": False},
    "pumping":       {"label": "Tirage de lait",  "emoji": "🫙", "has_duration": True},
    "diaper":        {"label": "Couche",          "emoji": "👶", "has_duration": False},
    "solid_food":    {"label": "Nourriture",      "emoji": "🥄", "has_duration": False},
    "temperature":   {"label": "Température",     "emoji": "🌡️", "has_duration": False},
    "medication":    {"label": "Médicament",      "emoji": "💊", "has_duration": False},
}


def _default_db_path() -> Path:
    configured = os.getenv("DATABASE_PATH")
    if configured:
        return Path(configured)
    return Path("data") / "freenaps.db"


def ensure_database() -> Path:
    db_path = _default_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                type        TEXT NOT NULL,
                started_at  TEXT NOT NULL,
                ended_at    TEXT,
                data        TEXT DEFAULT '{}',
                note        TEXT DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        # migrate from old naps table if it exists
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
        if "naps" in tables:
            conn.execute(
                """
                INSERT INTO events (type, started_at, ended_at, note)
                SELECT 'nap', started_at, ended_at, note FROM naps
                """
            )
            conn.execute("DROP TABLE naps")

        conn.commit()

    return db_path


@contextmanager
def get_conn() -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(ensure_database())
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


# ── Settings ────────────────────────────────────────────────────────

def get_setting(key: str, default: str = "") -> str:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        conn.commit()


# ── Event helpers ───────────────────────────────────────────────────

def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["data"] = json.loads(d.get("data") or "{}")
    meta = EVENT_TYPES.get(d["type"], {})
    d["type_label"] = meta.get("label", d["type"])
    d["type_emoji"] = meta.get("emoji", "📌")
    return d


def start_event(event_type: str, note: str = "", data: dict | None = None) -> dict[str, Any]:
    if event_type not in EVENT_TYPES:
        raise ValueError(f"Type inconnu : {event_type}")

    now = datetime.now().isoformat(timespec="seconds")
    has_duration = EVENT_TYPES[event_type]["has_duration"]

    with get_conn() as conn:
        if has_duration:
            active = conn.execute(
                "SELECT id FROM events WHERE type = ? AND ended_at IS NULL LIMIT 1",
                (event_type,),
            ).fetchone()
            if active:
                raise ValueError(f"Un événement {EVENT_TYPES[event_type]['label']} est déjà actif")

        cursor = conn.execute(
            "INSERT INTO events(type, started_at, ended_at, data, note) VALUES(?, ?, ?, ?, ?)",
            (
                event_type,
                now,
                None if has_duration else now,
                json.dumps(data or {}),
                note.strip(),
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM events WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return _row_to_dict(row)


def end_event(event_type: str) -> dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        active = conn.execute(
            "SELECT * FROM events WHERE type = ? AND ended_at IS NULL ORDER BY started_at DESC LIMIT 1",
            (event_type,),
        ).fetchone()
        if not active:
            raise ValueError("Aucun événement actif")

        conn.execute("UPDATE events SET ended_at = ? WHERE id = ?", (now, active["id"]))
        conn.commit()
        row = conn.execute("SELECT * FROM events WHERE id = ?", (active["id"],)).fetchone()
        return _row_to_dict(row)


def get_active_events() -> dict[str, dict[str, Any] | None]:
    """Return the currently active (ongoing) event per duration-type."""
    result: dict[str, dict[str, Any] | None] = {}
    with get_conn() as conn:
        for etype, meta in EVENT_TYPES.items():
            if meta["has_duration"]:
                row = conn.execute(
                    "SELECT * FROM events WHERE type = ? AND ended_at IS NULL "
                    "ORDER BY started_at DESC LIMIT 1",
                    (etype,),
                ).fetchone()
                result[etype] = _row_to_dict(row) if row else None
    return result


def list_events(limit: int = 50, event_type: str | None = None) -> list[dict[str, Any]]:
    safe_limit = max(1, min(limit, 500))
    with get_conn() as conn:
        if event_type:
            rows = conn.execute(
                "SELECT * FROM events WHERE type = ? ORDER BY started_at DESC LIMIT ?",
                (event_type, safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM events ORDER BY started_at DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()
        return [_row_to_dict(r) for r in rows]


def update_event(event_id: int, note: str | None = None, data: dict | None = None) -> dict[str, Any]:
    with get_conn() as conn:
        existing = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        if not existing:
            raise ValueError("Événement introuvable")

        if note is not None:
            conn.execute("UPDATE events SET note = ? WHERE id = ?", (note.strip(), event_id))
        if data is not None:
            merged = json.loads(existing["data"] or "{}")
            merged.update(data)
            conn.execute("UPDATE events SET data = ? WHERE id = ?", (json.dumps(merged), event_id))

        conn.commit()
        row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        return _row_to_dict(row)


def delete_event(event_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
        conn.commit()
