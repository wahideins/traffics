"""Tes klip pelanggaran: penyimpanan, penjadwalan, penggabungan, dan hasil video sungguhan."""
import shutil
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

from apps.dashboard.recording.clips import ClipRecorder
from apps.dashboard.recording.config import RecordingConfig
from apps.dashboard.recording.store import RecordingStore
from apps.dashboard.recording.violations import ViolationStore


def info(t, type_="speed", **kw):
    return {"t": t, "type": type_, "detail": "Mobil 80 km/j", "lane": "Arah A", "severity": "high", "speed": 80.0, "cls": "mobil", **kw}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = RecordingStore(Path(self.tmp) / "r.sqlite3", Path(self.tmp) / "rec")
        self.v = ViolationStore(self.store)

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)


class FakeWriter:
    codec = "h264"
    frames = []

    def __init__(self, path, w, h, fps, log):
        self.path, self.log = path, log
        Path(path).write_bytes(b"")
        log.append(("open", w, h, round(fps)))

    def write(self, frame):
        with open(self.path, "ab") as fh:
            fh.write(b"x" * 10)
        self.log.append(("frame",))

    def close(self):
        self.log.append(("close",))


class ViolationStoreTests(Base):
    def _file(self, rel, n=100):
        p = self.store.full_path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * n)

    def test_tambah_dan_isi_klip(self):
        vid = self.v.add("CAM", info(100.0))
        self.assertEqual(self.v.get(vid)["status"], "pending")
        self._file("clips/CAM/a.mp4", 123)
        self._file("clips/CAM/a.jpg", 5)
        self.v.set_clip([vid], "clips/CAM/a.mp4", "clips/CAM/a.jpg", "ready")
        row = self.v.get(vid)
        self.assertEqual((row["status"], row["clip_bytes"], row["speed"]), ("ready", 123, 80.0))

    def test_hapus_berbagi_berkas_hanya_hapus_saat_terakhir(self):
        a, b = self.v.add("CAM", info(1.0)), self.v.add("CAM", info(2.0, "wrong"))
        self._file("clips/CAM/s.mp4")
        self._file("clips/CAM/s.jpg", 3)
        self.v.set_clip([a, b], "clips/CAM/s.mp4", "clips/CAM/s.jpg", "ready")
        self.assertEqual(self.v.total_bytes(), 100)  # satu berkas, dihitung sekali
        self.assertTrue(self.v.delete(a))
        self.assertTrue(self.store.full_path("clips/CAM/s.mp4").exists())
        self.assertTrue(self.v.delete(b))
        self.assertFalse(self.store.full_path("clips/CAM/s.mp4").exists())
        self.assertFalse(self.store.full_path("clips/CAM/s.jpg").exists())

    def test_pending_tidak_bisa_dihapus_dan_pulih_jadi_gagal(self):
        vid = self.v.add("CAM", info(1.0))
        self.assertFalse(self.v.delete(vid))
        ViolationStore(self.store)  # server dihidupkan ulang
        self.assertEqual(self.v.get(vid)["status"], "failed")
        self.assertTrue(self.v.delete(vid))

    def test_batas_penyimpanan_hapus_tertua(self):
        ids = []
        for i in range(3):
            vid = self.v.add("CAM", info(100.0 + i))
            self._file(f"clips/CAM/{i}.mp4", 100)
            self.v.set_clip([vid], f"clips/CAM/{i}.mp4", None, "ready")
            ids.append(vid)
        self.assertEqual(self.v.enforce_limit(250), 1)
        self.assertIsNone(self.v.get(ids[0]))
        self.assertIsNotNone(self.v.get(ids[2]))

    def test_daftar_terbaru_dulu_dan_filter(self):
        a = self.v.add("A", info(1.0))
        b = self.v.add("B", info(2.0, "wrong"))
        self.assertEqual([r["id"] for r in self.v.list()], [b, a])
        self.assertEqual([r["id"] for r in self.v.list(type_="speed")], [a])
        self.assertEqual([r["id"] for r in self.v.list(camera="B")], [b])


class VerificationTests(Base):
    def _ready(self, t=1.0, size=100, name="a"):
        vid = self.v.add("CAM", info(t))
        p = self.store.full_path(f"clips/CAM/{name}.mp4")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * size)
        self.v.set_clip([vid], f"clips/CAM/{name}.mp4", None, "ready")
        return vid

    def test_bawaan_belum_diverifikasi(self):
        self.assertEqual(self.v.get(self._ready())["verification"], "unverified")

    def test_verifikasi_dan_reset(self):
        vid = self._ready()
        self.assertTrue(self.v.verify(vid, "confirmed", "  pelat terbaca  ", now=123.0))
        row = self.v.get(vid)
        self.assertEqual((row["verification"], row["verified_at"], row["verified_note"]), ("confirmed", 123.0, "pelat terbaca"))
        self.assertTrue(self.v.verify(vid, "unverified", "abaikan"))
        row = self.v.get(vid)
        self.assertEqual((row["verification"], row["verified_at"], row["verified_note"]), ("unverified", None, ""))

    def test_keputusan_tidak_sah_ditolak(self):
        vid = self._ready()
        with self.assertRaises(ValueError):
            self.v.verify(vid, "mungkin")

    def test_klip_pending_atau_tak_ada_tidak_bisa_diverifikasi(self):
        self.assertFalse(self.v.verify(self.v.add("CAM", info(1.0)), "confirmed"))
        self.assertFalse(self.v.verify(9999, "confirmed"))

    def test_catatan_dipotong(self):
        vid = self._ready()
        self.v.verify(vid, "rejected", "x" * 1000)
        self.assertEqual(len(self.v.get(vid)["verified_note"]), 300)

    def test_filter_dan_hitungan(self):
        a, b, c = self._ready(1.0, name="a"), self._ready(2.0, name="b"), self._ready(3.0, name="c")
        self.v.verify(a, "confirmed")
        self.v.verify(b, "rejected")
        self.assertEqual(self.v.counts_by_verification(), {"unverified": 1, "confirmed": 1, "rejected": 1})
        self.assertEqual([r["id"] for r in self.v.list(verification="rejected")], [b])
        self.assertEqual([r["id"] for r in self.v.list(verification="unverified")], [c])

    def test_batas_penyimpanan_hapus_salah_deteksi_dulu_lalu_terverifikasi_terakhir(self):
        old_confirmed = self._ready(1.0, name="a")  # tertua tapi terverifikasi: dipertahankan
        rejected = self._ready(2.0, name="b")
        fresh = self._ready(3.0, name="c")
        self.v.verify(old_confirmed, "confirmed")
        self.v.verify(rejected, "rejected")
        self.assertEqual(self.v.enforce_limit(250), 1)
        self.assertIsNone(self.v.get(rejected))
        self.assertIsNotNone(self.v.get(old_confirmed))
        self.assertIsNotNone(self.v.get(fresh))

    def test_migrasi_basis_data_lama(self):
        import sqlite3

        db = Path(self.tmp) / "old.sqlite3"
        con = sqlite3.connect(db)
        con.executescript("""CREATE TABLE violations (id INTEGER PRIMARY KEY AUTOINCREMENT, camera TEXT NOT NULL, t REAL NOT NULL,
            type TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', lane TEXT NOT NULL DEFAULT '', severity TEXT NOT NULL DEFAULT 'low',
            speed REAL, cls TEXT NOT NULL DEFAULT '', clip_path TEXT, thumb_path TEXT, clip_bytes INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'ready');
            INSERT INTO violations (camera, t, type) VALUES ('CAM', 5.0, 'speed');""")
        con.commit()
        con.close()
        store = RecordingStore(db, Path(self.tmp) / "rec2")
        try:
            vs = ViolationStore(store)
            row = vs.list()[0]
            self.assertEqual(row["verification"], "unverified")
            self.assertTrue(vs.verify(row["id"], "confirmed"))
        finally:
            store.close()


class ClipRecorderTests(Base):
    T0 = 1_800_000_000.0

    def setUp(self):
        super().setUp()
        self.now = [self.T0]
        self.log = []
        self.cfg = RecordingConfig(clip_pre_seconds=2, clip_post_seconds=2, clip_max_gb=0)

    def make(self):
        return ClipRecorder("CAM", self.store, self.v, self.cfg,
                            writer_factory=lambda p, w, h, f: FakeWriter(p, w, h, f, self.log),
                            clock=lambda: self.now[0], mono=lambda: self.now[0])

    def feed(self, rec, seconds, step=0.11):
        n = int(seconds / step)
        for _ in range(n):
            self.now[0] += step
            rec.submit(np.full((240, 320, 3), 90, np.uint8))
            time.sleep(0.004)

    def settle(self, rec):
        for _ in range(100):
            if rec._q.empty():
                break
            time.sleep(0.02)
        time.sleep(0.1)

    def test_klip_dibuat_setelah_sesudah_kejadian_terpenuhi(self):
        rec = self.make()
        self.feed(rec, 4)
        t_event = self.now[0]
        vid = rec.trigger(info(t_event), (10, 20, 110, 90), (320, 240))
        self.feed(rec, 1)
        self.settle(rec)
        self.assertEqual(self.v.get(vid)["status"], "pending")  # belum 2 detik sesudahnya
        self.feed(rec, 2)
        self.settle(rec)
        row = self.v.get(vid)
        rec.stop()
        self.assertEqual(row["status"], "ready")
        self.assertTrue(row["clip_path"].startswith("clips/CAM/"))
        self.assertTrue(self.store.full_path(row["thumb_path"]).exists())
        n = sum(1 for e in self.log if e[0] == "frame")
        self.assertTrue(30 <= n <= 42, n)  # ~4 detik pada ~9 fps

    def test_pelanggaran_berdekatan_berbagi_satu_klip(self):
        rec = self.make()
        self.feed(rec, 3)
        a = rec.trigger(info(self.now[0]), None, None)
        self.feed(rec, 0.5)
        b = rec.trigger(info(self.now[0], "wrong"), None, None)
        self.feed(rec, 3)
        self.settle(rec)
        rec.stop()
        ra, rb = self.v.get(a), self.v.get(b)
        self.assertEqual(ra["clip_path"], rb["clip_path"])
        self.assertEqual(sum(1 for e in self.log if e[0] == "open"), 1)

    def test_klip_ditulis_saat_berhenti_walau_belum_cukup_lama(self):
        rec = self.make()
        self.feed(rec, 3)
        vid = rec.trigger(info(self.now[0]), None, None)
        self.feed(rec, 0.5)
        self.settle(rec)
        rec.stop()
        self.assertEqual(self.v.get(vid)["status"], "ready")

    def test_tanpa_frame_gagal_tanpa_menjatuhkan_thread(self):
        rec = self.make()
        vid = rec.trigger(info(self.now[0]), None, None)
        rec.stop()
        self.assertEqual(self.v.get(vid)["status"], "failed")

    def test_buffer_dibatasi(self):
        rec = self.make()
        self.feed(rec, 40)
        self.settle(rec)
        self.assertLessEqual(rec._buf[-1][0] - rec._buf[0][0], 2 + 2 + 15 + 0.5)
        rec.stop()


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg tidak ada")
class FfmpegSungguhanTests(Base):
    def test_klip_nyata_bisa_dibaca(self):
        import cv2

        cfg = RecordingConfig(clip_pre_seconds=2, clip_post_seconds=2, clip_max_gb=0)
        now = [1_800_000_000.0]
        rec = ClipRecorder("CAM", self.store, self.v, cfg, clock=lambda: now[0], mono=lambda: now[0])
        vid = None
        for i in range(60):
            now[0] += 0.11
            rec.submit(np.full((240, 320, 3), (i * 4) % 255, np.uint8))
            time.sleep(0.004)
            if i == 25:
                vid = rec.trigger(info(now[0]), (50, 50, 150, 120), (320, 240))
        rec.stop()
        row = self.v.get(vid)
        self.assertEqual(row["status"], "ready")
        cap = cv2.VideoCapture(str(self.store.full_path(row["clip_path"])))
        n = 0
        while cap.read()[0]:
            n += 1
        self.assertGreaterEqual(n, 25)
        thumb = cv2.imread(str(self.store.full_path(row["thumb_path"])))
        self.assertEqual(thumb.shape[:2], (240, 320))


if __name__ == "__main__":
    unittest.main()
