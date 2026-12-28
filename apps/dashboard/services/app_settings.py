"""Pengaturan yang bisa diubah dari panel admin, disimpan di data/settings.json.

Urutan prioritas nilai: pengaturan tersimpan  >  variabel lingkungan  >  bawaan kode.
Skema di bawah satu-satunya sumber untuk validasi dan untuk membentuk formulir admin.
Tanpa Django; mudah diuji.
"""
import json
import os
import tempfile
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Optional

from ..detection.model_tools import is_model_file
from ..detection.config import DetectionConfig, load_config as load_detection_env
from .dbutil import db_op
from ..recording.config import RecordingConfig, load_config as load_recording_env
from ..streaming.config import StreamConfig, load_config as load_stream_env

SETTINGS_VERSION = 1


@dataclass(frozen=True)
class Field:
    key: str
    target: str  # "detection" | "stream"
    group: str
    label: str
    kind: str  # "float" | "int" | "choice"
    help: str = ""
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    choices: tuple = ()  # untuk kind == "choice": ((nilai, label), ...)
    unit: str = ""
    scale: float = 1.0  # tampilan = nilai * scale (mis. 0,30 -> 30 %)
    env: str = ""


GROUPS = {
    "detection": ("Deteksi", "Model dan ambang yang menentukan apa yang dianggap kendaraan."),
    "tracking": ("Pelacakan dan kepadatan", "Seberapa cepat kendaraan dikenali dan bagaimana kepadatan dihitung."),
    "recording": ("Pengaturan rekaman", "Video disimpan selama kamera menyala, per berkas, dan dicatat di basis data SQLite. Perubahan memulai ulang semua kamera."),
    "clips": ("Klip pelanggaran", "Potongan video (sebelum dan sesudah kejadian) disimpan tiap ada pelanggaran kecepatan atau lawan arah, dan dicatat di basis data. Perubahan memulai ulang semua kamera."),
    "stream": ("Aliran video", "Pembacaan RTSP dan tayangan ke browser. Perubahan memulai ulang semua kamera."),
}

FIELDS = (
    Field("model", "detection", "detection", "Model aktif", "choice",
          "Berkas .onnx atau OpenVINO (.xml + .bin) di folder model. Kosong memakai TRAFFICSENSE_MODEL.", env="TRAFFICSENSE_MODEL"),
    Field("backend", "detection", "detection", "Mesin inferensi", "choice",
          "ONNX Runtime memakai berkas .onnx. OpenVINO biasanya lebih cepat di CPU/GPU Intel dan wajib untuk model .xml (termasuk INT8). Butuh pip install openvino.",
          choices=(("onnxruntime", "ONNX Runtime"), ("openvino", "OpenVINO"), ("auto", "Otomatis (OpenVINO bila terpasang)")),
          env="TRAFFICSENSE_BACKEND"),
    Field("provider", "detection", "detection", "Perangkat inferensi", "choice",
          "Auto memilih sendiri. CPU selalu ada. GPU Intel hanya untuk OpenVINO. CUDA dan DirectML hanya untuk ONNX Runtime. Perangkat yang tidak tersedia diganti CPU.",
          choices=(("auto", "Otomatis"), ("cpu", "CPU"), ("gpu", "GPU Intel (OpenVINO)"), ("cuda", "GPU NVIDIA (CUDA)"), ("dml", "GPU DirectML (Windows)")),
          env="TRAFFICSENSE_PROVIDER"),
    Field("mask_overlay", "detection", "detection", "Gambar mask segmentasi", "choice",
          "Hanya untuk model -seg (YOLOv8/v11-seg): kendaraan diwarnai mengikuti bentuknya, bukan sekadar kotak.",
          choices=((1, "Ya"), (0, "Tidak")), env="TRAFFICSENSE_MASK_OVERLAY"),
    Field("mask_area", "detection", "tracking", "Kepadatan dari luas mask", "choice",
          "Hanya untuk model -seg: kepadatan dihitung dari luas bentuk kendaraan, bukan luas kotak. Luas mask sekitar 60-70% luas kotak, jadi \"Luas kendaraan saat dianggap penuh\" perlu diturunkan setara.",
          choices=((0, "Tidak (luas kotak)"), (1, "Ya (luas mask)")), env="TRAFFICSENSE_MASK_AREA"),
    Field("imgsz", "detection", "detection", "Ukuran masukan model", "choice",
          "Dipakai bila model berukuran dinamis. Lebih besar = kendaraan kecil lebih terdeteksi, tetapi lebih lambat.",
          choices=tuple((n, f"{n} px") for n in (320, 416, 480, 640, 800, 960, 1280)), env="TRAFFICSENSE_DETECT_IMGSZ"),
    Field("conf", "detection", "detection", "Ambang skor", "float",
          "Naikkan untuk mengurangi deteksi palsu; turunkan bila kendaraan banyak terlewat.",
          minimum=0.05, maximum=0.95, env="TRAFFICSENSE_DETECT_CONF"),
    Field("nms_iou", "detection", "detection", "Ambang tumpang tindih (NMS)", "float",
          "Kotak yang tumpang tindih melebihi nilai ini dianggap objek yang sama.",
          minimum=0.1, maximum=0.9, env="TRAFFICSENSE_DETECT_NMS_IOU"),
    Field("detect_fps", "detection", "detection", "Frekuensi deteksi", "float",
          "Maksimum inferensi per detik tiap kamera. Turunkan bila CPU/GPU kewalahan.",
          minimum=0.5, maximum=30.0, unit="fps", env="TRAFFICSENSE_DETECT_FPS"),
    Field("low_conf", "detection", "tracking", "Ambang skor rendah (ByteTrack)", "float",
          "Deteksi berskor antara nilai ini dan Ambang skor hanya dipakai untuk mempertahankan kendaraan yang sudah dilacak. Turunkan bila ID sering putus.",
          minimum=0.02, maximum=0.5, env="TRAFFICSENSE_TRACK_LOW_CONF"),
    Field("track_min_hits", "detection", "tracking", "Deteksi minimum sebelum dihitung", "int",
          "Lebih kecil = kendaraan cepat tercatat tetapi lebih rentan deteksi palsu.",
          minimum=1, maximum=10, unit="kali"),
    Field("track_max_age", "detection", "tracking", "Lama objek ditahan saat hilang", "float",
          "Kendaraan yang tak terdeteksi selama ini dibuang dari pelacakan.",
          minimum=0.3, maximum=10.0, unit="detik"),
    Field("full_occupancy", "detection", "tracking", "Luas kendaraan saat dianggap penuh", "float",
          "Luas semua kotak kendaraan terhadap luas area deteksi pada kepadatan 100%. Status Macet kini ditentukan oleh gerak kendaraan; angka ini hanya memengaruhi persen kepadatan.",
          minimum=0.05, maximum=1.0, unit="%", scale=100.0, env="TRAFFICSENSE_FULL_OCCUPANCY"),
    Field("transport", "stream", "stream", "Transport RTSP", "choice",
          "TCP lebih andal; UDP lebih ringan tetapi bisa merusak gambar bila jaringan buruk.",
          choices=(("tcp", "TCP"), ("udp", "UDP")), env="TRAFFICSENSE_RTSP_TRANSPORT"),
    Field("max_width", "stream", "stream", "Lebar maksimum tayangan", "int",
          "Frame yang lebih lebar diperkecil sebelum dikirim ke browser. Tidak memengaruhi deteksi.",
          minimum=320, maximum=3840, unit="px", env="TRAFFICSENSE_STREAM_MAX_WIDTH"),
    Field("max_height", "stream", "stream", "Tinggi maksimum tayangan", "int",
          "Batas tinggi tayangan ke browser, rasio gambar tetap. 0 = tanpa batas tinggi.",
          minimum=0, maximum=2160, unit="px", env="TRAFFICSENSE_STREAM_MAX_HEIGHT"),
    Field("min_width", "stream", "stream", "Lebar minimum tayangan", "int",
          "Frame yang lebih sempit diperbesar sampai lebar ini agar tidak terlalu kecil di layar besar (tidak menambah detail). 0 = mati. Batas maksimum menang bila bertentangan.",
          minimum=0, maximum=3840, unit="px", env="TRAFFICSENSE_STREAM_MIN_WIDTH"),
    Field("jpeg_quality", "stream", "stream", "Kualitas JPEG", "int",
          "Lebih tinggi = lebih tajam, tetapi memakai lebih banyak bandwidth.",
          minimum=30, maximum=95, env="TRAFFICSENSE_STREAM_JPEG_QUALITY"),
    Field("max_fps", "stream", "stream", "Batas fps tayangan", "float",
          "Batas kirim ke browser. Pembacaan dari kamera tetap penuh.",
          minimum=1.0, maximum=30.0, unit="fps", env="TRAFFICSENSE_STREAM_MAX_FPS"),
    Field("read_fps", "stream", "stream", "Batas fps pemrosesan", "float",
          "Frame yang lebih rapat dari batas ini dibuang sebelum deteksi, rekaman, dan tayangan. Berguna untuk kamera 25-30 fps di komputer lemah. 0 = semua frame. Kecepatan kendaraan memakai waktu nyata, jadi tetap akurat; isi 8 fps atau lebih agar pelacakan tidak putus.",
          minimum=0.0, maximum=60.0, unit="fps", env="TRAFFICSENSE_STREAM_READ_FPS"),
    Field("source_fps", "stream", "stream", "Batas fps di sumber (ZoneMinder)", "float",
          "Untuk URL nph-zms, server diminta mengirim paling banyak sekian fps (parameter maxfps) sehingga jaringan dan CPU lebih ringan. 0 = mati. Tidak berlaku untuk RTSP dan M3U8.",
          minimum=0.0, maximum=60.0, unit="fps", env="TRAFFICSENSE_STREAM_SOURCE_FPS"),
    Field("min_source_width", "stream", "stream", "Resolusi minimum kamera (peringatan)", "int",
          "Bila kamera mengirim gambar lebih sempit dari ini, dashboard menampilkan peringatan (tidak menolak stream). Mis. 1280 untuk memastikan memakai stream utama. 0 = mati.",
          minimum=0, maximum=3840, unit="px", env="TRAFFICSENSE_STREAM_MIN_SOURCE_WIDTH"),
    Field("open_timeout_ms", "stream", "stream", "Batas waktu menyambung", "float",
          "Menunggu kamera menjawab sebelum dianggap gagal.", minimum=1000.0, maximum=60000.0, unit="detik", scale=0.001,
          env="TRAFFICSENSE_STREAM_OPEN_TIMEOUT_MS"),
    Field("read_timeout_ms", "stream", "stream", "Batas waktu membaca frame", "float",
          "Bila tak ada frame selama ini, koneksi dianggap putus lalu disambung ulang.", minimum=1000.0, maximum=60000.0, unit="detik", scale=0.001,
          env="TRAFFICSENSE_STREAM_READ_TIMEOUT_MS"),
    Field("retry_min", "stream", "stream", "Jeda awal sambung ulang", "float",
          "Jeda sebelum percobaan pertama setelah putus.", minimum=0.5, maximum=60.0, unit="detik", env="TRAFFICSENSE_STREAM_RETRY_MIN"),
    Field("retry_max", "stream", "stream", "Jeda terlama sambung ulang", "float",
          "Jeda bertambah dua kali lipat tiap gagal sampai batas ini.", minimum=2.0, maximum=600.0, unit="detik", env="TRAFFICSENSE_STREAM_RETRY_MAX"),
    Field("idle_stop_seconds", "stream", "stream", "Hentikan pembaca bila tak ditonton", "float",
          "Pembaca kamera yang tak punya penonton dan tak dipakai deteksi dihentikan setelah selama ini untuk menghemat CPU.", minimum=5.0, maximum=3600.0, unit="detik",
          env="TRAFFICSENSE_STREAM_IDLE_STOP"),
)
FIELDS += (
    Field("record", "recording", "recording", "Perekaman", "choice",
          "Rekam video selama kamera menyala. Tanpa ffmpeg, rekaman memakai WebM (VP8) dari OpenCV yang tetap bisa diputar di browser.",
          choices=((1, "Nyala"), (0, "Mati")), env="TRAFFICSENSE_RECORD"),
    Field("record_fps", "recording", "recording", "Frame per detik rekaman", "float",
          "Lebih kecil = berkas lebih kecil dan CPU lebih ringan. Tidak memengaruhi deteksi.",
          minimum=1.0, maximum=30.0, unit="fps", env="TRAFFICSENSE_RECORD_FPS"),
    Field("record_segment_minutes", "recording", "recording", "Panjang tiap berkas", "int",
          "Rekaman dipotong menjadi berkas sepanjang ini.", minimum=1, maximum=60, unit="menit",
          env="TRAFFICSENSE_RECORD_SEGMENT_MINUTES"),
    Field("record_max_width", "recording", "recording", "Lebar maksimum rekaman", "int",
          "Frame yang lebih lebar diperkecil sebelum disimpan.", minimum=320, maximum=3840, unit="px",
          env="TRAFFICSENSE_RECORD_MAX_WIDTH"),
    Field("record_max_gb", "recording", "recording", "Batas penyimpanan", "float",
          "Bila total rekaman melebihi batas ini, berkas tertua dihapus otomatis. 0 = tanpa batas.",
          minimum=0.0, maximum=100000.0, unit="GB", env="TRAFFICSENSE_RECORD_MAX_GB"),
)
FIELDS += (
    Field("clip", "recording", "clips", "Klip pelanggaran", "choice",
          "Simpan klip saat ada pelanggaran. Berjalan sendiri, tidak bergantung pada perekaman terus-menerus. Butuh deteksi aktif.",
          choices=((1, "Nyala"), (0, "Mati")), env="TRAFFICSENSE_CLIP"),
    Field("clip_pre_seconds", "recording", "clips", "Durasi sebelum kejadian", "float",
          "Bagian video sebelum pelanggaran yang ikut disimpan.", minimum=0.0, maximum=30.0, unit="detik", env="TRAFFICSENSE_CLIP_PRE"),
    Field("clip_post_seconds", "recording", "clips", "Durasi sesudah kejadian", "float",
          "Bagian video sesudah pelanggaran yang ikut disimpan.", minimum=1.0, maximum=30.0, unit="detik", env="TRAFFICSENSE_CLIP_POST"),
    Field("clip_max_gb", "recording", "clips", "Batas penyimpanan klip", "float",
          "Bila total klip melebihi batas ini, klip tertua dihapus otomatis. 0 = tanpa batas.",
          minimum=0.0, maximum=100000.0, unit="GB", env="TRAFFICSENSE_CLIP_MAX_GB"),
)
BY_KEY = {f.key: f for f in FIELDS}


def _atomic_write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class SettingsStore:
    def __init__(self, path, models_dir):
        self.path = Path(path) if path is not None else None
        self.models_dir = Path(models_dir)
        self._lock = threading.RLock()

    def overrides(self):
        with self._lock:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                values = data["values"]
                if data.get("version") != SETTINGS_VERSION or not isinstance(values, dict):
                    return {}
            except (OSError, ValueError, KeyError, TypeError):
                return {}
            return self._clean_stored(values)

    @staticmethod
    def _clean_stored(values):
        """Buang nilai tersimpan yang tak lagi sah (berkas diedit tangan/skema berubah). Satuan internal."""
        clean = {}
        for key, value in values.items():
            field = BY_KEY.get(key)
            if field is None:
                continue
            if field.kind == "choice":
                if key == "model" and isinstance(value, str) and value:
                    clean[key] = value
                elif key != "model" and value in [v for v, _ in field.choices]:
                    clean[key] = value
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                if field.minimum - 1e-9 <= value <= field.maximum + 1e-9:
                    clean[key] = int(value) if field.kind == "int" else float(value)
        return clean

    def save(self, values):
        """Simpan nilai yang sudah divalidasi (menggantikan seluruh set override)."""
        with self._lock:
            payload = {"version": SETTINGS_VERSION, "values": values}
            _atomic_write(self.path, json.dumps(payload, indent=2, ensure_ascii=False))

    def reset(self):
        with self._lock:
            try:
                self.path.unlink()
            except OSError:
                pass

    def model_names(self):
        try:
            return sorted(p.name for p in self.models_dir.iterdir() if p.is_file() and is_model_file(p))
        except OSError:
            return []

    # --- validasi ---------------------------------------------------------
    def validate(self, raw, *, partial=False, check_model=True):
        """Ubah isian formulir (string) menjadi nilai bertipe. Kembalikan (nilai, galat).

        Kolom kosong berarti "pakai nilai bawaan" dan tidak disimpan.
        Nilai tampilan (mis. persen) dikembalikan ke satuan internal.
        """
        values, errors = {}, {}
        for key, field in BY_KEY.items():
            if key not in raw:
                continue
            text = str(raw[key]).strip().replace(",", ".") if field.kind != "choice" else str(raw[key]).strip()
            if text == "":
                continue
            try:
                if field.kind == "choice":
                    if key == "model":
                        if check_model and text not in self.model_names():
                            raise ValueError("Model tidak ditemukan di folder model.")
                        values[key] = text
                        continue
                    allowed = {str(v): v for v, _ in field.choices}
                    if text not in allowed:
                        raise ValueError("Pilihan tidak valid.")
                    values[key] = allowed[text]
                    continue
                number = float(text) / field.scale
                if field.kind == "int" and abs(number - round(number)) > 1e-9:
                    raise ValueError("Isi dengan bilangan bulat.")
                if field.minimum is not None and not (field.minimum - 1e-9 <= number <= field.maximum + 1e-9):
                    lo, hi = field.minimum * field.scale, field.maximum * field.scale
                    raise ValueError(f"Harus antara {lo:g} dan {hi:g}{(' ' + field.unit) if field.unit else ''}.")
                values[key] = int(round(number)) if field.kind == "int" else round(number, 6)
            except ValueError as exc:
                errors[key] = str(exc) if any(w in str(exc) for w in ("antara", "Pilihan", "Model", "bulat")) else "Isi dengan angka."
        self._check_pairs(values, errors)
        return values, errors

    def _check_pairs(self, values, errors):
        """Pasangan nilai yang harus konsisten (mis. minimum tak boleh melebihi maksimum)."""
        stream = {k: v for k, v in values.items() if k in BY_KEY and BY_KEY[k].target == "stream"}
        if not stream:
            return
        eff = replace(self.stream_config(), **stream)
        if "min_width" in stream and eff.min_width and eff.min_width > eff.max_width:
            errors["min_width"] = f"Tidak boleh melebihi lebar maksimum ({eff.max_width} px)."
        if "max_width" in stream and eff.min_width > eff.max_width and "min_width" not in errors:
            errors["max_width"] = f"Tidak boleh di bawah lebar minimum ({eff.min_width} px)."
        if ("retry_min" in stream or "retry_max" in stream) and eff.retry_min > eff.retry_max:
            errors["retry_min" if "retry_min" in stream else "retry_max"] = "Jeda awal tidak boleh lebih besar dari jeda terlama."

    # --- konfigurasi efektif ---------------------------------------------
    def detection_config(self) -> DetectionConfig:
        config = load_detection_env()
        over = self.overrides()
        changes = {k: v for k, v in over.items() if k in DetectionConfig.__dataclass_fields__ and k != "model"}
        if over.get("model") and over["model"] in self.model_names():
            changes["model_path"] = str(self.models_dir / over["model"])
        return replace(config, **changes)

    def stream_config(self) -> StreamConfig:
        config = load_stream_env()
        over = self.overrides()
        return replace(config, **{k: v for k, v in over.items() if BY_KEY[k].target == "stream"})

    def recording_config(self) -> RecordingConfig:
        config = load_recording_env()
        over = self.overrides()
        return replace(config, **{k: v for k, v in over.items() if BY_KEY[k].target == "recording"})

    # --- tampilan formulir -----------------------------------------------
    def describe(self):
        """Daftar bidang untuk formulir: nilai efektif, sumber nilai, dan pilihan."""
        over = self.overrides()
        det, stream, rec = self.detection_config(), self.stream_config(), self.recording_config()
        sections = []
        for gid, (title, intro) in GROUPS.items():
            items = []
            for f in (f for f in FIELDS if f.group == gid):
                if f.key == "model":
                    current = over.get("model", "")
                    choices = [("", "(ikuti TRAFFICSENSE_MODEL)")] + [(n, n) for n in self.model_names()]
                    effective = Path(det.model_path).name if det.model_path else ""
                else:
                    cfg = {"detection": det, "stream": stream, "recording": rec}[f.target]
                    effective = getattr(cfg, f.key)
                    current = over.get(f.key, "")
                    choices = f.choices
                shown = effective * f.scale if f.kind in ("float", "int") and effective != "" else effective
                if f.key in over:
                    source = "disimpan"
                elif f.env and os.environ.get(f.env):
                    source = "lingkungan"
                else:
                    source = "bawaan"
                items.append({
                    "key": f.key, "label": f.label, "kind": f.kind, "help": f.help, "unit": f.unit,
                    "choices": [{"value": v, "label": l, "selected": str(v) == str(effective if f.key != "model" else current)} for v, l in choices],
                    "value": f"{shown:g}".replace(".", ",") if isinstance(shown, (int, float)) else shown,
                    "source": source,
                    "min": f.minimum * f.scale if f.minimum is not None else "",
                    "max": f.maximum * f.scale if f.maximum is not None else "",
                })
            sections.append({"id": gid, "title": title, "intro": intro, "fields": items})
        return sections


class DbSettingsStore(SettingsStore):
    """Pengaturan di basis data (baris AppConfig 'overrides'), menggantikan data/settings.json."""

    KEY = "overrides"

    def __init__(self, models_dir):
        super().__init__(None, models_dir)

    @db_op
    def overrides(self):
        from ..models import AppConfig

        with self._lock:
            row = AppConfig.objects.filter(key=self.KEY).first()
            data = row.value if row else None
            try:
                values = data["values"]
                if data.get("version") != SETTINGS_VERSION or not isinstance(values, dict):
                    return {}
            except (KeyError, TypeError, AttributeError):
                return {}
            return self._clean_stored(values)

    @db_op
    def save(self, values):
        from ..models import AppConfig

        with self._lock:
            AppConfig.objects.update_or_create(
                key=self.KEY, defaults={"value": {"version": SETTINGS_VERSION, "values": values}})

    @db_op
    def reset(self):
        from ..models import AppConfig

        with self._lock:
            AppConfig.objects.filter(key=self.KEY).delete()


_store: Optional[SettingsStore] = None


def configure(path_or_store, models_dir=None):
    """configure(DbSettingsStore(models_dir)) di produksi; configure(path, models_dir) untuk berkas JSON (uji)."""
    global _store
    _store = path_or_store if isinstance(path_or_store, SettingsStore) else SettingsStore(path_or_store, models_dir)
    return _store


def get_store() -> SettingsStore:
    if _store is None:
        base = Path.cwd() / "data"
        configure(base / "settings.json", base / "models")
    return _store


def effective_detection_config():
    return get_store().detection_config()


def effective_stream_config():
    return get_store().stream_config()


def effective_recording_config():
    return get_store().recording_config()
