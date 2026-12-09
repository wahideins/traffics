"""Landing page: peta kamera dan gambar langsung tanpa deteksi."""
from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from ... import runtime
from ...services.landing import cameras as landing_cameras
from ...services.landing.limits import StreamLimiter
from ...streaming.mjpeg import CONTENT_TYPE, mjpeg_stream

FRAME_TIMEOUT = 6.0
_limiter = StreamLimiter(getattr(settings, "LANDING_MAX_STREAMS", 20))


@require_GET
@never_cache
def index(request):
    return render(request, "landing/index.html", {
        "tile_url": settings.LANDING_TILE_URL, "tile_attribution": settings.LANDING_TILE_ATTRIBUTION})


@require_GET
@never_cache
def camera_list(request):
    return JsonResponse({"cameras": landing_cameras.public_cameras()})


@require_GET
@never_cache
def stream(request, code):
    """Live view (MJPEG) tanpa deteksi untuk <img>. Dibatasi jumlah penonton bersamaan agar server tidak kewalahan."""
    camera = landing_cameras.public_camera(code)
    if camera is None:
        raise Http404("Kamera tidak ditemukan")
    if not _limiter.acquire():
        return HttpResponse("Terlalu banyak penonton. Coba lagi sebentar.", status=503, content_type="text/plain")
    try:
        reader = runtime.ensure_camera(camera)
    except Exception:
        _limiter.release()
        raise
    response = StreamingHttpResponse(_limiter.guard(mjpeg_stream(reader, clean=True)), content_type=CONTENT_TYPE)
    response["Cache-Control"] = "no-store"
    response["X-Accel-Buffering"] = "no"
    return response


@require_GET
@never_cache
def frame(request, code):
    """Satu frame JPEG polos (tanpa kotak, zona, atau label deteksi). Hanya kamera yang diberi lokasi."""
    camera = landing_cameras.public_camera(code)
    if camera is None:
        raise Http404("Kamera tidak ditemukan")
    jpeg = runtime.snapshot_jpeg(camera, clean=True, timeout=FRAME_TIMEOUT)
    if jpeg is None:
        return HttpResponse("Belum ada gambar", status=503, content_type="text/plain")
    response = HttpResponse(jpeg, content_type="image/jpeg")
    response["Cache-Control"] = "no-store"
    return response
