"""Menyambungkan stream video dengan deteksi untuk kamera RTSP.

Satu tempat yang tahu cara menyalakan sebuah kamera: dipakai view, tambah/hapus
kamera, dan autostart saat server hidup.
"""
import logging

from .detection.manager import get_detection_manager, reset_detection_manager
from .services.registry import list_cameras
from .recording import get_recording_manager, reset_recording_manager
from .streaming import get_manager
from .streaming.manager import reset_manager

LOG = logging.getLogger(__name__)


def ensure_camera(camera):
    """Pastikan pembaca stream (dan deteksi bila aktif) berjalan. Kembalikan RtspReader."""
    pipeline = get_detection_manager().ensure(camera)
    recording = get_recording_manager()
    recorder = recording.recorder(camera.id) if camera.source == "rtsp" else None
    clip = recording.clip_recorder(camera.id) if (pipeline is not None and camera.source == "rtsp") else None
    if pipeline is not None:
        pipeline.analyzer.on_violation = clip.trigger if clip else None
    keep_alive = (pipeline is not None and pipeline.active) or recorder is not None
    return get_manager().ensure(
        camera.id,
        camera.source_url,
        on_frame=_fan_out(pipeline.submit if pipeline else None, recorder.submit if recorder else None, clip.submit if clip else None),
        annotate=pipeline.annotate if pipeline else None,
        keep_alive=keep_alive,
    )


def _fan_out(*callbacks):
    callbacks = [cb for cb in callbacks if cb is not None]
    if not callbacks:
        return None
    if len(callbacks) == 1:
        return callbacks[0]

    def call(frame):
        for cb in callbacks:
            cb(frame)

    return call


def snapshot_jpeg(camera, *, clean=False, timeout=10.0):
    """Satu frame JPEG kamera; menyalakan pembaca bila belum jalan dan menunggu frame pertama.

    `clean=True`: tanpa kotak/zona (untuk halaman kalibrasi). None bila tak ada frame dalam `timeout`.
    """
    reader = ensure_camera(camera)
    with reader.viewer():  # tahan agar tidak dihentikan reaper selagi menunggu
        if not reader.wait_for_first_frame(timeout):
            return None
        return reader.latest_clean_jpeg() if clean else reader.latest_jpeg()


def stop_camera(code, *, delete_state=False):
    get_manager().stop(code)
    get_recording_manager().stop(code)
    get_detection_manager().remove(code, delete_state=delete_state)


def start_all():
    """Nyalakan semua kamera RTSP yang tersimpan bila deteksi/perekaman aktif (agar penghitungan 24 jam tak bergantung penonton)."""
    try:
        detection = get_detection_manager()
        if not ((detection.enabled and detection.config.autostart) or get_recording_manager().enabled):
            return []
        cameras = list_cameras()
    except Exception:  # noqa: BLE001
        LOG.exception("Kamera tidak bisa dimulai: basis data belum siap? (jalankan: python manage.py migrate)")
        return []
    started = []
    for camera in cameras:
        if camera.source == "rtsp":
            try:
                ensure_camera(camera)
                started.append(camera.id)
            except Exception:  # noqa: BLE001
                LOG.exception("Kamera %s gagal dimulai", camera.id)
    return started


def restart_all():
    """Hentikan semua pembaca dan pipeline, lalu nyalakan lagi dengan pengaturan terbaru.

    Hitungan harian tetap aman: pipeline menyimpan keadaannya saat berhenti dan memulihkannya saat mulai.
    """
    reset_detection_manager()
    reset_manager()
    reset_recording_manager()
    return start_all()
