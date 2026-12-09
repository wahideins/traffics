"""Penyimpanan kamera tambahan di basis data (menggantikan berkas JSON camera_store.py).

Antarmuka sama dengan CameraStore: list/get/add/update_calibration/delete.
URL berisi kredensial kamera dalam teks biasa: batasi akses ke basis data dan cadangannya.
"""
import threading
import time
from datetime import datetime, timezone

from .camera_store import _SHORT_MAX, LiveCamera, _next_code
from .dbutil import db_op

CACHE_SECONDS = 1.5  # list_cameras() dipanggil di tiap permintaan; jangan menembak MySQL terus-menerus


def _to_live(row):
    return LiveCamera(
        id=row.code, name=row.name, short=row.short, source_url=row.source_url,
        speed_limit=row.speed_limit, dir_a=row.dir_a, dir_b=row.dir_b,
        created_at=row.created_at, calibration=dict(row.calibration or {}),
        lat=row.lat, lng=row.lng,
    )


class DbCameraStore:
    def __init__(self):
        self._lock = threading.RLock()
        self._cache, self._cache_at = None, 0.0

    def _invalidate(self):
        self._cache = None

    @db_op
    def _fetch(self):
        from ..models import Camera

        return [_to_live(r) for r in Camera.objects.all()]

    def list(self):
        with self._lock:
            now = time.monotonic()
            if self._cache is None or now - self._cache_at > CACHE_SECONDS:
                self._cache, self._cache_at = self._fetch(), now
            return list(self._cache)

    def get(self, code):
        for camera in self.list():
            if camera.id == code:
                return camera
        return None

    @db_op
    def add(self, *, name, source_url, dir_a, dir_b, speed_limit, reserved_codes=()):
        from django.db import transaction

        from ..models import Camera

        with self._lock, transaction.atomic():
            existing = list(Camera.objects.select_for_update().values_list("code", flat=True))
            code = _next_code(existing + list(reserved_codes))
            row = Camera.objects.create(
                code=code, name=name,
                short=name if len(name) <= _SHORT_MAX else name[: _SHORT_MAX - 1] + "…",
                source_url=source_url, speed_limit=speed_limit, dir_a=dir_a, dir_b=dir_b,
                created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            )
            self._invalidate()
            return _to_live(row)

    @db_op
    def update_calibration(self, code, calibration):
        from ..models import Camera

        with self._lock:
            updated = Camera.objects.filter(code=code).update(calibration=dict(calibration))
            self._invalidate()
            if not updated:
                return None
            return _to_live(Camera.objects.get(code=code))

    @db_op
    def update_location(self, code, lat, lng):
        from ..models import Camera

        with self._lock:
            updated = Camera.objects.filter(code=code).update(lat=lat, lng=lng)
            self._invalidate()
            if not updated:
                return None
            return _to_live(Camera.objects.get(code=code))

    @db_op
    def delete(self, code):
        from ..models import Camera

        with self._lock:
            deleted, _ = Camera.objects.filter(code=code).delete()
            self._invalidate()
            return deleted > 0
