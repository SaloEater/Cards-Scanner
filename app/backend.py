from __future__ import annotations

import base64
import json
import mimetypes
from pathlib import Path

import httpx

from app import config

# mobwebapp caps the scan/card/add body at 12 MB (MaxBody(12<<20)).
MAX_BODY_BYTES = 12 * 1024 * 1024


class BackendError(RuntimeError):
    """Message is meant for the operator and is shown as is."""


def _client(timeout: float) -> httpx.Client:
    if not config.MOBWEBAPP_URL:
        raise BackendError("MOBWEBAPP_URL is not set in .env.")
    if not config.SCANNER_API_KEY:
        raise BackendError("SCANNER_API_KEY is not set in .env.")
    return httpx.Client(
        base_url=config.MOBWEBAPP_URL.rstrip("/"),
        timeout=timeout,
        headers={"Authorization": f"Bearer {config.SCANNER_API_KEY}"},
    )


def _unwrap(r: httpx.Response):
    """Envelope is {"data": ..., "error": "", "code": ""}; a non-empty error is for the operator."""
    try:
        payload = r.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict) and payload.get("error"):
        raise BackendError(str(payload["error"]))
    r.raise_for_status()
    if not isinstance(payload, dict):
        raise BackendError("Unexpected response from the server.")
    return payload.get("data")


def list_channels() -> list[dict]:
    """[{id, key, name}]"""
    with _client(15) as c:
        return _unwrap(c.get("/api/v1/scan/channels")) or []


def list_templates() -> list[dict]:
    """[{id, name, channel_id|None, channel|None, mode: "per_break"|"series", breaks}]"""
    with _client(15) as c:
        return _unwrap(c.get("/api/v1/scan/templates")) or []


def create_planned_show(template_id: int, title: str, channel_id: int | None = None) -> dict:
    """Returns {id, title}. channel_id is sent only when the template has no channel."""
    body: dict = {"template_id": template_id, "title": title}
    if channel_id is not None:
        body["channel_id"] = channel_id
    with _client(30) as c:
        r = c.post("/api/v1/scan/planned_show/add", json=body)
        return _unwrap(r) or {}


def add_card(
    planned_show_id: int,
    filepath: Path,
    name: str,
    team: str,
    price: float,
    rotation: int = 0,
    break_number: int | None = None,
    box_code: str = "",
    art_bounds: tuple[int, int, int, int] | None = None,
    label_bounds: tuple[int, int, int, int] | None = None,
    label_text: dict | None = None,
) -> dict:
    """Returns {inventory_item_id, slot_id}. With no break_number the card goes to the planned show's pool."""
    body: dict = {
        "planned_show_id": planned_show_id,
        "name": name,
        "team": team,
        "price": price,
        "rotation": rotation,
    }
    if break_number is not None:
        body["break_number"] = break_number
    elif box_code:
        body["box_code"] = box_code
    for key, b in (("art_bounds", art_bounds), ("label_bounds", label_bounds)):
        if b is not None:
            x, y, w, h = b
            body[key] = {"x": x, "y": y, "w": w, "h": h}
    if label_text is not None:
        body["label_text"] = label_text
    body["content_type"] = mimetypes.guess_type(filepath.name)[0] or "image/jpeg"
    body["data"] = base64.b64encode(filepath.read_bytes()).decode("ascii")

    raw = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(raw) > MAX_BODY_BYTES:
        mb = len(raw) / (1024 * 1024)
        raise BackendError(
            f"Image for \"{name or filepath.name}\" is too large to upload "
            f"({mb:.1f} MB encoded, limit {MAX_BODY_BYTES // (1024 * 1024)} MB). "
            "Remove the card and scan it again, or lower CARD_OUTPUT_W/H or enable JPEG (RAW off)."
        )
    with _client(60) as c:
        r = c.post("/api/v1/scan/card/add", content=raw, headers={"Content-Type": "application/json"})
        return _unwrap(r) or {}
