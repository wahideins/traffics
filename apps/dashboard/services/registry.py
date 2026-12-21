"""Registry kamera: semua kamera adalah kamera RTSP/stream yang ditambahkan di halaman Pengaturan."""
import os
import threading
from pathlib import Path

from .camera_store import CameraStore

_store = None
_lock = threading.Lock()


def configure(store):
    """Dipanggil sekali saat aplikasi siap (apps.py). `store`: objek penyimpanan (DbCameraStore),
    atau path berkas JSON (dipakai uji dan impor data lama)."""
    global _store
    with _lock:
        _store = store if hasattr(store, "list") else CameraStore(store)


def get_store():
    global _store
    with _lock:
        if _store is None:
            default = os.environ.get("TRAFFICSENSE_CAMERA_STORE") or Path.cwd() / "data" / "cameras.json"
            _store = CameraStore(default)
        return _store


def list_cameras():
    return get_store().list()


def find_camera(code):
    """Kamera dengan kode tersebut, atau None."""
    return get_store().get(code)


def get_camera(code):
    """Kamera sesuai kode; kode tak dikenal jatuh ke kamera pertama. None bila belum ada kamera sama sekali."""
    camera = find_camera(code) if code else None
    if camera is not None:
        return camera
    cameras = list_cameras()
    return cameras[0] if cameras else None


def get_live_camera(code):
    """Alias find_camera (semua kamera kini punya sumber stream nyata)."""
    return get_store().get(code)
