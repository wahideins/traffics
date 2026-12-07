"""Data rekaman untuk panel admin dan pelayanan berkas dengan Range (tanpa Django; mudah diuji)."""
from datetime import datetime

from ..recording import get_recording_manager
from ..recording.writers import PLAYABLE_CODECS, find_ffmpeg
from .registry import list_cameras

PAGE = 40


def human_size(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024


def human_duration(seconds):
    s = int(seconds or 0)
    h, rest = divmod(s, 3600)
    m, sec = divmod(rest, 60)
    return f"{h}j {m:02d}m" if h else f"{m}m {sec:02d}d"


STATUS_LABEL = {"recording": "Merekam", "done": "Selesai", "interrupted": "Terputus", "error": "Galat"}


def overview(camera=None, limit=PAGE):
    manager = get_recording_manager()
    names = {c.id: c.name for c in list_cameras()}
    info = {
        "enabled": manager.enabled,
        "has_ffmpeg": find_ffmpeg() is not None,
        "rows": [], "count": 0, "total_size": "0 B", "error": "",
    }
    try:
        store = manager.store
        rows = store.list(camera=camera, limit=limit)
        info["count"] = store.count(camera)
        info["total_size"] = human_size(store.total_bytes())
    except Exception as exc:  # noqa: BLE001  (basis data rusak/tak bisa dibuka)
        info["error"] = "Basis data rekaman tidak bisa dibuka."
        return info
    for r in rows:
        started = datetime.fromtimestamp(r["started_at"])
        info["rows"].append({
            "id": r["id"], "camera": names.get(r["camera"], r["camera"]),
            "started": started.strftime("%d/%m/%Y %H:%M:%S"),
            "duration": human_duration(r["duration"]) if r["status"] != "recording" else "…",
            "size": human_size(r["size_bytes"]),
            "status": STATUS_LABEL.get(r["status"], r["status"]),
            "live": r["status"] == "recording",
            "playable": r["codec"] in PLAYABLE_CODECS,
            "resolution": f"{r['width']}×{r['height']}" if r["width"] else "",
        })
    return info


def parse_range(header, size):
    """Header Range 'bytes=a-b' -> (start, end) inklusif; None bila tak ada; ValueError bila tak sah."""
    if not header:
        return None
    if not header.startswith("bytes=") or "," in header:
        raise ValueError("Range tidak didukung")
    first, _, last = header[6:].strip().partition("-")
    try:
        if first == "":
            n = int(last)
            if n <= 0:
                raise ValueError
            start, end = max(size - n, 0), size - 1
        else:
            start = int(first)
            end = int(last) if last else size - 1
    except ValueError:
        raise ValueError("Range tidak sah") from None
    end = min(end, size - 1)
    if start > end or start >= size:
        raise ValueError("Range di luar berkas")
    return start, end


def iter_file(path, start, end, chunk=64 * 1024):
    with open(path, "rb") as fh:
        fh.seek(start)
        left = end - start + 1
        while left > 0:
            data = fh.read(min(chunk, left))
            if not data:
                break
            left -= len(data)
            yield data


TYPE_LABEL = {"speed": "Melebihi batas kecepatan", "wrong": "Melawan arah"}
VIOLATION_STATUS = {"pending": "Menyimpan klip…", "ready": "Siap", "failed": "Klip gagal"}


VERIFY_LABEL = {"unverified": "Belum diverifikasi", "confirmed": "Terverifikasi", "rejected": "Salah deteksi"}
VERIFY_FILTERS = ("unverified", "confirmed", "rejected")


def violation_row(r, names):
    return {
        "id": r["id"], "camera": names.get(r["camera"], r["camera"]), "camera_code": r["camera"],
        "when": datetime.fromtimestamp(r["t"]).strftime("%d/%m/%Y %H:%M:%S"),
        "type": TYPE_LABEL.get(r["type"], r["type"]), "kind": r["type"],
        "detail": r["detail"], "lane": r["lane"], "severity": r["severity"], "cls": r.get("cls") or "",
        "speed": round(r["speed"]) if r["speed"] is not None else "",
        "status": VIOLATION_STATUS.get(r["status"], r["status"]),
        "verification": r["verification"], "verify_label": VERIFY_LABEL.get(r["verification"], r["verification"]),
        "verified_at": datetime.fromtimestamp(r["verified_at"]).strftime("%d/%m/%Y %H:%M") if r["verified_at"] else "",
        "verified_by": r.get("verified_by") or "",
        "note": r["verified_note"],
        "ready": r["status"] == "ready" and bool(r["clip_path"]),
        "pending": r["status"] == "pending",
        "has_thumb": bool(r["thumb_path"]),
        "size": human_size(r["clip_bytes"]) if r["clip_bytes"] else "",
    }


def violations_overview(camera=None, type_=None, verification=None, limit=PAGE):
    manager = get_recording_manager()
    names = {c.id: c.name for c in list_cameras()}
    info = {"enabled": manager.clips_enabled, "rows": [], "count": 0, "total_size": "0 B", "error": "",
            "filter": "", "verify_counts": {"unverified": 0, "confirmed": 0, "rejected": 0}}
    try:
        vs = manager.violations
        if verification not in VERIFY_FILTERS:
            verification = None
        rows = vs.list(camera=camera, type_=type_, verification=verification, limit=limit)
        info["filter"] = verification or ""
        info["verify_counts"] = vs.counts_by_verification()
        info["count"] = vs.count()
        info["total_size"] = human_size(vs.total_bytes())
    except Exception:  # noqa: BLE001
        info["error"] = "Basis data pelanggaran tidak bisa dibuka."
        return info
    info["rows"] = [violation_row(r, names) for r in rows]
    return info


def video_type(path):
    return "video/webm" if str(path).lower().endswith(".webm") else "video/mp4"
