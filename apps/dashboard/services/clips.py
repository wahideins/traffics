"""Klip pelanggaran untuk dashboard: mencocokkan kejadian dengan klip yang sudah jadi."""
from datetime import datetime

from ..recording import get_recording_manager
from . import recordings_view

LOOKUP_LIMIT = 200  # catatan terbaru per kamera yang dicocokkan dengan log kejadian


def _rows(camera_id, limit):
    try:
        rows = get_recording_manager().violations.list(camera=camera_id, limit=limit)
    except Exception:  # noqa: BLE001  (basis data pelanggaran belum siap tak boleh merusak dashboard)
        return []
    return [r for r in rows if r.get("status") == "ready" and r.get("clip_path")]


def attach_clips(camera_id, events):
    """Beri tiap kejadian pelanggaran `clip_id` bila klipnya sudah selesai dibuat. Kejadian dicocokkan lewat jenis dan waktu."""
    wanted = [e for e in events if e["type"] in ("speed", "wrong")]
    if not wanted:
        return events
    index = {(r["type"], round(r["t"], 3)): r["id"] for r in _rows(camera_id, LOOKUP_LIMIT)}
    for e in wanted:
        e["clip_id"] = index.get((e["type"], round(e["t"], 3)))
    return events


def recent_clips(camera_id, limit=6):
    out = []
    for r in _rows(camera_id, limit):
        out.append({
            "id": r["id"],
            "type": r["type"],
            "type_label": recordings_view.TYPE_LABEL.get(r["type"], r["type"]),
            "detail": r["detail"],
            "lane": r["lane"],
            "severity": r["severity"],
            "when": datetime.fromtimestamp(r["t"]).strftime("%d/%m %H:%M:%S"),
            "verification": r.get("verification", "unverified"),
            "verification_label": recordings_view.VERIFY_LABEL.get(r.get("verification", "unverified"), ""),
        })
    return out
