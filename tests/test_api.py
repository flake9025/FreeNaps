from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient


def _new_client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "test.db"

    from app import db

    def patched_default_db_path() -> Path:
        return db_file

    db._default_db_path = patched_default_db_path

    from app.main import app

    return TestClient(app)


def test_start_and_end_nap(tmp_path: Path) -> None:
    client = _new_client(tmp_path)

    resp = client.post("/api/events/start", data={"event_type": "nap", "note": "sieste matin"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["type"] == "nap"
    assert data["ended_at"] is None

    resp = client.post("/api/events/nap/end")
    assert resp.status_code == 200
    assert resp.json()["ended_at"] is not None


def test_single_active_nap_rule(tmp_path: Path) -> None:
    client = _new_client(tmp_path)

    first = client.post("/api/events/start", data={"event_type": "nap"})
    assert first.status_code == 200

    second = client.post("/api/events/start", data={"event_type": "nap"})
    assert second.status_code == 409


def test_instant_event_diaper(tmp_path: Path) -> None:
    client = _new_client(tmp_path)

    resp = client.post(
        "/api/events/start",
        data={"event_type": "diaper", "note": "caca", "extra": '{"type_couche":"caca"}'},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["type"] == "diaper"
    # instant events have ended_at == started_at
    assert data["ended_at"] == data["started_at"]
    assert data["data"]["type_couche"] == "caca"


def test_bottle_with_quantity(tmp_path: Path) -> None:
    client = _new_client(tmp_path)

    resp = client.post(
        "/api/events/start",
        data={"event_type": "bottle", "extra": '{"quantite_ml": 120, "type_lait": "maternel"}'},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["data"]["quantite_ml"] == 120


def test_multiple_types_parallel(tmp_path: Path) -> None:
    """Can have a nap AND a breastfeeding active at the same time."""
    client = _new_client(tmp_path)

    r1 = client.post("/api/events/start", data={"event_type": "nap"})
    assert r1.status_code == 200

    r2 = client.post("/api/events/start", data={"event_type": "breastfeeding"})
    assert r2.status_code == 200

    # list active
    resp = client.get("/api/events")
    active = resp.json()["active"]
    assert active["nap"] is not None
    assert active["breastfeeding"] is not None


def test_settings_update(tmp_path: Path) -> None:
    client = _new_client(tmp_path)

    resp = client.post("/api/settings", data={"baby_name": "Lou"})
    assert resp.status_code == 200
    assert resp.json()["baby_name"] == "Lou"


def test_delete_event(tmp_path: Path) -> None:
    client = _new_client(tmp_path)

    created = client.post("/api/events/start", data={"event_type": "temperature", "extra": '{"temperature": 37.2}'})
    eid = created.json()["id"]

    resp = client.post(f"/api/events/{eid}/delete")
    assert resp.status_code == 200

    listing = client.get("/api/events")
    assert all(e["id"] != eid for e in listing.json()["items"])


def test_predictions_endpoint(tmp_path: Path) -> None:
    client = _new_client(tmp_path)

    resp = client.get("/api/predictions")
    assert resp.status_code == 200
    assert "predictions" in resp.json()
    assert "summary" in resp.json()


def test_homepage_loads(tmp_path: Path) -> None:
    client = _new_client(tmp_path)

    resp = client.get("/")
    assert resp.status_code == 200
    assert "FreeNaps" in resp.text
