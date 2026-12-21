"""Tes view (butuh Django): halaman penuh, semua panel, empty state, dan klip pelanggaran."""
import re
import tempfile
import time
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.dashboard.recording import get_recording_manager
from apps.dashboard.services import registry
from apps.dashboard.views.panels import PANEL_TEMPLATES

ADD = dict(name="Simpang Uji", source_url="rtsp://10.0.0.5/live", dir_a="Utara", dir_b="Selatan", speed_limit=60)


class Base(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        registry.configure(Path(self.tmp.name) / "cameras.json")
        self.client.force_login(get_user_model().objects.create_user("pengamat", password="Sandi-Uji-123"))


class EmptyStateTests(Base):
    def test_tanpa_kamera_tampil_ajakan(self):
        response = self.client.get(reverse("dashboard:index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Belum ada kamera")
        self.assertNotContains(response, 'data-panel="flow_status"')

    def test_panel_tanpa_kamera_204_kecuali_tab(self):
        self.assertEqual(self.client.get(reverse("dashboard:panel", args=["flow_status"])).status_code, 204)
        self.assertEqual(self.client.get(reverse("dashboard:panel", args=["camera_tabs"])).status_code, 200)

    def test_tidak_ada_sisa_demo(self):
        html = self.client.get(reverse("dashboard:index")).content.decode().lower()
        self.assertNotIn("simulasi", html)
        self.assertNotIn("demo", html)


class IndexViewTests(Base):
    def setUp(self):
        super().setUp()
        registry.get_store().add(**ADD)

    def test_halaman_utama_ok(self):
        response = self.client.get(reverse("dashboard:index"))
        self.assertContains(response, 'data-panel="flow_status"')
        self.assertContains(response, 'data-panel="violation_clips"')
        self.assertContains(response, "data-clip-player")
        self.assertNotContains(response, "simulasi")

    def test_parameter_dipakai_dan_tidak_valid_jatuh_ke_default(self):
        r = self.client.get(reverse("dashboard:index"), {"camera": "CAM-01", "range": "24h"})
        self.assertContains(r, 'data-initial-range="24h"')
        r = self.client.get(reverse("dashboard:index"), {"camera": "x", "range": "y"})
        self.assertContains(r, 'data-initial-camera="CAM-01"')
        self.assertContains(r, 'data-initial-range="15m"')

    def test_tidak_ada_desimal_berkoma_di_style(self):
        html = self.client.get(reverse("dashboard:index")).content.decode()
        for style in re.findall(r'style="([^"]*)"', html):
            self.assertNotRegex(style, r"\d,\d", msg=style)


class PanelViewTests(Base):
    def setUp(self):
        super().setUp()
        registry.get_store().add(**ADD)

    def test_semua_panel_mengembalikan_html_dengan_atribut_data_panel(self):
        for name in PANEL_TEMPLATES:
            with self.subTest(panel=name):
                response = self.client.get(reverse("dashboard:panel", args=[name]))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'data-panel="{name}"')

    def test_panel_tidak_dikenal_404(self):
        self.assertEqual(self.client.get(reverse("dashboard:panel", args=["tidak_ada"])).status_code, 404)

    def test_panel_tidak_di_cache(self):
        self.assertIn("no-store", self.client.get(reverse("dashboard:panel", args=["flow_status"]))["Cache-Control"])

    def test_metode_selain_get_ditolak(self):
        self.assertEqual(self.client.post(reverse("dashboard:panel", args=["flow_status"])).status_code, 405)


class ClipTests(Base):
    """Klip pelanggaran tampil di dashboard dan bisa diputar pengguna biasa."""

    def setUp(self):
        super().setUp()
        registry.get_store().add(**ADD)
        self.vs = get_recording_manager().violations
        self.t = time.time()
        self.vid = self.vs.add("CAM-01", {"t": self.t, "type": "speed", "detail": "Motor 82 km/j", "lane": "Arah A", "severity": "high"})
        self.addCleanup(self.vs.delete, self.vid)

    def _ready(self):
        store = get_recording_manager().store
        rel = "uji-klip.mp4"
        store.full_path(rel).parent.mkdir(parents=True, exist_ok=True)
        store.full_path(rel).write_bytes(b"0123456789")
        self.vs.set_clip([self.vid], rel, None, "ready")
        self.addCleanup(lambda: store.full_path(rel).unlink(missing_ok=True))

    def test_klip_belum_jadi_tidak_tampil(self):
        html = self.client.get(reverse("dashboard:panel", args=["violation_clips"])).content.decode()
        self.assertNotIn("data-open-clip", html)
        self.assertEqual(self.client.get(reverse("dashboard:clip", args=[self.vid])).status_code, 404)

    def test_klip_jadi_tampil_di_panel_dan_bisa_diputar(self):
        self._ready()
        html = self.client.get(reverse("dashboard:panel", args=["violation_clips"])).content.decode()
        self.assertIn(reverse("dashboard:clip", args=[self.vid]), html)
        response = self.client.get(reverse("dashboard:clip", args=[self.vid]), HTTP_RANGE="bytes=2-5")
        self.assertEqual(response.status_code, 206)
        self.assertEqual(b"".join(response.streaming_content), b"2345")

    def test_klip_perlu_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("dashboard:clip", args=[self.vid])).status_code, 302)

    def test_kejadian_dicocokkan_dengan_klip(self):
        from apps.dashboard.services.clips import attach_clips

        self._ready()
        events = [{"type": "speed", "t": self.t}, {"type": "wrong", "t": self.t}, {"type": "macet", "t": self.t}]
        attach_clips("CAM-01", events)
        self.assertEqual(events[0]["clip_id"], self.vid)
        self.assertIsNone(events[1]["clip_id"])
        self.assertNotIn("clip_id", events[2])
