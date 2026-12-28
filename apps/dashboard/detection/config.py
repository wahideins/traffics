"""Pengaturan deteksi. Dapat diubah lewat variabel lingkungan TRAFFICSENSE_*."""
import os
from dataclasses import dataclass
from pathlib import Path


def _env(name, default, cast):
    try:
        return cast(os.environ[name])
    except (KeyError, ValueError):
        return default


@dataclass(frozen=True)
class DetectionConfig:
    model_path: str = ""  # berkas ONNX YOLO (v8/v11/v10); kosong = deteksi nonaktif
    conf: float = 0.35  # skor minimum
    nms_iou: float = 0.5
    imgsz: int = 640  # dipakai bila model berukuran masukan dinamis
    detect_fps: float = 5.0  # batas frekuensi inferensi per kamera
    low_conf: float = 0.1  # skor minimum deteksi yang dipakai ByteTrack untuk mempertahankan track
    track_max_age: float = 1.5  # detik; objek hilang selama ini dibuang
    track_min_hits: int = 2  # jumlah deteksi sebelum objek dihitung
    full_occupancy: float = 0.30  # luas kendaraan / luas area saat dianggap 100% padat
    mask_overlay: int = 1  # 1 = gambar kontur mask di video bila model segmentasi
    mask_area: int = 0  # 1 = kepadatan dihitung dari luas mask (bukan luas kotak) bila model segmentasi
    provider: str = "auto"  # auto | cpu | gpu (OpenVINO) | cuda | dml
    backend: str = "onnxruntime"  # onnxruntime | openvino | auto (openvino bila terpasang); model .xml selalu OpenVINO
    state_dir: str = ""  # folder simpan hitungan harian; kosong = tidak disimpan
    autostart: bool = True  # jalankan kamera berdeteksi sejak server hidup


def load_config(base_dir=None) -> DetectionConfig:
    base = Path(base_dir) if base_dir else Path.cwd()
    return DetectionConfig(
        model_path=os.environ.get("TRAFFICSENSE_MODEL", ""),
        full_occupancy=_env("TRAFFICSENSE_FULL_OCCUPANCY", 0.45, float),
        provider=os.environ.get("TRAFFICSENSE_PROVIDER", "auto").lower(),
        backend=os.environ.get("TRAFFICSENSE_BACKEND", "onnxruntime").lower(),
        mask_overlay=_env("TRAFFICSENSE_MASK_OVERLAY", 1, int),
        mask_area=_env("TRAFFICSENSE_MASK_AREA", 0, int),
        conf=_env("TRAFFICSENSE_DETECT_CONF", 0.35, float),
        low_conf=_env("TRAFFICSENSE_TRACK_LOW_CONF", 0.1, float),
        nms_iou=_env("TRAFFICSENSE_DETECT_NMS_IOU", 0.5, float),
        imgsz=_env("TRAFFICSENSE_DETECT_IMGSZ", 640, int),
        detect_fps=_env("TRAFFICSENSE_DETECT_FPS", 5.0, float),
        state_dir=os.environ.get("TRAFFICSENSE_STATE_DIR", str(base / "data" / "analytics")),
        autostart=os.environ.get("TRAFFICSENSE_AUTOSTART", "1") != "0",
    )
