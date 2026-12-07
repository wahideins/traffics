"""Data halaman verifikator (menyentuh penyimpanan pelanggaran)."""
from ...recording import get_recording_manager
from .. import recordings_view
from ..registry import list_cameras
from . import queue


def build(get):
    cameras = list_cameras()
    names = {c.id: c.name for c in cameras}
    f = queue.parse_filters(get, set(names))
    info = {"filters": f, "cameras": [{"code": c.id, "name": c.name} for c in cameras],
            "types": [{"code": k, "label": recordings_view.TYPE_LABEL[k]} for k in queue.TYPES],
            "statuses": [("unverified", "Belum diverifikasi"), ("confirmed", "Terverifikasi"),
                         ("rejected", "Salah deteksi"), ("all", "Semua")],
            "counts": {"unverified": 0, "confirmed": 0, "rejected": 0}, "rows": [], "error": "",
            "enabled": get_recording_manager().clips_enabled, "pager": queue.paginate(0, 1)}
    verification = None if f["status"] == "all" else f["status"]
    try:
        vs = get_recording_manager().violations
        total = vs.count(camera=f["camera"] or None, type_=f["type"] or None, verification=verification)
        pager = queue.paginate(total, f["page"])
        rows = vs.list(camera=f["camera"] or None, type_=f["type"] or None, verification=verification,
                       limit=pager["size"], offset=pager["offset"])
        info["counts"] = vs.counts_by_verification()
    except Exception:  # noqa: BLE001
        info["error"] = "Basis data pelanggaran tidak bisa dibuka."
        return info
    info["pager"] = pager
    info["rows"] = [r for r in (recordings_view.violation_row(x, names) for x in rows) if r["ready"]]
    f["page"] = pager["page"]
    return info
