"""Rhythm learning & prediction engine for FreeNaps.

Analyses the last N days of events per type and predicts when
the next occurrence is likely, based on average intervals.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app import db
from app.db import EVENT_TYPES

_LOOKBACK_DAYS = 7
_MIN_EVENTS_FOR_PREDICTION = 3


def _seconds_between(a: str, b: str) -> int:
    return max(0, int((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()))


def _format_duration(seconds: int) -> str:
    if seconds < 0:
        return "maintenant"
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h{minutes:02d}"
    return f"{minutes}m{sec:02d}s"


def _format_time(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def compute_predictions() -> list[dict[str, Any]]:
    """Return a list of predictions sorted by expected next time."""
    now = datetime.now()
    cutoff = (now - timedelta(days=_LOOKBACK_DAYS)).isoformat(timespec="seconds")
    predictions: list[dict[str, Any]] = []

    for etype, meta in EVENT_TYPES.items():
        events = db.list_events(limit=100, event_type=etype)
        # only keep events within the lookback window
        recent = [
            e for e in events
            if e["started_at"] >= cutoff
        ]

        if len(recent) < _MIN_EVENTS_FOR_PREDICTION:
            continue

        # compute intervals between consecutive events (sorted chronologically)
        sorted_events = sorted(recent, key=lambda e: e["started_at"])
        intervals: list[int] = []
        for i in range(1, len(sorted_events)):
            intervals.append(
                _seconds_between(sorted_events[i - 1]["started_at"], sorted_events[i]["started_at"])
            )

        if not intervals:
            continue

        avg_interval = sum(intervals) / len(intervals)
        last_event = sorted_events[-1]
        last_time = datetime.fromisoformat(last_event["started_at"])
        predicted_next = last_time + timedelta(seconds=avg_interval)

        # also compute average duration for duration-type events
        avg_duration = None
        if meta["has_duration"]:
            durations = [
                _seconds_between(e["started_at"], e["ended_at"])
                for e in sorted_events
                if e.get("ended_at")
            ]
            if durations:
                avg_duration = int(sum(durations) / len(durations))

        delta = (predicted_next - now).total_seconds()
        predictions.append({
            "type": etype,
            "label": meta["label"],
            "emoji": meta["emoji"],
            "last_at": last_event["started_at"],
            "last_at_short": _format_time(last_time),
            "avg_interval_seconds": int(avg_interval),
            "avg_interval_text": _format_duration(int(avg_interval)),
            "avg_duration_seconds": avg_duration,
            "avg_duration_text": _format_duration(avg_duration) if avg_duration else None,
            "predicted_next": predicted_next.isoformat(timespec="seconds"),
            "predicted_next_short": _format_time(predicted_next),
            "delta_seconds": int(delta),
            "delta_text": _format_duration(int(abs(delta))),
            "is_overdue": delta < 0,
            "event_count": len(recent),
        })

    predictions.sort(key=lambda p: p["delta_seconds"])
    return predictions


def daily_summary() -> dict[str, Any]:
    """Stats for today, grouped by event type."""
    today = datetime.now().date()
    all_events = db.list_events(limit=200)
    today_events = [
        e for e in all_events
        if datetime.fromisoformat(e["started_at"]).date() == today
    ]

    by_type: dict[str, dict[str, Any]] = {}
    for etype, meta in EVENT_TYPES.items():
        typed = [e for e in today_events if e["type"] == etype]
        total_duration = 0
        for e in typed:
            if e.get("ended_at"):
                total_duration += _seconds_between(e["started_at"], e["ended_at"])

        by_type[etype] = {
            "label": meta["label"],
            "emoji": meta["emoji"],
            "count": len(typed),
            "total_duration_seconds": total_duration,
            "total_duration_text": _format_duration(total_duration) if total_duration else None,
        }

    return {
        "date": today.isoformat(),
        "total_events": len(today_events),
        "by_type": by_type,
    }

