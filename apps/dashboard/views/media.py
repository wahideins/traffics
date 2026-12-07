"""Penyajian berkas klip/gambar pelanggaran (dipakai halaman admin dan verifikator)."""
from django.http import Http404, HttpResponse, StreamingHttpResponse

from ..recording import get_recording_manager
from ..services import recordings_view


def serve_violation_file(request, vid, field, content_type, name_suffix):
    vs = get_recording_manager().violations
    row = vs.get(vid)
    if row is None or not row.get(field):
        raise Http404("Berkas tidak ditemukan")
    store = get_recording_manager().store
    try:
        path = store.full_path(row[field])
        size = path.stat().st_size
    except (OSError, ValueError):
        raise Http404("Berkas tidak ada") from None
    try:
        span = recordings_view.parse_range(request.META.get("HTTP_RANGE", ""), size)
    except ValueError:
        resp = HttpResponse(status=416)
        resp["Content-Range"] = f"bytes */{size}"
        return resp
    start, end = span if span else (0, size - 1)
    resp = StreamingHttpResponse(recordings_view.iter_file(path, start, end), status=206 if span else 200,
                                 content_type=recordings_view.video_type(path) if content_type.startswith("video") else content_type)
    resp["Accept-Ranges"] = "bytes"
    resp["Content-Length"] = str(max(end - start + 1, 0))
    if span:
        resp["Content-Range"] = f"bytes {start}-{end}/{size}"
    if request.GET.get("download"):
        resp["Content-Disposition"] = f'attachment; filename="{path.name}"'
    resp["Cache-Control"] = "private, no-store"
    return resp
