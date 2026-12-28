"""Tes segmentasi (YOLO-seg): dekode mask, model ONNX/OpenVINO nyata, overlay, kepadatan dari mask."""
import tempfile
import unittest
from pathlib import Path

import numpy as np

from apps.dashboard.detection.analyzer import TrafficAnalyzer
from apps.dashboard.detection.config import DetectionConfig
from apps.dashboard.detection.detector import (
    decode_output, is_seg_outputs, load_detector, mask_polygons, polygon_area,
)
from apps.dashboard.detection.model_tools import inspect_model
from apps.dashboard.detection.types import Detection
from apps.dashboard.tests.onnx_builder import build_constant_seg_model, build_constant_yolo_model

FRAME = np.zeros((720, 1280, 3), dtype=np.uint8)


class DecodeTests(unittest.TestCase):
    def test_bentuk_dikenali(self):
        self.assertTrue(is_seg_outputs([[1, 116, 8400], [1, 32, 160, 160]]))
        self.assertTrue(is_seg_outputs([[1, 32, 160, 160], [1, 116, 8400]]))
        self.assertFalse(is_seg_outputs([[1, 84, 8400]]))
        self.assertFalse(is_seg_outputs([[1, 300, 4], [1, 300, 91]]))

    def test_poligon_mengikuti_mask_bukan_kotak(self):
        # mask berbentuk segitiga siku di dalam kotak: luas mask ~ separuh kotak
        proto = 160
        protos = np.full((1, 32, proto, proto), -10.0, dtype=np.float32)
        for y in range(70, 90):
            protos[0, 0, y, 55 : 55 + (y - 70) * 2 + 1] = 10.0
        out = np.zeros((1, 4 + 80 + 32, 400), dtype=np.float32)
        out[0, :4, 0] = (320, 320, 200, 100)
        out[0, 4 + 2, 0] = 0.9
        out[0, 84, 0] = 1.0
        (d,) = decode_output(out, conf=0.3, nms_iou=0.5, scale=0.5, pad_x=0, pad_y=140, frame_w=1280, frame_h=720,
                             protos=protos, input_size=(640, 640))
        box_area = (d.box[2] - d.box[0]) * (d.box[3] - d.box[1])
        self.assertIsNotNone(d.polygon)
        self.assertLess(d.mask_area, box_area * 0.8)
        self.assertGreater(d.mask_area, 0)
        self.assertAlmostEqual(d.mask_area, polygon_area(d.polygon))

    def test_tanpa_protos_tetap_kotak(self):
        out = np.zeros((1, 84, 400), dtype=np.float32)
        out[0, :4, 0] = (320, 320, 200, 100)
        out[0, 4 + 2, 0] = 0.9
        (d,) = decode_output(out, conf=0.3, nms_iou=0.5, scale=0.5, pad_x=0, pad_y=140, frame_w=1280, frame_h=720)
        self.assertIsNone(d.polygon)

    def test_mask_kosong_bernilai_none(self):
        protos = np.full((32, 160, 160), -10.0, dtype=np.float32)
        coefs = np.zeros((1, 32), dtype=np.float32)
        coefs[0, 0] = 1.0
        res = mask_polygons(coefs, protos, np.array([[220, 270, 420, 370]], dtype=np.float32), (640, 640),
                            scale=0.5, pad_x=0, pad_y=140, frame_w=1280, frame_h=720)
        self.assertEqual(res, [None])

    def test_geser_menggeser_poligon(self):
        d = Detection((1, 2, 3, 4), 0.9, "mobil", ((1, 2), (3, 2), (3, 4)), 2.0)
        m = d.shifted(10, 20)
        self.assertEqual(m.box, (11, 22, 13, 24))
        self.assertEqual(m.polygon[0], (11, 22))
        self.assertEqual(m.mask_area, 2.0)


class RealModelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "seg.onnx"
        self.path.write_bytes(build_constant_seg_model())

    def tearDown(self):
        self.tmp.cleanup()

    def _check(self, det):
        self.assertEqual(det.kind, "yolo-seg")
        self.assertEqual(list(det.output_shape), [1, 116, 400])
        (d,) = det.detect(FRAME)
        self.assertEqual(d.cls, "mobil")
        self.assertAlmostEqual(d.box[0], 440, delta=1)
        self.assertAlmostEqual(d.box[1], 260, delta=1)
        xs = [p[0] for p in d.polygon]
        ys = [p[1] for p in d.polygon]
        self.assertAlmostEqual(min(xs), 440, delta=10)
        self.assertAlmostEqual(max(xs), 840, delta=10)
        self.assertAlmostEqual(min(ys), 260, delta=10)
        self.assertAlmostEqual(max(ys), 460, delta=10)
        self.assertAlmostEqual(d.mask_area, 400 * 200, delta=400 * 200 * 0.1)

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

    def test_inspect_mengenali_seg(self):
        info = inspect_model(self.path, DetectionConfig(), runs=1)
        self.assertIn("YOLO-seg", info["layout"])
        self.assertEqual(info["warnings"], [])

    def test_model_kotak_biasa_tidak_terganggu(self):
        path = Path(self.tmp.name) / "box.onnx"
        path.write_bytes(build_constant_yolo_model())
        det = load_detector(DetectionConfig(model_path=str(path)))
        self.assertEqual(det.kind, "yolo")
        self.assertTrue(all(d.polygon is None for d in det.detect(FRAME)))


class AnalyzerTests(unittest.TestCase):
    def _run(self, mask_area):
        an = TrafficAnalyzer(speed_limit=60, full_occupancy=0.30, mask_area=mask_area, track_min_hits=1, clock=lambda: 0.0)
        poly = ((0, 0), (100, 0), (100, 100))  # separuh kotak
        det = Detection((0, 0, 100, 100), 0.9, "mobil", poly, 5000.0)
        an.process([det], (1000, 1000), 0.0)
        return an

    def test_overlay_memuat_poligon(self):
        boxes, _, _ = self._run(False).overlay()
        self.assertTrue(boxes and boxes[0]["polygon"])

    def test_kepadatan_dari_mask_lebih_kecil(self):
        d_box, d_mask = self._run(False)._density, self._run(True)._density
        self.assertGreater(d_box, 0)
        self.assertAlmostEqual(d_mask, d_box / 2, places=6)


if __name__ == "__main__":
    unittest.main()
