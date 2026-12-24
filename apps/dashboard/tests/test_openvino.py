"""Tes adapter OpenVINO dengan model sungguhan (ONNX buatan tangan dan hasil konversi ke IR). Dilewati bila openvino tak ada."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

try:
    import numpy as np
    import openvino as ov
except ImportError:  # pragma: no cover
    np = None

from apps.dashboard.detection.config import DetectionConfig
from apps.dashboard.detection.detector import DetectorUnavailable, load_detector, wants_openvino
from apps.dashboard.detection.model_tools import delete_model, inspect_model, is_model_file, list_models

if np is not None:
    from apps.dashboard.detection.detector import YoloOnnxDetector, YoloOpenVinoDetector
    from apps.dashboard.tests.onnx_builder import build_constant_yolo_model

FRAME = None if np is None else np.zeros((720, 1280, 3), dtype=np.uint8)


class ChoiceTests(unittest.TestCase):
    def test_pemilihan_mesin(self):
        base = DetectionConfig(model_path="a.onnx")
        self.assertFalse(wants_openvino(base))
        self.assertTrue(wants_openvino(replace(base, backend="openvino")))
        self.assertTrue(wants_openvino(replace(base, model_path="a.xml")))  # IR selalu OpenVINO

    def test_bin_bukan_model(self):
        with self.assertRaises(DetectorUnavailable):
            load_detector(DetectionConfig(model_path="a.bin"))


@unittest.skipIf(np is None, "openvino tidak terpasang")
class RealOpenVinoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.onnx = self.dir / "tiny.onnx"
        self.onnx.write_bytes(build_constant_yolo_model())
        self.cfg = DetectionConfig(model_path=str(self.onnx), backend="openvino")

    def tearDown(self):
        self.tmp.cleanup()

    def _ir(self):
        xml = self.dir / "tiny_ir.xml"
        ov.save_model(ov.convert_model(str(self.onnx)), str(xml))
        return xml

    def _check_box(self, det):
        result = det.detect(FRAME)
        self.assertEqual([d.cls for d in result], ["mobil"])
        x1, y1, x2, y2 = result[0].box
        self.assertAlmostEqual(x1, 540, delta=1)
        self.assertAlmostEqual(x2, 740, delta=1)
        self.assertAlmostEqual(y1, 300, delta=1)
        self.assertAlmostEqual(y2, 420, delta=1)

    def test_membaca_onnx_langsung_dan_hasilnya_sama_dengan_onnxruntime(self):
        det = load_detector(self.cfg)
        self.assertIsInstance(det, YoloOpenVinoDetector)
        self._check_box(det)
        self.assertEqual(det.provider, "openvino-auto")
        ort = YoloOnnxDetector(replace(self.cfg, backend="onnxruntime"))
        self.assertEqual([(d.cls, [round(v) for v in d.box]) for d in det.detect(FRAME)],
                         [(d.cls, [round(v) for v in d.box]) for d in ort.detect(FRAME)])

    def test_ir_xml_bin(self):
        xml = self._ir()
        self.assertTrue(xml.with_suffix(".bin").is_file())
        det = load_detector(DetectionConfig(model_path=str(xml), provider="cpu"))
        self.assertIsInstance(det, YoloOpenVinoDetector)
        self.assertEqual(det.provider, "openvino-cpu")
        self._check_box(det)

    def test_gpu_tak_tersedia_jatuh_ke_cpu_dengan_catatan(self):
        det = load_detector(replace(self.cfg, provider="gpu"))
        if "GPU" in ov.Core().available_devices:  # pragma: no cover - mesin ber-GPU Intel
            self.assertEqual(det.provider, "openvino-gpu")
        else:
            self.assertEqual(det.provider, "openvino-cpu")
            self.assertTrue(any("GPU" in n for n in det.notes))
        self._check_box(det)

    def test_cuda_diganti_otomatis(self):
        det = load_detector(replace(self.cfg, provider="cuda"))
        self.assertTrue(any("CUDA" in n for n in det.notes))

    def test_model_rusak_pesan_aman(self):
        bad = self.dir / "rusak.xml"
        bad.write_text("bukan model")
        bad.with_suffix(".bin").write_bytes(b"x")
        with self.assertRaises(DetectorUnavailable):
            load_detector(DetectionConfig(model_path=str(bad)))

    def test_inspect_membandingkan_mesin_tanpa_menyimpan(self):
        base = DetectionConfig()
        a = inspect_model(self.onnx, base, runs=1, backend="onnxruntime")
        b = inspect_model(self.onnx, base, runs=1, backend="openvino", provider="cpu")
        self.assertEqual((a["backend"], b["backend"]), ("onnxruntime", "openvino"))
        self.assertEqual(b["provider"], "OPENVINO-CPU")
        self.assertEqual(b["input"], [1, 3, 640, 640])

    def test_daftar_dan_hapus_ir(self):
        xml = self._ir()
        names = {m["name"]: m for m in list_models(self.dir)}
        self.assertEqual(names["tiny_ir.xml"]["kind"], "OpenVINO")
        self.assertNotIn("tiny_ir.bin", names)  # .bin hanya pasangan
        delete_model(self.dir, "tiny_ir.xml")
        self.assertFalse(xml.exists() or xml.with_suffix(".bin").exists())

    def test_xml_tanpa_bin_tidak_dihitung_model(self):
        xml = self.dir / "sendiri.xml"
        xml.write_text("<net/>")
        self.assertFalse(is_model_file(xml))
        self.assertNotIn("sendiri.xml", [m["name"] for m in list_models(self.dir)])


if __name__ == "__main__":
    unittest.main()
