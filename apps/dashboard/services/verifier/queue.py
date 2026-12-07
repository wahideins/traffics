"""Filter dan halaman antrean verifikasi (murni Python)."""
PAGE_SIZE = 24
STATUSES = ("unverified", "confirmed", "rejected")
TYPES = ("speed", "wrong")


def parse_filters(get, camera_codes=()):
    """Ambil filter dari query string; nilai tak valid jatuh ke bawaan (antrean 'belum diverifikasi')."""
    status = get.get("status", "unverified")
    if status not in STATUSES and status != "all":
        status = "unverified"
    camera = get.get("camera", "")
    if camera and camera_codes and camera not in camera_codes:
        camera = ""
    type_ = get.get("type", "")
    if type_ not in TYPES:
        type_ = ""
    try:
        page = max(1, int(get.get("page", "1")))
    except (TypeError, ValueError):
        page = 1
    return {"status": status, "camera": camera, "type": type_, "page": page}


def paginate(total, page, size=PAGE_SIZE):
    pages = max(1, -(-total // size))
    page = min(max(1, page), pages)
    return {"page": page, "pages": pages, "offset": (page - 1) * size, "size": size,
            "has_prev": page > 1, "has_next": page < pages, "total": total}
