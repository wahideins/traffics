"""Tes laporan harian: ringkasan & riwayat di analyzer, penyusunan laporan, halaman, dan CSV."""
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.dashboard.detection.analyzer import TrafficAnalyzer
from apps.dashboard.services import registry, reports


class Clock:
    t = datetime(2026, 12, 29, 10, 15).timestamp()

    def __call__(self):
        return self.t


def filled(clock):
    an = TrafficAnalyzer(speed_limit=60, clock=clock)
    an._counts["a"].update(mobil=7, motor=3)
    an._counts["b"].update(mobil=2, truk=1)
    an._hist[1], an._speed_sum, an._speed_n, an._speed_max, an._speeding, an._wrong_today = 5, 250.0, 5, 70.0, 2, 1
    bucket = an._bucket(datetime(2026, 12, 29, 8, 30).timestamp())
    bucket["c"] = {"mobil": 6, "motor": 2}
    bucket["d"] = [100.0, 2]
    bucket = an._bucket(datetime(2026, 12, 29, 17, 5).timestamp())
    bucket["c"] = {"mobil": 3, "truk": 1}
    return an


class AnalyzerHistoryTests(SimpleTestCase):
    def test_ringkasan_hari_ini(self):
        clock = Clock()
        s = filled(clock).daily_summary()
        self.assertEqual(s["total"], 13)
        self.assertEqual(s["by_cls"]["mobil"], 9)
        self.assertEqual(s["peak_hour"], 8)
        self.assertEqual(s["hours"][8]["density"], 50.0)
        self.assertEqual(s["hours"][17]["total"], 4)
        self.assertEqual((s["speed_avg"], s["speed_max"], s["speeding"], s["wrong"]), (50.0, 70.0, 2, 1))

    def test_pergantian_hari_mengarsipkan(self):
        clock = Clock()
        an = filled(clock)
        clock.t += 24 * 3600
        today = an.daily_summary()
        self.assertEqual(today["total"], 0)
        old = an.daily_summary("2026-12-29")
        self.assertEqual(old["total"], 13)
        self.assertEqual(an.history_dates(), ["2026-12-29"])
        self.assertIsNone(an.daily_summary("2020-01-01"))

    def test_hari_kosong_tidak_diarsipkan(self):
        clock = Clock()
        an = TrafficAnalyzer(speed_limit=60, clock=clock)
        clock.t += 24 * 3600
        an.daily_summary()
        self.assertEqual(an.history_dates(), [])

    def test_riwayat_ikut_tersimpan_dan_pulih(self):
        clock = Clock()
        an = filled(clock)
        clock.t += 24 * 3600
        an.daily_summary()
        state = an.export_state()
        fresh = TrafficAnalyzer(speed_limit=60, clock=clock)
        self.assertTrue(fresh.load_state(state))
        self.assertEqual(fresh.daily_summary("2026-12-29")["total"], 13)

    def test_server_mati_lewat_tengah_malam_hari_lama_diarsipkan(self):
        clock = Clock()
        state = filled(clock).export_state()  # keadaan tersimpan tanggal 29
        clock.t += 24 * 3600
        fresh = TrafficAnalyzer(speed_limit=60, clock=clock)
        self.assertTrue(fresh.load_state(state))
        self.assertEqual(fresh.daily_summary("2026-12-29")["total"], 13)
        self.assertEqual(fresh.daily_summary()["total"], 0)


class FakeManager:
    def __init__(self, analyzer):
        self.pipeline = SimpleNamespace(analyzer=analyzer)

    def get(self, code):
        return self.pipeline if code == "CAM" else None


CAM = SimpleNamespace(id="CAM", name="Simpang Uji", dir_a="Utara", dir_b="Selatan", speed_limit=60)


class ReportServiceTests(SimpleTestCase):
    def setUp(self):
        self.clock = Clock()
        self.an = filled(self.clock)

    def test_parse_date(self):
        today = date(2026, 12, 30)
        self.assertEqual(reports.parse_date("2026-12-29", today), date(2026, 12, 29))
        self.assertEqual(reports.parse_date("ngawur", today), today)
        self.assertEqual(reports.parse_date("2030-01-01", today), today)

    def test_build_dan_csv(self):
        self.clock.t += 24 * 3600
        self.an.daily_summary()
        report = reports.build_report(CAM, date(2026, 12, 29), FakeManager(self.an), violations={})
        self.assertTrue(report["has_data"])
        self.assertEqual((report["total"], report["side_a"], report["side_b"]), (13, 10, 3))
        self.assertIn("08.00–09.00", report["peak_text"])
        self.assertEqual(report["speed_avg"], "50,0 km/j")
        self.assertEqual(sum(h["total"] for h in report["hours"]), 12)  # jam 8 dan 17 saja dari keranjang uji
        csv_text = reports.to_csv(report)
        self.assertIn("Laporan harian;Simpang Uji;2026-12-29", csv_text)
        self.assertIn("Mobil;7;2;9", csv_text)
        self.assertIn("08:00;8;", csv_text)

    def test_tanpa_pipeline_tanpa_data(self):
        report = reports.build_report(CAM, date(2026, 12, 29), SimpleNamespace(get=lambda c: None), violations={})
        self.assertIsNone(report["summary"])
        self.assertFalse(report["has_data"])
        self.assertIn("Tidak ada data", reports.to_csv(report))


class ReportViewTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        registry.configure(Path(self.tmp.name) / "cameras.json")
        self.client.force_login(get_user_model().objects.create_user("pengamat", password="Sandi-Uji-123"))

    def test_wajib_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("dashboard:report")).status_code, 302)

    def test_tanpa_kamera(self):
        r = self.client.get(reverse("dashboard:report"))
        self.assertContains(r, "Belum ada kamera")
        self.assertEqual(self.client.get(reverse("dashboard:report_csv")).status_code, 404)

    def test_halaman_dan_csv_dengan_kamera(self):
        registry.get_store().add(name="Simpang Uji", source_url="rtsp://10.0.0.5/live", dir_a="Utara", dir_b="Selatan", speed_limit=60)
        r = self.client.get(reverse("dashboard:report"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Tidak ada data lalu lintas")
        self.assertContains(r, "Simpang Uji")
        r = self.client.get(reverse("dashboard:report"), {"tanggal": "bukan-tanggal"})
        self.assertEqual(r.status_code, 200)
        r = self.client.get(reverse("dashboard:report_csv"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r["Content-Disposition"])


class ReportPageWithDataTests(ReportViewTests):
    def test_halaman_berisi_angka(self):
        from unittest import mock

        cam = registry.get_store().add(name="Simpang Uji", source_url="rtsp://10.0.0.5/live", dir_a="Utara", dir_b="Selatan", speed_limit=60)
        clock = Clock()
        an = filled(clock)
        clock.t += 24 * 3600
        an.daily_summary()
        fake = SimpleNamespace(get=lambda code: SimpleNamespace(analyzer=an))
        with mock.patch.object(reports, "get_detection_manager", return_value=fake):
            r = self.client.get(reverse("dashboard:report"), {"kamera": cam.id, "tanggal": "2026-12-29"})
            csv = self.client.get(reverse("dashboard:report_csv"), {"kamera": cam.id, "tanggal": "2026-12-29"})
        self.assertContains(r, "Jumlah kendaraan per jam")
        self.assertContains(r, "08.00–09.00")
        self.assertContains(r, "50,0 km/j")
        self.assertContains(r, "Selasa, 29 Desember 2026")
        self.assertIn("Mobil;7;2;9", csv.content.decode())
