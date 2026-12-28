"""Pengelolaan berkas model (ONNX, atau OpenVINO IR .xml + .bin): daftar, unggah, hapus, dan uji (bentuk keluaran + waktu inferensi)."""
import os
import re
import tempfile
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

from .detector import DetectorUnavailable, load_detector

MAX_MODEL_BYTES = 400 * 1024 * 1024
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.(onnx|xml|bin)$", re.IGNORECASE)
MODEL_SUFFIXES = (".onnx", ".xml")  # .bin adalah pasangan .xml dan tidak dipilih sendiri
COCO_CLASSES = 80


class ModelError(ValueError):
    """Pesan aman ditampilkan ke pengguna."""


def check_name(name):
    if not isinstance(name, str) or not NAME_RE.match(name) or ".." in name:
        raise ModelError("Nama berkas hanya boleh huruf, angka, titik, minus, garis bawah, dan berakhiran .onnx, .xml, atau .bin.")
    return name


def bin_of(path):
    return Path(path).with_suffix(".bin")


def is_model_file(path):
    """.onnx, atau .xml yang punya pasangan .bin."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".onnx":
        return True
    return suffix == ".xml" and bin_of(path).is_file()


def list_models(models_dir):
    models_dir = Path(models_dir)
    items = []
    try:
        for path in sorted(models_dir.iterdir()):
            if path.is_file() and is_model_file(path):
                stat = path.stat()
                size = stat.st_size + (bin_of(path).stat().st_size if path.suffix.lower() == ".xml" else 0)
                items.append({
                    "name": path.name, "size_mb": round(size / 1024 / 1024, 1), "mtime": stat.st_mtime,
                    "kind": "OpenVINO" if path.suffix.lower() == ".xml" else "ONNX",
                })
    except OSError:
        pass
    return items


def classify_output(shape):
    """Kenali tata letak keluaran dari bentuknya. Kembalikan (nama_tata_letak, jumlah_kelas|None)."""
    dims = [d if isinstance(d, int) else None for d in shape]
    if len(dims) == 3 and dims[2] == 6:
        return "end-to-end (x1,y1,x2,y2,skor,kelas)", None
    if len(dims) == 3:
        _, a, b = dims
        if a is not None and (b is None or a < b) and 5 <= a <= 1100:
            return "YOLOv8/v11 (4+kelas, N)", a - 4
        if b is not None and (a is None or b < a) and 5 <= b <= 1100:
            return "YOLO transposisi (N, 4+kelas)", b - 4
    return "tidak dikenali", None


def inspect_model(path, config, *, runs=3, backend=None, provider=None):
    """Muat model sungguhan dan ukur kecepatannya pada frame kosong 1280x720. Lempar ModelError bila gagal.

    `backend` dan `provider` menimpa pengaturan sementara, agar ONNX, OpenVINO, CPU, dan GPU bisa dibandingkan
    tanpa menyimpan apa pun.
    """
    over = {"model_path": str(path)}
    if backend:
        over["backend"] = backend
    if provider:
        over["provider"] = provider
    try:
        detector = load_detector(replace(config, **over))
    except DetectorUnavailable as exc:
        raise ModelError(str(exc)) from exc
    out_shape = list(detector.output_shape)
    if detector.kind == "detr":
        out_shape = [list(x) for x in detector.output_shapes]
        logits = next(sh for sh in out_shape if sh[-1] != 4)
        layout, nc = "RF-DETR/DETR (kotak + logit kelas)", logits[-1]
        if not isinstance(nc, int):
            raise ModelError(f"Jumlah kelas model DETR {logits} tidak tetap; ekspor ulang dengan bentuk statis.")
    elif detector.kind == "yolo-seg":
        out_shape = [list(x) for x in detector.output_shapes]
        protos = next(sh for sh in out_shape if len(sh) == 4)
        main = classify_output(list(detector.output_shape))
        nm = protos[1]
        if not isinstance(nm, int) or main[1] is None:
            raise ModelError(f"Keluaran segmentasi {out_shape} tidak dikenali; ekspor ulang YOLOv8/v11-seg dengan bentuk statis.")
        layout, nc = f"YOLO-seg (kotak + {nm} koefisien mask + prototipe)", main[1] - nm
        if nc <= 0:
            raise ModelError(f"Keluaran segmentasi {out_shape} tidak dikenali.")
    else:
        layout, nc = classify_output(out_shape)
    if layout == "tidak dikenali":
        raise ModelError(f"Format keluaran model {out_shape} tidak dikenali. Gunakan ekspor YOLOv8/v11/v26 (format=onnx atau openvino).")

    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    try:
        detector.detect(frame)  # pemanasan
        started = time.perf_counter()
        for _ in range(runs):
            detector.detect(frame)
        ms = (time.perf_counter() - started) / runs * 1000
    except Exception as exc:  # noqa: BLE001
        raise ModelError("Model dimuat tetapi gagal dijalankan. Pastikan masukannya gambar (1, 3, T, L) bertipe float.") from exc

    warnings = list(detector.notes)
    if detector.kind == "detr":
        if nc < 90:
            warnings.append(f"Model DETR punya {nc} kelas; hanya model COCO (RF-DETR bawaan, 91 logit) yang dipetakan ke mobil/motor/bus/truk.")
    elif nc is not None and nc != COCO_CLASSES:
        warnings.append(f"Model punya {nc} kelas; hanya model COCO ({COCO_CLASSES} kelas) yang dipetakan ke mobil/motor/bus/truk.")
    return {
        "layout": layout,
        "input": list(detector.input_shape),
        "backend": detector.backend,
        "output": out_shape,
        "provider": detector.provider.upper(),
        "ms": round(ms, 1),
        "max_fps": round(1000 / ms, 1) if ms > 0 else None,
        "warnings": warnings,
    }


def save_model(models_dir, name, chunks, *, max_bytes=MAX_MODEL_BYTES):
    """Simpan unggahan secara atomik. `chunks`: iterator bytes. Lempar ModelError bila ditolak."""
    check_name(name)
    models_dir = Path(models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    target = models_dir / name
    if target.exists():
        raise ModelError(f"Model {name} sudah ada. Hapus dulu atau ganti nama berkas.")
    fd, tmp = tempfile.mkstemp(dir=models_dir, suffix=".part")
    size = 0
    try:
        with os.fdopen(fd, "wb") as fh:
            for chunk in chunks:
                size += len(chunk)
                if size > max_bytes:
                    raise ModelError(f"Berkas terlalu besar (maksimum {max_bytes // 1024 // 1024} MB).")
                fh.write(chunk)
        if size == 0:
            raise ModelError("Berkas kosong.")
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return target


def delete_model(models_dir, name, *, active_name=""):
    check_name(name)
    if name == active_name or (name.lower().endswith(".bin") and active_name == Path(name).with_suffix(".xml").name):
        raise ModelError("Model ini sedang dipakai. Pilih model lain dulu.")
    path = Path(models_dir) / name
    try:
        path.unlink()
    except FileNotFoundError as exc:
        raise ModelError("Model tidak ditemukan.") from exc
    if path.suffix.lower() == ".xml":
        try:
            bin_of(path).unlink()
        except OSError:
            pass
