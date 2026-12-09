"""Data kamera untuk halaman publik. Hanya kode, nama, dan lokasi: URL stream dan kredensial tidak pernah keluar."""
from ..registry import get_live_camera, get_store


def public_cameras():
    return [
        {"code": c.id, "name": c.name, "lat": c.lat, "lng": c.lng}
        for c in get_store().list()
        if c.lat is not None and c.lng is not None
    ]


def public_camera(code):
    """Kamera yang boleh dilihat publik (sudah diberi lokasi), atau None."""
    camera = get_live_camera(code)
    if camera is None or camera.lat is None or camera.lng is None:
        return None
    return camera
