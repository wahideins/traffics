"""Klip pelanggaran untuk pengguna yang sudah masuk (hanya baca; verifikasi tetap di halaman Verifikator)."""
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from . import media


@require_GET
def clip(request, vid):
    return media.serve_violation_file(request, vid, "clip_path", "video/mp4", ".mp4")


@require_GET
@never_cache
def thumb(request, vid):
    return media.serve_violation_file(request, vid, "thumb_path", "image/jpeg", ".jpg")
