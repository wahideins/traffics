"""Membuka stream dengan OpenCV (backend FFmpeg)."""
import os

# Opsi FFmpeg dibaca OpenCV saat stream pertama dibuka, jadi harus diset sebelum itu.
# Pengguna boleh menimpanya dengan mengisi OPENCV_FFMPEG_CAPTURE_OPTIONS sendiri.
os.environ.setdefault(
    "OPENCV_FFMPEG_CAPTURE_OPTIONS",
    f"rtsp_transport;{os.environ.get('TRAFFICSENSE_RTSP_TRANSPORT', 'tcp').lower()}",
)


class CaptureUnavailable(RuntimeError):
    """OpenCV tidak ada: mencoba ulang tidak akan membantu."""


def import_cv2():
    try:
        import cv2
    except ImportError:
        raise CaptureUnavailable(
            "OpenCV belum terpasang di server. Jalankan: pip install opencv-python-headless"
        ) from None
    return cv2


def apply_source_limits(url, config):
    """Untuk URL ZoneMinder (nph-zms), minta server membatasi fps lewat parameter `maxfps`
    (hemat jaringan dan CPU). Parameter yang sudah ada di URL tidak ditimpa. URL lain tidak diubah."""
    fps = getattr(config, "source_fps", 0) or 0
    if fps <= 0 or "nph-zms" not in url.lower():
        return url
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    if any(k.lower() == "maxfps" for k, _ in query):
        return url
    query.append(("maxfps", f"{fps:g}"))
    return urlunsplit(parts._replace(query=urlencode(query, safe="/:")))


def open_capture(url, config):
    """Buka stream. Kembalikan cv2.VideoCapture (periksa .isOpened())."""
    cv2 = import_cv2()
    url = apply_source_limits(url, config)
    params = [
        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, int(config.open_timeout_ms),
        cv2.CAP_PROP_READ_TIMEOUT_MSEC, int(config.read_timeout_ms),
    ]
    return cv2.VideoCapture(url, cv2.CAP_FFMPEG, params)
