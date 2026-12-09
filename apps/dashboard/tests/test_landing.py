"""Tes landing page: koordinat dan penyimpanan lokasi (murni Python)."""
import tempfile
import unittest
from pathlib import Path

from apps.dashboard.services.camera_store import CameraStore
from apps.dashboard.services.geo import parse_coordinates


class GeoTests(unittest.TestCase):
    def test_format_umum(self):
        self.assertEqual(parse_coordinates("-6.2088, 106.8456"), ((-6.2088, 106.8456), ""))
        self.assertEqual(parse_coordinates("-6.2 106.8")[0], (-6.2, 106.8))
        self.assertEqual(parse_coordinates("(-7.78, 110.36)")[0], (-7.78, 110.36))
        self.assertEqual(parse_coordinates("−6.2, 106.8")[0], (-6.2, 106.8))

    def test_kosong_berarti_hapus(self):
        self.assertEqual(parse_coordinates("  "), (None, ""))

    def test_tidak_valid(self):
        for bad in ("abc", "91, 10", "10, 181", "1,2,3", "-6.2"):
            point, error = parse_coordinates(bad)
            self.assertIsNone(point, bad)
            self.assertTrue(error, bad)


class LocationStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = CameraStore(Path(self.tmp.name) / "c.json")
        self.cam = self.store.add(name="Simpang", source_url="rtsp://h/x", dir_a="A", dir_b="B", speed_limit=50)

    def test_lokasi_awal_kosong(self):
        self.assertIsNone(self.cam.lat)

    def test_simpan_baca_dan_hapus_lokasi(self):
        self.assertEqual(self.store.update_location(self.cam.id, -7.78, 110.36).lat, -7.78)
        fresh = CameraStore(Path(self.tmp.name) / "c.json").get(self.cam.id)  # dibaca ulang dari berkas
        self.assertEqual((fresh.lat, fresh.lng), (-7.78, 110.36))
        self.store.update_location(self.cam.id, None, None)
        self.assertIsNone(self.store.get(self.cam.id).lat)

    def test_kamera_tak_ada(self):
        self.assertIsNone(self.store.update_location("CAM-99", 1.0, 2.0))

    def test_berkas_lama_tanpa_lat_lng_tetap_terbaca(self):
        import json
        p = Path(self.tmp.name) / "old.json"
        p.write_text(json.dumps({"cameras": [{"id": "CAM-01", "name": "Lama", "short": "Lama", "source_url": "rtsp://h/x",
                      "speed_limit": 50, "dir_a": "A", "dir_b": "B", "created_at": "2026-01-01", "calibration": {}}]}))
        self.assertIsNone(CameraStore(p).get("CAM-01").lat)


if __name__ == "__main__":
    unittest.main()


class StreamLimiterTests(unittest.TestCase):
    def test_batas_dan_pelepasan(self):
        from apps.dashboard.services.landing.limits import StreamLimiter
        lim = StreamLimiter(2)
        self.assertTrue(lim.acquire() and lim.acquire())
        self.assertFalse(lim.acquire())
        lim.release()
        self.assertTrue(lim.acquire())

    def test_guard_melepas_slot_saat_generator_ditutup(self):
        from apps.dashboard.services.landing.limits import StreamLimiter
        lim = StreamLimiter(1)
        self.assertTrue(lim.acquire())
        gen = lim.guard(iter([b"a", b"b"]))
        self.assertEqual(next(gen), b"a")
        gen.close()  # klien terputus
        self.assertEqual(lim.active, 0)
