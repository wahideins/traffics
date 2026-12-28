"""Perakit konteks template: satu fungsi yang dipakai halaman penuh dan semua panel.

Semua kamera memakai analitik nyata dari modul deteksi; sebelum ada data
(model belum diatur/belum ada frame) analitiknya kosong ("—"), bukan angka palsu.
Tanpa satu pun kamera, konteks hanya memuat `camera=None` untuk tampilan kosong.
"""
import json

from ..detection.manager import get_detection_manager
from ..streaming import get_manager
from .clips import attach_clips, recent_clips
from .constants import FLOW_LEVELS, SPEED_BINS, TIME_RANGES, VEHICLE_CLASSES
from .events import build_event_filters
from .live_analytics import build_live_analytics
from .registry import get_camera, list_cameras

NO_DATA = "—"
EVENTS_SHOWN = 30  # sisanya tetap tersimpan; log di layar dibatasi agar halaman tak panjang

_STREAM_LABELS = {
    "idle": "MENYIAPKAN",
    "connecting": "MENGHUBUNGKAN",
    "live": "LIVE",
    "error": "TERPUTUS",
    "stopped": "BERHENTI",
}


def build_dashboard_context(params, now) -> dict:
    """`params`: DashboardParams. `now`: datetime lokal (aware)."""
    camera = get_camera(params.camera_id)
    cfg = TIME_RANGES[params.range_key]

    context = {
        "camera": camera,
        "cameras": _camera_tabs(camera),
        "stream": _stream_view(camera) if camera else None,
        "vehicle_classes": VEHICLE_CLASSES,
        "time_range": {
            "key": params.range_key,
            "label": cfg["label"],
            "unit": cfg["unit"],
            "x_labels": cfg["x_labels"],
        },
        "ranges": [
            {"key": key, "label": value["label"], "active": key == params.range_key}
            for key, value in TIME_RANGES.items()
        ],
        "event_type": params.event_type,
        "event_filters": build_event_filters(params.event_type),
    }

    if camera is None:  # belum ada kamera: tampilan kosong yang mengarahkan ke Pengaturan
        context.update({"analytics": False, "detection": None, "stream": None, "events": [], "clips": []})
        return context

    # Analitik nyata bila deteksi sudah menghasilkan data, selain itu kosong + alasan.
    detection = get_detection_manager()
    snapshot = detection.snapshot(camera.id)
    context["detection"] = _detection_view(camera, detection.status(camera.id), snapshot)
    if snapshot is not None and snapshot["ready"]:
        context["analytics"] = True
        series = detection.series(camera.id, cfg["points"], cfg["step"])
        context.update(build_live_analytics(camera, snapshot, series, params.range_key, params.event_type))
    else:
        context["analytics"] = False
        context.update(_empty_analytics(camera, params))
    context["events"] = context["events"][:EVENTS_SHOWN]
    attach_clips(camera.id, context["events"])
    context["clips"] = recent_clips(camera.id)
    return context


# --- kamera yang belum punya data deteksi ------------------------------------
def _empty_analytics(camera, params):
    waiting = "Menunggu data deteksi"
    return {
        "flow": {
            "key": "unknown",
            "label": "Belum ada data",
            "los": NO_DATA,
            "desc": "Analitik muncul setelah deteksi berjalan untuk kamera ini.",
            "marker": "0",
            "speed": NO_DATA,
            "density": NO_DATA,
            "rate": NO_DATA,
            "travel": NO_DATA,
        },
        "directions": [],
        "insight": "Belum ada data deteksi untuk kamera ini.",
        "kpi": {
            "total": NO_DATA,
            "flow": NO_DATA,
            "flow_note": waiting,
            "avg": NO_DATA,
            "avg_note": f"Batas kecepatan {camera.speed_limit} km/j",
            "speeding": NO_DATA,
            "speeding_note": waiting,
            "limit": camera.speed_limit,
            "speeding_pct": NO_DATA,
            "wrong": NO_DATA,
            "wrong_tone": "",
        },
        "counts": {
            "rows": [
                {"key": vc["key"], "name": vc["name"], "a": "0", "b": "0", "total": "0", "pct": 0}
                for vc in VEHICLE_CLASSES
            ],
            "sum_a": "0",
            "sum_b": "0",
            "sum_all": "0",
            "total_raw": 0,
        },
        "speed": {
            "bins": [
                {"label": label, "count": "0", "h": "0.0", "over": lower >= camera.speed_limit}
                for label, lower in SPEED_BINS
            ],
            "avg": NO_DATA,
            "max": NO_DATA,
            "limit": camera.speed_limit,
            "speeding": NO_DATA,
            "speeding_pct": NO_DATA,
        },
        "volume": {"bars": [], "y_max": "0", "y_mid": "0"},
        "congestion": {"bars": [], "peak": NO_DATA, "share": NO_DATA},
        "wrong_way": {
            "count": NO_DATA,
            "has": False,
            "last_time": "Belum ada kejadian",
            "last_detail": waiting + ".",
        },
        "events": [],
        "vehicles": [],
        "hud": {"a": NO_DATA, "b": NO_DATA},
        "alert": "",
    }


# --- umum --------------------------------------------------------------------
def _live_level(cam):
    """Level arus kamera RTSP dari deteksi, atau None bila belum ada data."""
    snapshot = get_detection_manager().snapshot(cam.id)
    if snapshot is not None and snapshot["ready"]:
        return snapshot["level"]
    return None


def _camera_tabs(active_camera):
    tabs = []
    for cam in list_cameras():
        live_level = _live_level(cam)
        if live_level:
            level_key, level_label = live_level, FLOW_LEVELS[live_level]["label"]
        else:
            level_key, level_label = "unknown", "RTSP"
        tabs.append(
            {
                "id": cam.id,
                "short": cam.short,
                "active": active_camera is not None and cam.id == active_camera.id,
                "level": level_key,
                "level_label": level_label,
            }
        )
    return tabs


def _stream_view(camera):
    """Status koneksi nyata kamera."""
    status = get_manager().status(camera.id)
    state = status.state if status else "idle"
    return {
        "state": state,
        "label": _STREAM_LABELS.get(state, state.upper()),
        "message": (status.message if state != "live" else status.warning) if status else "",
        "resolution": f"{status.width}×{status.height}" if status and status.width else "",
        "fps": f"{status.fps:.0f}" if status and status.fps else "",
    }


def _detection_view(camera, status, snapshot):
    """Ringkasan status deteksi untuk kamera RTSP (pesan di bawah video)."""
    state = status.state
    calibrated = bool(snapshot and snapshot["configured"])
    ready = bool(snapshot and snapshot["ready"])
    speed_ready = bool(snapshot and snapshot["speed_ready"])
    wrong_ready = bool(snapshot and snapshot["can_wrong_way"])

    if state == "unavailable":
        notice = f"Deteksi belum aktif. {status.message}"
    elif state == "error":
        notice = status.message or "Deteksi bermasalah."
    elif state == "loading" or not ready:
        notice = "Memuat model deteksi dan menunggu frame pertama…"
    elif not calibrated:
        notice = "Kalibrasi belum diatur: Arah A dianggap kiri ke kanan; kecepatan dan lawan arah nonaktif."
    elif not speed_ready or not wrong_ready:
        missing = []
        if not speed_ready:
            missing.append("kecepatan (jarak referensi)")
        if not wrong_ready:
            missing.append("lawan arah (median atau jalan satu arah)")
        notice = "Belum aktif: " + " dan ".join(missing) + "."
    else:
        notice = ""
    return {
        "state": state,
        "notice": notice,
        "calibration_json": json.dumps(camera.calibration, separators=(",", ":")) if camera.calibration else "",
        "calibrated": calibrated,
        "infer_ms": round(status.infer_ms),
        "fps": f"{status.fps:.1f}".replace(".", ",") if status.fps else "",
        "provider": (status.provider or "").upper(),
    }
