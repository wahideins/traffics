"""Tes lapisan data (Python murni + penyimpanan kamera sementara)."""
import datetime
import tempfile
import unittest
from pathlib import Path

from apps.dashboard.services import registry
from apps.dashboard.services.constants import EVENT_FILTERS, TIME_RANGES
from apps.dashboard.services.context import build_dashboard_context
from apps.dashboard.services.metrics import classify_traffic
from apps.dashboard.services.params import parse_params

NOW = datetime.datetime(2026, 11, 20, 10, 10, 5, tzinfo=datetime.timezone(datetime.timedelta(hours=7)))
ADD = dict(name="Simpang Uji", source_url="rtsp://10.0.0.5/live", dir_a="Utara", dir_b="Selatan", speed_limit=60)


class ClassifyTrafficTests(unittest.TestCase):
    def test_ramai_tapi_cepat_lancar(self):
        self.assertEqual(classify_traffic(45, 95, 60, 0.05), "lancar")

    def test_tanpa_kalibrasi_hanya_padat_bukan_macet_dari_kepadatan(self):
        self.assertEqual(classify_traffic(None, 100, 60, None), "padat")
        self.assertEqual(classify_traffic(None, 100, 60, 0.1), "padat")

    def test_macet_butuh_kendaraan_diam(self):
        self.assertEqual(classify_traffic(None, 60, 60, 0.8), "macet")
        self.assertEqual(classify_traffic(5, 60, 60, 0.8), "macet")

    def test_lambat_tapi_sepi_padat(self):
        self.assertEqual(classify_traffic(8, 10, 60, 0.1), "padat")


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        registry.configure(Path(self.tmp.name) / "cameras.json")

    def tearDown(self):
        self.tmp.cleanup()


class ParamsTests(StoreCase):
    def test_tanpa_kamera_id_kosong(self):
        self.assertEqual(parse_params({"camera": "X"}).camera_id, "")

    def test_nilai_tidak_valid_jatuh_ke_default(self):
        registry.get_store().add(**ADD)
        params = parse_params({"camera": "X", "range": "zz", "event_type": "qq"})
        self.assertEqual((params.camera_id, params.range_key, params.event_type), ("CAM-01", "15m", "all"))


class ContextTests(StoreCase):
    def test_tanpa_kamera_konteks_kosong(self):
        context = build_dashboard_context(parse_params({}), NOW)
        self.assertIsNone(context["camera"])
        self.assertEqual(context["cameras"], [])
        self.assertEqual(context["clips"], [])

    def test_semua_kombinasi_membangun_konteks(self):
        camera = registry.get_store().add(**ADD)
        for range_key in TIME_RANGES:
            for event_key, _ in EVENT_FILTERS:
                params = parse_params({"camera": camera.id, "range": range_key, "event_type": event_key})
                context = build_dashboard_context(params, NOW)
                self.assertEqual(context["camera"].id, camera.id)
                self.assertFalse(context["analytics"])  # belum ada deteksi: kosong, bukan angka palsu


if __name__ == "__main__":
    unittest.main()
