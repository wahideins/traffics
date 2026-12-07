"""Tes peran verifikator: aturan murni (jalan tanpa Django) dan view (butuh Django + basis data)."""
import tempfile
import unittest
from pathlib import Path

from apps.dashboard.recording.violations import ViolationStore
from apps.dashboard.services import roles
from apps.dashboard.services.verifier import queue


class RoleRuleTests(unittest.TestCase):
    def test_role_from(self):
        self.assertEqual(roles.role_from(True, True), "admin")
        self.assertEqual(roles.role_from(False, True), "verifier")
        self.assertEqual(roles.role_from(False, False), "user")

    def test_clean_role_tidak_bisa_memberi_admin(self):
        self.assertEqual(roles.clean_role("admin"), "user")
        self.assertEqual(roles.clean_role("verifier"), "verifier")
        self.assertEqual(roles.clean_role(None), "user")

    def test_can_verify(self):
        self.assertTrue(roles.can_verify("admin") and roles.can_verify("verifier"))
        self.assertFalse(roles.can_verify("user"))


class QueueRuleTests(unittest.TestCase):
    def test_bawaan_antrean_belum_diverifikasi(self):
        f = queue.parse_filters({})
        self.assertEqual((f["status"], f["camera"], f["type"], f["page"]), ("unverified", "", "", 1))

    def test_filter_tak_valid_jatuh_ke_bawaan(self):
        f = queue.parse_filters({"status": "x", "type": "y", "page": "-3", "camera": "CAM-9"}, {"CAM-1"})
        self.assertEqual((f["status"], f["camera"], f["type"], f["page"]), ("unverified", "", "", 1))
        self.assertEqual(queue.parse_filters({"status": "all", "page": "abc"})["page"], 1)

    def test_paginate(self):
        self.assertEqual(queue.paginate(0, 5)["page"], 1)
        p = queue.paginate(50, 3, size=24)
        self.assertEqual((p["pages"], p["offset"], p["has_prev"], p["has_next"]), (3, 48, True, False))
        self.assertEqual(queue.paginate(50, 99, size=24)["page"], 3)


class VerifiedByTests(unittest.TestCase):
    def setUp(self):
        from apps.dashboard.recording.store import RecordingStore
        self.tmp = tempfile.TemporaryDirectory()
        self.store = RecordingStore(Path(self.tmp.name) / "r.sqlite3", Path(self.tmp.name) / "rec")
        self.v = ViolationStore(self.store)
        self.addCleanup(self.tmp.cleanup)

    def test_catat_siapa_memverifikasi_dan_reset(self):
        from apps.dashboard.tests.test_clips import info
        vid = self.v.add("CAM", info(1.0))
        self.v.set_clip([vid], "c.mp4", "c.jpg", "ready")
        self.assertTrue(self.v.verify(vid, "confirmed", "ok", by="budi"))
        self.assertEqual(self.v.get(vid)["verified_by"], "budi")
        self.assertTrue(self.v.verify(vid, "unverified", by="budi"))
        self.assertEqual(self.v.get(vid)["verified_by"], "")

    def test_hitung_dengan_filter(self):
        from apps.dashboard.tests.test_clips import info
        a = self.v.add("CAM-1", info(1.0)); b = self.v.add("CAM-2", info(2.0))
        for x in (a, b):
            self.v.set_clip([x], f"{x}.mp4", "", "ready")
        self.v.verify(a, "confirmed")
        self.assertEqual(self.v.count(), 2)
        self.assertEqual(self.v.count(verification="unverified"), 1)
        self.assertEqual(self.v.count(camera="CAM-1", verification="confirmed"), 1)
        self.assertEqual(self.v.count(camera="CAM-2", verification="confirmed"), 0)


if __name__ == "__main__":
    unittest.main()
