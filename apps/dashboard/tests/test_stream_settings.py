"""Pengaturan aliran video: batas resolusi/fps tayangan, batas fps pemrosesan, peringatan resolusi, ZoneMinder."""
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from apps.dashboard.services import app_settings
from apps.dashboard.streaming.capture import apply_source_limits
from apps.dashboard.streaming.config import StreamConfig
from apps.dashboard.streaming.frames import encode_jpeg, target_size
from apps.dashboard.streaming.reader import LIVE, RtspReader


class TargetSizeTests(unittest.TestCase):
    def test_diperkecil_sesuai_lebar_dan_tinggi(self):
        self.assertEqual(target_size(1920, 1080, 1280), (1280, 720))
        self.assertEqual(target_size(1920, 1080, 1920, 540), (960, 540))  # tinggi lebih ketat

    def test_diperbesar_sampai_minimum(self):
        self.assertEqual(target_size(640, 360, 1280, 0, 960), (960, 540))

    def test_maksimum_menang_bila_bertentangan(self):
        self.assertEqual(target_size(640, 360, 800, 0, 1280), (800, 450))

    def test_tanpa_batas_tak_berubah(self):
        self.assertEqual(target_size(800, 600, 0, 0, 0), (800, 600))

    def test_encode_menghasilkan_ukuran_benar(self):
        import cv2

        jpeg = encode_jpeg(np.zeros((360, 640, 3), np.uint8), 80, 1280, 0, 960)
        img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(img.shape[:2], (540, 960))


class SourceLimitTests(unittest.TestCase):
    cfg = StreamConfig(source_fps=5)

    def test_zms_diberi_maxfps(self):
        url = "http://zm/cgi-bin/nph-zms?mode=jpeg&monitor=1"
        self.assertIn("maxfps=5", apply_source_limits(url, self.cfg))

    def test_tidak_menimpa_dan_tidak_menyentuh_url_lain(self):
        url = "http://zm/cgi-bin/nph-zms?mode=jpeg&maxfps=2"
        self.assertEqual(apply_source_limits(url, self.cfg), url)
        self.assertEqual(apply_source_limits("rtsp://x/live", self.cfg), "rtsp://x/live")
        self.assertEqual(apply_source_limits(url.replace("&maxfps=2", ""), StreamConfig()), url.replace("&maxfps=2", ""))


class FakeCapture:
    def __init__(self, frames=40, size=(360, 640)):
        self.left, self.size = frames, size

    def isOpened(self):
        return True

    def read(self):
        if self.left <= 0:
            return False, None
        self.left -= 1
        time.sleep(0.01)
        return True, np.zeros((*self.size, 3), np.uint8)

    def get(self, _):
        return 0

    def release(self):
        pass


def run_reader(config, frames=40, size=(360, 640)):
    seen = []
    reader = RtspReader("T", "rtsp://x", config, capture_factory=lambda u, c: FakeCapture(frames, size), on_frame=seen.append)
    reader.start()
    deadline = time.time() + 5
    time.sleep(0.2)
    while time.time() < deadline and reader.status().state == LIVE or reader.status().state == "connecting":
        time.sleep(0.02)
        if time.time() > deadline:
            break
    reader.stop()
    return reader, seen


class ReaderTests(unittest.TestCase):
    def test_batas_fps_pemrosesan_membuang_frame(self):
        _, seen_all = run_reader(StreamConfig(retry_min=30))
        _, seen_limited = run_reader(StreamConfig(read_fps=10, retry_min=30))
        self.assertEqual(len(seen_all), 40)
        self.assertLess(len(seen_limited), 12)  # ~0,4 detik pada 100 fps simulasi, maks 10 fps
        self.assertGreaterEqual(len(seen_limited), 2)

    def test_peringatan_resolusi_di_bawah_minimum(self):
        reader, _ = run_reader(StreamConfig(min_source_width=1280, retry_min=30), frames=3)
        self.assertIn("640×360", reader.status().warning)
        reader, _ = run_reader(StreamConfig(min_source_width=320, retry_min=30), frames=3)
        self.assertEqual(reader.status().warning, "")


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = app_settings.SettingsStore(Path(self.tmp.name) / "s.json", Path(self.tmp.name) / "models")

    def tearDown(self):
        self.tmp.cleanup()

    def test_nilai_sah_dan_satuan_detik(self):
        values, errors = self.store.validate({"open_timeout_ms": "12", "min_width": "960", "read_fps": "10", "max_height": "720"})
        self.assertEqual(errors, {})
        self.assertEqual(values["open_timeout_ms"], 12000)

    def test_minimum_tidak_boleh_melebihi_maksimum(self):
        _, errors = self.store.validate({"min_width": "1600", "max_width": "1280"})
        self.assertIn("min_width", errors)

    def test_jeda_awal_tidak_boleh_melebihi_jeda_terlama(self):
        _, errors = self.store.validate({"retry_min": "40", "retry_max": "10"})
        self.assertIn("retry_min", errors)

    def test_di_luar_rentang_ditolak(self):
        _, errors = self.store.validate({"read_fps": "500"})
        self.assertIn("read_fps", errors)


if __name__ == "__main__":
    unittest.main()
