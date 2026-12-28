"""Pengaturan streaming. Dapat diubah lewat variabel lingkungan TRAFFICSENSE_*."""
import os
from dataclasses import dataclass


def _env_number(name, default, cast):
    try:
        return cast(os.environ[name])
    except (KeyError, ValueError):
        return default


@dataclass(frozen=True)
class StreamConfig:
    transport: str = "tcp"  # tcp lebih andal daripada udp pada jaringan yang kehilangan paket
    max_width: int = 1280  # frame lebih lebar diperkecil sebelum dikirim ke browser
    max_height: int = 0  # 0 = tanpa batas tinggi
    min_width: int = 0  # 0 = mati; frame lebih sempit diperbesar agar tayangan tidak terlalu kecil
    min_source_width: int = 0  # 0 = mati; peringatan bila kamera mengirim lebih sempit dari ini
    read_fps: float = 0.0  # 0 = semua frame diproses; selain itu frame lebih rapat dibuang sebelum deteksi/rekaman/tayangan
    source_fps: float = 0.0  # 0 = mati; membatasi fps di sisi sumber untuk URL ZoneMinder (nph-zms)
    jpeg_quality: int = 80
    max_fps: float = 15.0  # batas kirim ke browser (pembacaan tetap penuh)
    open_timeout_ms: int = 8000
    read_timeout_ms: int = 8000
    retry_min: float = 2.0  # jeda awal sebelum mencoba sambung ulang (detik)
    retry_max: float = 30.0
    idle_stop_seconds: float = 20.0  # hentikan pembaca bila tak ada penonton selama ini
    placeholder_interval: float = 2.0  # kirim gambar "menghubungkan" tiap sekian detik


def load_config():
    return StreamConfig(
        transport=os.environ.get("TRAFFICSENSE_RTSP_TRANSPORT", "tcp").lower(),
        max_width=_env_number("TRAFFICSENSE_STREAM_MAX_WIDTH", 1280, int),
        max_height=_env_number("TRAFFICSENSE_STREAM_MAX_HEIGHT", 0, int),
        min_width=_env_number("TRAFFICSENSE_STREAM_MIN_WIDTH", 0, int),
        min_source_width=_env_number("TRAFFICSENSE_STREAM_MIN_SOURCE_WIDTH", 0, int),
        read_fps=_env_number("TRAFFICSENSE_STREAM_READ_FPS", 0.0, float),
        source_fps=_env_number("TRAFFICSENSE_STREAM_SOURCE_FPS", 0.0, float),
        open_timeout_ms=_env_number("TRAFFICSENSE_STREAM_OPEN_TIMEOUT_MS", 8000, int),
        read_timeout_ms=_env_number("TRAFFICSENSE_STREAM_READ_TIMEOUT_MS", 8000, int),
        retry_min=_env_number("TRAFFICSENSE_STREAM_RETRY_MIN", 2.0, float),
        retry_max=_env_number("TRAFFICSENSE_STREAM_RETRY_MAX", 30.0, float),
        idle_stop_seconds=_env_number("TRAFFICSENSE_STREAM_IDLE_STOP", 20.0, float),
        jpeg_quality=_env_number("TRAFFICSENSE_STREAM_JPEG_QUALITY", 80, int),
        max_fps=_env_number("TRAFFICSENSE_STREAM_MAX_FPS", 15.0, float),
    )
