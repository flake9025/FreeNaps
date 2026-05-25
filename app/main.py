from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import db
from app.db import EVENT_TYPES
from app.predictions import compute_predictions, daily_summary, _seconds_between, _format_duration

app = FastAPI(title="FreeNaps", version="2.0.0")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")


@app.on_event("startup")
def on_startup() -> None:
    db.ensure_database()


# ── Web UI ──────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def home(request: Request, tab: str = "home") -> HTMLResponse:
    events = db.list_events(limit=50)
    active = db.get_active_events()
    baby_name = db.get_setting("baby_name", "Bébé")
    predictions = compute_predictions()
    summary = daily_summary()

    # enrich events with duration text & ago text
    now = datetime.now()
    for ev in events:
        if ev.get("ended_at"):
            secs = _seconds_between(ev["started_at"], ev["ended_at"])
            ev["duration_text"] = _format_duration(secs)
        elif ev.get("ended_at") is None and EVENT_TYPES.get(ev["type"], {}).get("has_duration"):
            ev["duration_text"] = "en cours"
        else:
            ev["duration_text"] = ""

        # "il y a" text for action tiles
        ago_seconds = max(0, int((now - datetime.fromisoformat(ev["started_at"])).total_seconds()))
        ev["ago_text"] = _format_duration(ago_seconds)

    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "tab": tab,
            "events": events,
            "active": active,
            "baby_name": baby_name,
            "predictions": predictions,
            "summary": summary,
            "event_types": EVENT_TYPES,
        },
    )


# ── API ─────────────────────────────────────────────────────────────

@app.post("/api/events/start")
def api_start_event(
    event_type: str = Form(...),
    note: str = Form(default=""),
    extra: str = Form(default="{}"),
) -> dict[str, Any]:
    try:
        data = json.loads(extra) if extra else {}
    except json.JSONDecodeError:
        data = {}
    try:
        return db.start_event(event_type, note, data)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/events/{event_type}/end")
def api_end_event(event_type: str) -> dict[str, Any]:
    try:
        return db.end_event(event_type)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/events")
def api_list_events(
    limit: int = Query(default=50, ge=1, le=500),
    event_type: str | None = Query(default=None),
) -> dict[str, Any]:
    events = db.list_events(limit=limit, event_type=event_type)
    return {"items": events, "active": db.get_active_events()}


@app.post("/api/events/{event_id}/update")
def api_update_event(
    event_id: int,
    note: str = Form(default=None),
    extra: str = Form(default=None),
) -> dict[str, Any]:
    data = None
    if extra:
        try:
            data = json.loads(extra)
        except json.JSONDecodeError:
            pass
    try:
        return db.update_event(event_id, note=note, data=data)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/events/{event_id}/delete")
def api_delete_event(event_id: int) -> dict[str, str]:
    db.delete_event(event_id)
    return {"status": "deleted"}


@app.get("/api/predictions")
def api_predictions() -> dict[str, Any]:
    return {"predictions": compute_predictions(), "summary": daily_summary()}


@app.post("/api/settings")
def api_update_settings(baby_name: str = Form(...)) -> dict[str, str]:
    cleaned = baby_name.strip() or "Bébé"
    db.set_setting("baby_name", cleaned)
    return {"baby_name": cleaned}

