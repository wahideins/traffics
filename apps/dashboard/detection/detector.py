"""Detektor kendaraan: YOLO atau RF-DETR berformat ONNX (onnxruntime) atau ONNX/OpenVINO IR (OpenVINO).

Ekspor model (di komputer dengan internet), mis. YOLOv8 nano:
    pip install ultralytics
    yolo export model=yolov8n.pt format=onnx imgsz=640
lalu set TRAFFICSENSE_MODEL=/jalur/yolov8n.onnx. Kelas COCO yang dipakai:
car, motorcycle, bus, truck.
"""
import logging
from typing import List

import numpy as np

from .config import DetectionConfig
from .types import Detection

LOG = logging.getLogger(__name__)

# Indeks kelas COCO -> kelas dashboard.
COCO_TO_CLASS = {2: "mobil", 3: "motor", 5: "bus", 7: "truk"}


# RF-DETR (COCO) memakai id kategori COCO 1..90 (mobil=3, motor=4, bus=6, truk=8); YOLO memakai indeks 0..79.
COCO91_TO_CLASS = {3: "mobil", 4: "motor", 6: "bus", 8: "truk"}
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 3, 1, 1)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 3, 1, 1)


class DetectorUnavailable(RuntimeError):
    """Model/pustaka belum siap. Pesannya aman ditampilkan ke pengguna."""


def iou_matrix(a, b):
    """IoU antara array (N,4) dan (M,4) berformat x1,y1,x2,y2."""
    a = np.asarray(a, dtype=np.float32).reshape(-1, 4)
    b = np.asarray(b, dtype=np.float32).reshape(-1, 4)
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)), dtype=np.float32)
    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    union = area_a[:, None] + area_b[None, :] - inter
    return inter / np.maximum(union, 1e-6)


def nms(boxes, scores, iou_threshold):
    """NMS sederhana; kembalikan indeks yang dipertahankan."""
    order = np.argsort(-scores)
    keep = []
    while len(order):
        i = order[0]
        keep.append(int(i))
        if len(order) == 1:
            break
        ious = iou_matrix(boxes[i : i + 1], boxes[order[1:]])[0]
        order = order[1:][ious <= iou_threshold]
    return keep


def letterbox(frame, size):
    """Ubah ukuran dengan menjaga rasio, isi sisanya abu-abu. Kembalikan (gambar, skala, pad_x, pad_y)."""
    import cv2

    h, w = frame.shape[:2]
    scale = min(size[0] / w, size[1] / h)
    new_w, new_h = int(round(w * scale)), int(round(h * scale))
    resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    canvas = np.full((size[1], size[0], 3), 114, dtype=np.uint8)
    pad_x, pad_y = (size[0] - new_w) // 2, (size[1] - new_h) // 2
    canvas[pad_y : pad_y + new_h, pad_x : pad_x + new_w] = resized
    return canvas, scale, pad_x, pad_y


def decode_output(output, *, conf, nms_iou, scale, pad_x, pad_y, frame_w, frame_h) -> List[Detection]:
    """Terjemahkan keluaran mentah YOLO menjadi Detection pada koordinat frame asli.

    Mendukung dua tata letak:
      * (1, 4+nc, N) atau (1, N, 4+nc)  — YOLOv8/v11 (cx, cy, w, h, skor per kelas)
      * (1, N, 6)                        — end-to-end/NMS-bawaan (x1, y1, x2, y2, skor, kelas)
    """
    out = np.asarray(output)
    if out.ndim == 3:
        out = out[0]
    if out.ndim != 2:
        raise ValueError(f"Bentuk keluaran model tidak dikenal: {np.asarray(output).shape}")

    if out.shape[1] == 6 and out.shape[0] != 6:  # end-to-end
        boxes = out[:, :4].astype(np.float32)
        scores = out[:, 4].astype(np.float32)
        class_ids = out[:, 5].astype(int)
        keep_idx = scores >= conf
        boxes, scores, class_ids = boxes[keep_idx], scores[keep_idx], class_ids[keep_idx]
        xyxy = boxes
        already_nms = True
    else:
        if out.shape[0] < out.shape[1]:  # (4+nc, N) -> (N, 4+nc); N model nyata >= ratusan
            out = out.T
        if out.shape[1] < 5:
            raise ValueError("Keluaran model tidak memuat skor kelas.")
        cls_scores = out[:, 4:]
        class_ids = cls_scores.argmax(axis=1)
        scores = cls_scores[np.arange(len(out)), class_ids]
        keep_idx = scores >= conf
        out, scores, class_ids = out[keep_idx], scores[keep_idx], class_ids[keep_idx]
        cx, cy, w, h = out[:, 0], out[:, 1], out[:, 2], out[:, 3]
        xyxy = np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], axis=1)
        already_nms = False

    wanted = np.isin(class_ids, list(COCO_TO_CLASS))
    xyxy, scores, class_ids = xyxy[wanted], scores[wanted], class_ids[wanted]
    if len(xyxy) == 0:
        return []

    if not already_nms:
        keep = []
        for cid in np.unique(class_ids):  # NMS per kelas
            idx = np.where(class_ids == cid)[0]
            keep.extend(idx[nms(xyxy[idx], scores[idx], nms_iou)])
        keep = sorted(keep, key=lambda i: -scores[i])
        xyxy, scores, class_ids = xyxy[keep], scores[keep], class_ids[keep]

    # Kembalikan dari koordinat letterbox ke koordinat frame asli.
    xyxy = xyxy.copy()
    xyxy[:, [0, 2]] = (xyxy[:, [0, 2]] - pad_x) / scale
    xyxy[:, [1, 3]] = (xyxy[:, [1, 3]] - pad_y) / scale
    xyxy[:, [0, 2]] = np.clip(xyxy[:, [0, 2]], 0, frame_w)
    xyxy[:, [1, 3]] = np.clip(xyxy[:, [1, 3]], 0, frame_h)

    return [
        Detection(tuple(float(v) for v in box), float(score), COCO_TO_CLASS[int(cid)])
        for box, score, cid in zip(xyxy, scores, class_ids)
        if box[2] - box[0] > 1 and box[3] - box[1] > 1
    ]


def is_detr_outputs(shapes):
    """Model DETR (mis. RF-DETR) punya dua keluaran: kotak (1, Q, 4) dan logit kelas (1, Q, C)."""
    dims = [[d if isinstance(d, int) else None for d in shape] for shape in shapes]
    return len(dims) >= 2 and sum(1 for d in dims if d and d[-1] == 4) == 1


def decode_detr(outputs, *, conf, frame_w, frame_h) -> List[Detection]:
    """Terjemahkan keluaran RF-DETR: kotak cx,cy,w,h ternormalisasi (0..1) dan logit kelas (sebelum sigmoid).

    Tanpa NMS (DETR menghasilkan satu kotak per objek). Jumlah kelas C menentukan pemetaan id:
    C >= 90 = COCO 91 (id kategori mulai 1, bawaan RF-DETR), C == 80 = COCO 80 (mulai 0).
    """
    arrays = [np.asarray(o) for o in outputs]
    boxes = next(a for a in arrays if a.shape[-1] == 4)
    logits = next(a for a in arrays if a.shape[-1] != 4)
    boxes, logits = boxes.reshape(-1, 4).astype(np.float32), logits.reshape(boxes.reshape(-1, 4).shape[0], -1).astype(np.float32)
    mapping = COCO91_TO_CLASS if logits.shape[1] >= 90 else COCO_TO_CLASS
    scores_all = 1.0 / (1.0 + np.exp(-np.clip(logits, -30, 30)))
    class_ids = scores_all.argmax(axis=1)
    scores = scores_all[np.arange(len(scores_all)), class_ids]
    keep = (scores >= conf) & np.isin(class_ids, list(mapping))
    boxes, scores, class_ids = boxes[keep], scores[keep], class_ids[keep]
    cx, cy, w, h = boxes[:, 0] * frame_w, boxes[:, 1] * frame_h, boxes[:, 2] * frame_w, boxes[:, 3] * frame_h
    xyxy = np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], axis=1)
    xyxy[:, [0, 2]] = np.clip(xyxy[:, [0, 2]], 0, frame_w)
    xyxy[:, [1, 3]] = np.clip(xyxy[:, [1, 3]], 0, frame_h)
    order = np.argsort(-scores)
    return [
        Detection(tuple(float(v) for v in xyxy[i]), float(scores[i]), mapping[int(class_ids[i])])
        for i in order
        if xyxy[i, 2] - xyxy[i, 0] > 1 and xyxy[i, 3] - xyxy[i, 1] > 1
    ]


class _YoloDetector:
    """Praproses (letterbox) dan pascaproses (dekode + NMS) yang sama untuk semua backend.

    Subkelas mengisi `provider`, `input_shape`, `output_shape`, dan `_size`, serta mengimplementasikan `_infer`.
    """

    provider = "cpu"
    backend = ""
    notes = ()
    kind = "yolo"  # "yolo" atau "detr" (RF-DETR), dikenali dari bentuk keluaran
    output_shape = ()
    output_shapes = ()

    def _infer(self, blob):  # pragma: no cover - diisi subkelas; mengembalikan daftar semua keluaran
        raise NotImplementedError

    def _set_outputs(self, shapes):
        self.output_shapes = [list(s) for s in shapes]
        self.kind = "detr" if is_detr_outputs(self.output_shapes) else "yolo"
        self.output_shape = self.output_shapes[0] if self.output_shapes else []

    def _set_size(self, shape, config):
        h = shape[2] if len(shape) > 2 and isinstance(shape[2], int) else config.imgsz
        w = shape[3] if len(shape) > 3 and isinstance(shape[3], int) else config.imgsz
        self._size = (int(w), int(h))

    def detect(self, frame) -> List[Detection]:
        h, w = frame.shape[:2]
        if self.kind == "detr":
            import cv2

            image = cv2.resize(frame, self._size, interpolation=cv2.INTER_LINEAR)  # RF-DETR: resize biasa, bukan letterbox
            blob = image[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
            blob = np.ascontiguousarray((blob - IMAGENET_MEAN) / IMAGENET_STD, dtype=np.float32)
            return decode_detr(self._infer(blob), conf=min(self._config.conf, self._config.low_conf), frame_w=w, frame_h=h)
        image, scale, pad_x, pad_y = letterbox(frame, self._size)
        blob = image[:, :, ::-1].transpose(2, 0, 1).astype(np.float32) / 255.0  # BGR->RGB, NCHW
        outputs = self._infer(np.ascontiguousarray(blob[None]))
        return decode_output(
            outputs[0],
            conf=min(self._config.conf, self._config.low_conf),  # deteksi skor rendah dipakai ByteTrack
            nms_iou=self._config.nms_iou,
            scale=scale,
            pad_x=pad_x,
            pad_y=pad_y,
            frame_w=w,
            frame_h=h,
        )


class YoloOnnxDetector(_YoloDetector):
    backend = "onnxruntime"

    def __init__(self, config: DetectionConfig, session=None):
        self._config = config
        self._session = session if session is not None else self._open_session(config.model_path)
        try:
            self.provider = self._session.get_providers()[0].replace("ExecutionProvider", "").lower() or "cpu"
        except (AttributeError, IndexError):
            self.provider = "cpu"
        inp = self._session.get_inputs()[0]
        self._input_name = inp.name
        self.input_shape = list(inp.shape)  # [1, 3, H, W]; bisa dinamis (string/None)
        try:
            self._set_outputs([o.shape for o in self._session.get_outputs()])
        except (AttributeError, IndexError):
            self._set_outputs([])
        self._set_size(self.input_shape, config)

    @staticmethod
    def _choose_providers(available, preference):
        """Urutan penyedia eksekusi ONNX: GPU bila ada (auto), selalu CPU sebagai cadangan."""
        table = {"cuda": "CUDAExecutionProvider", "dml": "DmlExecutionProvider", "cpu": "CPUExecutionProvider"}
        order = ["cuda", "dml", "cpu"] if preference == "auto" else [preference, "cpu"]
        chosen = list(dict.fromkeys(table[k] for k in order if k in table and table[k] in available))
        return chosen or ["CPUExecutionProvider"]

    def _open_session(self, path):
        if not path:
            raise DetectorUnavailable("Model deteksi belum diatur (variabel TRAFFICSENSE_MODEL).")
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise DetectorUnavailable("Pustaka onnxruntime belum terpasang.") from exc
        try:
            providers = self._choose_providers(ort.get_available_providers(), self._config.provider)
            options = ort.SessionOptions()
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            return ort.InferenceSession(path, sess_options=options, providers=providers)
        except Exception as exc:  # noqa: BLE001 - berkas hilang/rusak
            LOG.error("Gagal memuat model %s: %s", path, exc)
            raise DetectorUnavailable("Model deteksi tidak dapat dimuat. Periksa jalur dan formatnya.") from exc

    def _infer(self, blob):
        return self._session.run(None, {self._input_name: blob})


# Pilihan perangkat pengguna -> nama perangkat OpenVINO. CUDA/DirectML tidak dikenal OpenVINO, jadi memakai AUTO.
OPENVINO_DEVICES = {"auto": "AUTO", "cpu": "CPU", "gpu": "GPU", "cuda": "AUTO", "dml": "AUTO"}


class YoloOpenVinoDetector(_YoloDetector):
    """YOLO lewat OpenVINO: membaca .onnx langsung, atau IR (.xml + .bin), termasuk hasil kuantisasi INT8."""

    backend = "openvino"

    def __init__(self, config: DetectionConfig, core=None):
        self._config = config
        path = config.model_path
        if not path:
            raise DetectorUnavailable("Model deteksi belum diatur (variabel TRAFFICSENSE_MODEL).")
        if core is None:
            try:
                import openvino as ov
            except ImportError as exc:
                raise DetectorUnavailable("Pustaka openvino belum terpasang (pip install openvino).") from exc
            core = ov.Core()
        notes = []
        try:
            model = core.read_model(path)
            shape = model.input(0).partial_shape
            if shape.is_dynamic:
                import openvino as ov

                size = int(config.imgsz)
                model.reshape({model.input(0): ov.PartialShape([1, 3, size, size])})
                shape = model.input(0).partial_shape
            self.input_shape = [int(d.get_length()) for d in shape]
            device = self._pick_device(core, config.provider, notes)
            compiled = core.compile_model(model, device, {"PERFORMANCE_HINT": "LATENCY"})
            self._set_outputs([[d.get_length() if d.is_static else None for d in out.partial_shape] for out in compiled.outputs])
        except DetectorUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001 - berkas hilang/rusak
            LOG.error("Gagal memuat model OpenVINO %s: %s", path, exc)
            raise DetectorUnavailable("Model deteksi tidak dapat dimuat oleh OpenVINO. Periksa berkas .xml dan .bin-nya.") from exc
        self._compiled = compiled
        self._request = compiled.create_infer_request()
        self._outputs = list(compiled.outputs)
        self.provider = f"openvino-{device.lower()}"
        self.notes = tuple(notes)
        self._set_size(self.input_shape, config)

    @staticmethod
    def _pick_device(core, preference, notes):
        wanted = OPENVINO_DEVICES.get(preference, "AUTO")
        available = list(core.available_devices)
        if preference in ("cuda", "dml"):
            notes.append("CUDA/DirectML tidak dipakai OpenVINO; perangkat dipilih otomatis.")
        if wanted == "AUTO":
            return "AUTO"
        if wanted not in available and not any(d.startswith(wanted + ".") for d in available):
            notes.append(f"Perangkat {wanted} tidak tersedia (ada: {', '.join(available) or '-'}); memakai CPU.")
            return "CPU"
        return wanted

    def _infer(self, blob):
        self._request.infer({0: blob})
        return [self._request.get_tensor(out).data.copy() for out in self._outputs]


def wants_openvino(config: DetectionConfig) -> bool:
    path = (config.model_path or "").lower()
    if path.endswith(".xml"):
        return True
    if config.backend == "openvino":
        return True
    if config.backend == "auto":
        try:
            import openvino  # noqa: F401
        except ImportError:
            return False
        return True
    return False


def load_detector(config: DetectionConfig):
    """Buat detektor, atau lempar DetectorUnavailable dengan pesan yang jelas."""
    if wants_openvino(config):
        return YoloOpenVinoDetector(config)
    if (config.model_path or "").lower().endswith(".bin"):
        raise DetectorUnavailable("Pilih berkas .xml (bukan .bin) sebagai model.")
    return YoloOnnxDetector(config)
