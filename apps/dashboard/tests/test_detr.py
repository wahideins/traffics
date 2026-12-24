"""Tes RF-DETR: dekode keluaran dan model ONNX bergaya DETR sungguhan (onnxruntime dan OpenVINO)."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from apps.dashboard.detection.config import DetectionConfig
from apps.dashboard.detection.detector import YoloOnnxDetector, decode_detr, is_detr_outputs, load_detector
from apps.dashboard.detection.model_tools import inspect_model
from apps.dashboard.tests.onnx_builder import build_constant_detr_model, build_constant_yolo_model

FRAME = np.zeros((720, 1280, 3), dtype=np.uint8)


def _logits(nc, entries, q=300):
    out = np.full((1, q, nc), -10.0, dtype=np.float32)
    for i, (cls, p) in enumerate(entries):
        out[0, i, cls] = float(np.log(p / (1 - p)))
    return out


class DecodeTests(unittest.TestCase):
    def test_bentuk_dikenali(self):
        self.assertTrue(is_detr_outputs([[1, 300, 4], [1, 300, 91]]))
        self.assertTrue(is_detr_outputs([[1, 300, 91], [1, 300, 4]]))
        self.assertFalse(is_detr_outputs([[1, 84, 8400]]))
        self.assertFalse(is_detr_outputs([]))

    def test_koordinat_dan_kelas_coco91(self):
        boxes = np.zeros((1, 300, 4), dtype=np.float32)
        boxes[0, 0] = (0.5, 0.5, 0.2, 0.1)   # mobil (id 3)
        boxes[0, 1] = (0.25, 0.25, 0.1, 0.1)  # orang (id 1): diabaikan
        boxes[0, 2] = (0.75, 0.75, 0.1, 0.1)  # truk (id 8)
        boxes[0, 3] = (0.1, 0.1, 0.1, 0.1)    # motor skor rendah: dibuang
        out = decode_detr([boxes, _logits(91, [(3, 0.9), (1, 0.95), (8, 0.6), (4, 0.2)])], conf=0.35, frame_w=1280, frame_h=720)
        self.assertEqual([(d.cls, round(d.score, 2)) for d in out], [("mobil", 0.9), ("truk", 0.6)])
        x1, y1, x2, y2 = out[0].box
        self.assertEqual((round(x1), round(y1), round(x2), round(y2)), (512, 324, 768, 396))

    def test_urutan_keluaran_tidak_penting_dan_coco80(self):
        boxes = np.zeros((1, 300, 4), dtype=np.float32)
        boxes[0, 0] = (0.5, 0.5, 0.2, 0.1)
        out = decode_detr([_logits(80, [(2, 0.8)]), boxes], conf=0.35, frame_w=1000, frame_h=1000)
        self.assertEqual([d.cls for d in out], ["mobil"])  # COCO80: mobil = 2

    def test_kotak_dipotong_ke_frame(self):
        boxes = np.zeros((1, 300, 4), dtype=np.float32)
        boxes[0, 0] = (0.99, 0.5, 0.2, 0.1)
        (d,) = decode_detr([boxes, _logits(91, [(3, 0.9)])], conf=0.35, frame_w=1000, frame_h=1000)
        self.assertEqual(d.box[2], 1000.0)


class RealModelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "detr.onnx"
        self.path.write_bytes(build_constant_detr_model())

    def tearDown(self):
        self.tmp.cleanup()

    def _check(self, det):
        self.assertEqual(det.kind, "detr")
        (d,) = det.detect(FRAME)
        self.assertEqual(d.cls, "mobil")
        self.assertAlmostEqual(d.box[0], 512, delta=1)
        self.assertAlmostEqual(d.box[3], 396, delta=1)

    def test_onnxruntime(self):
        self._check(load_detector(DetectionConfig(model_path=str(self.path))))

    def test_openvino(self):
        try:
            import openvino  # noqa: F401
        except ImportError:
            self.skipTest("openvino tidak terpasang")
        det = load_detector(DetectionConfig(model_path=str(self.path), backend="openvino", provider="cpu"))
        self.assertEqual(det.backend, "openvino")
        self._check(det)

    def test_inspect_model_detr(self):
        info = inspect_model(self.path, DetectionConfig(), runs=1)
        self.assertTrue(info["layout"].startswith("RF-DETR"))
        self.assertEqual(info["input"], [1, 3, 560, 560])
        self.assertEqual(info["warnings"], [])

    def test_yolo_tetap_yolo(self):
        yolo = Path(self.tmp.name) / "yolo.onnx"
        yolo.write_bytes(build_constant_yolo_model())
        det = YoloOnnxDetector(DetectionConfig(model_path=str(yolo)))
        self.assertEqual(det.kind, "yolo")
        self.assertEqual([d.cls for d in det.detect(FRAME)], ["mobil"])

    def test_kelas_kustom_diberi_peringatan(self):
        small = Path(self.tmp.name) / "kecil.onnx"
        small.write_bytes(build_constant_detr_model(nc=5, boxes=((0.5, 0.5, 0.2, 0.1, 2, 0.9),)))
        info = inspect_model(small, DetectionConfig(), runs=1)
        self.assertTrue(any("5 kelas" in w for w in info["warnings"]))


if __name__ == "__main__":
    unittest.main()
