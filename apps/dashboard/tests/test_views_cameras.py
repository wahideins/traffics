"""Tes view kamera (butuh Django). Memakai folder sementara untuk penyimpanan kamera."""
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.dashboard.services import registry

RTSP = "rtsp://10.0.0.5:554/live"


class CameraViewTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        registry.configure(Path(self.tmp.name) / "cameras.json")
        User = get_user_model()
        self.admin = User.objects.create_superuser("admin-uji", password="Sandi-Uji-123")
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.admin)
        self.token = self._token()

    def tearDown(self):
        self.tmp.cleanup()

    def _token(self):
        response = self.client.get(reverse("dashboard:index"))
        return response.cookies["csrftoken"].value

    def _post(self, name, data=None, **kwargs):
        return self.client.post(reverse(name, **kwargs), data or {}, HTTP_X_CSRFTOKEN=self.token)

    def _add(self, **over):
        data = {"name": "Simpang Uji", "rtsp_url": RTSP, "username": "admin", "password": "rahasia-123"}
        data.update(over)
        return self._post("dashboard:camera_add", data)

    def test_post_tanpa_csrf_ditolak(self):
        response = self.client.post(reverse("dashboard:camera_add"), {"name": "x"})
        self.assertEqual(response.status_code, 403)

    def test_tambah_valid(self):
        response = self._add()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ok": True, "code": "CAM-04"})

    def test_tambah_tidak_valid_mengembalikan_galat_per_kolom(self):
        response = self._add(name="", rtsp_url="http://x")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.json()["errors"]), {"name", "rtsp_url"})

    def test_sandi_tidak_pernah_muncul_di_html(self):
        self._add()
        for url in (
            reverse("dashboard:index") + "?camera=CAM-04",
            reverse("dashboard:panel", kwargs={"name": "camera_feed"}) + "?camera=CAM-04",
            reverse("dashboard:panel", kwargs={"name": "feed_hud"}) + "?camera=CAM-04",
        ):
            html = self.client.get(url).content.decode()
            self.assertNotIn("rahasia-123", html, msg=url)
            self.assertIn("CAM-04", html)

    def test_tab_kamera_memuat_kamera_baru(self):
        self._add()
        html = self.client.get(reverse("dashboard:panel", kwargs={"name": "camera_tabs"})).content.decode()
        self.assertIn('data-camera="CAM-04"', html)

    def test_hapus(self):
        self._add()
        self.assertEqual(self._post("dashboard:camera_delete", kwargs={"code": "CAM-04"}).status_code, 200)
        self.assertEqual(self._post("dashboard:camera_delete", kwargs={"code": "CAM-04"}).status_code, 404)

    def test_kamera_demo_tidak_bisa_dihapus_atau_distream(self):
        self.assertEqual(self._post("dashboard:camera_delete", kwargs={"code": "CAM-01"}).status_code, 404)
        self.assertEqual(self.client.get(reverse("dashboard:camera_stream", kwargs={"code": "CAM-01"})).status_code, 404)

    def test_stream_kamera_tak_dikenal_404(self):
        self.assertEqual(self.client.get(reverse("dashboard:camera_stream", kwargs={"code": "CAM-99"})).status_code, 404)

    def test_snapshot_tanpa_frame_503(self):
        self._add()
        self.assertEqual(self.client.get(reverse("dashboard:camera_snapshot", kwargs={"code": "CAM-04"})).status_code, 503)

    def test_probe_menolak_host_berbahaya_tanpa_koneksi(self):
        response = self._post("dashboard:camera_probe", {"rtsp_url": "rtsp://169.254.169.254/x"})
        self.assertIn("rtsp_url", response.json()["errors"])


class CalibrationViewTests(CameraViewTests):
    """Mewarisi setUp/_add; (kelas induk ikut dijalankan ulang, murah)."""

    CAL = {"axis": [[0.1, 0.7], [0.9, 0.7]], "median": [0.5, 0.5], "line_pos": 0.5,
           "ref": [[0.2, 0.9], [0.7, 0.9]], "ref_m": "25"}

    def _cal(self, data, code="CAM-04"):
        import json

        return self.client.post(
            reverse("dashboard:camera_calibration", kwargs={"code": code}),
            json.dumps(data), content_type="application/json", HTTP_X_CSRFTOKEN=self.token,
        )

    def test_simpan_kalibrasi_valid(self):
        self._add()
        self.assertEqual(self._cal(self.CAL).json(), {"ok": True})
        self.assertEqual(registry.get_live_camera("CAM-04").calibration["ref_m"], 25.0)

    def test_kalibrasi_tidak_valid_400_dengan_galat(self):
        self._add()
        response = self._cal({"axis": [[0.1, 0.5], [0.11, 0.5]]})
        self.assertEqual(response.status_code, 400)
        self.assertIn("axis", response.json()["errors"])

    def test_kalibrasi_kamera_demo_404(self):
        self.assertEqual(self._cal(self.CAL, code="CAM-01").status_code, 404)

    def test_panel_detection_notice_ada_untuk_kamera_rtsp(self):
        self._add()
        response = self.client.get(reverse("dashboard:panel", kwargs={"name": "detection_notice"}) + "?camera=CAM-04")
        self.assertContains(response, 'data-panel="detection_notice"')
        self.assertContains(response, "Deteksi belum aktif")  # tanpa TRAFFICSENSE_MODEL pada tes


class AdminGateTests(CameraViewTests):
    """Login wajib; halaman Pengaturan dan aksi kamera hanya untuk admin."""

    def _anon(self):
        self.client = Client(enforce_csrf_checks=True)
        self.token = self._token()

    def _as_user(self):
        user = get_user_model().objects.create_user("biasa", password="Sandi-Uji-123")
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(user)
        self.token = self._token()

    def test_dashboard_redirect_ke_login_tanpa_sesi(self):
        self.client = Client()
        response = self.client.get(reverse("dashboard:index"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(reverse("dashboard:login")))

    def test_skrip_tanpa_sesi_dapat_401_json(self):
        self.client = Client()
        response = self.client.get(reverse("dashboard:panel", kwargs={"name": "detection_notice"}), HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 401)
        self.assertFalse(response.json()["ok"])

    def test_login_benar_dan_salah(self):
        self.client = Client()
        bad = self.client.post(reverse("dashboard:login"), {"username": "admin-uji", "password": "salah"})
        self.assertEqual(bad.status_code, 401)
        ok = self.client.post(reverse("dashboard:login"), {"username": "admin-uji", "password": "Sandi-Uji-123"})
        self.assertEqual(ok.status_code, 302)
        self.assertEqual(self.client.get(reverse("dashboard:index")).status_code, 200)

    def test_next_eksternal_diabaikan(self):
        self.client = Client()
        ok = self.client.post(reverse("dashboard:login"), {"username": "admin-uji", "password": "Sandi-Uji-123", "next": "https://jahat.example/"})
        self.assertEqual(ok.status_code, 302)
        self.assertNotIn("jahat", ok["Location"])

    def test_pengguna_biasa_boleh_dashboard_tapi_tidak_pengaturan(self):
        self._as_user()
        self.assertEqual(self.client.get(reverse("dashboard:index")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:admin_panel")).status_code, 403)
        self.assertEqual(self._add().status_code, 403)

    def test_admin_boleh_pengaturan_dan_tambah(self):
        self.assertEqual(self.client.get(reverse("dashboard:admin_panel")).status_code, 200)
        self.assertEqual(self._add().status_code, 200)

    def test_keluar_mengakhiri_sesi(self):
        self.assertEqual(self._post("dashboard:logout").status_code, 302)
        self.assertEqual(self.client.get(reverse("dashboard:index")).status_code, 302)


class AccountAdminTests(CameraViewTests):
    def _new(self, **over):
        data = {"username": "petugas1", "password": "Rahasia-Kuat-77", "password2": "Rahasia-Kuat-77"}
        data.update(over)
        return self._post("dashboard:admin_account_add", data)

    def test_tambah_akun_lalu_bisa_login(self):
        self.assertEqual(self._new().status_code, 200)
        user = get_user_model().objects.get(username="petugas1")
        self.assertFalse(user.is_staff or user.is_superuser)
        other = Client()
        self.assertEqual(other.post(reverse("dashboard:login"), {"username": "petugas1", "password": "Rahasia-Kuat-77"}).status_code, 302)

    def test_validasi(self):
        self.assertEqual(self._new(password2="beda").status_code, 400)
        self.assertEqual(self._new(password="12345678", password2="12345678").status_code, 400)  # sandi umum/angka
        self._new()
        self.assertEqual(self._new().status_code, 400)  # nama ganda

    def test_ubah_sandi_nonaktifkan_hapus(self):
        self._new()
        uid = get_user_model().objects.get(username="petugas1").pk
        self.assertEqual(self._post("dashboard:admin_account_password", {"password": "Sandi-Baru-9981", "password2": "Sandi-Baru-9981"}, kwargs={"uid": uid}).status_code, 200)
        self.assertEqual(self._post("dashboard:admin_account_toggle", kwargs={"uid": uid}).status_code, 200)
        self.assertFalse(get_user_model().objects.get(pk=uid).is_active)
        self.assertEqual(self._post("dashboard:admin_account_delete", kwargs={"uid": uid}).status_code, 200)
        self.assertFalse(get_user_model().objects.filter(pk=uid).exists())

    def test_akun_admin_dan_diri_sendiri_tak_bisa_diubah(self):
        self.assertEqual(self._post("dashboard:admin_account_delete", kwargs={"uid": self.admin.pk}).status_code, 400)
        other = get_user_model().objects.create_superuser("admin2", password="Sandi-Uji-123")
        self.assertEqual(self._post("dashboard:admin_account_toggle", kwargs={"uid": other.pk}).status_code, 400)

    def test_pengguna_biasa_tak_boleh_kelola_akun(self):
        get_user_model().objects.create_user("biasa", password="Sandi-Uji-123")
        self.client = Client(enforce_csrf_checks=True)
        self.client.login(username="biasa", password="Sandi-Uji-123")
        self.token = self._token()
        self.assertEqual(self._new().status_code, 403)


class DashboardReadOnlyTests(CameraViewTests):
    def test_dashboard_tanpa_kontrol_kelola_kamera(self):
        html = self.client.get(reverse("dashboard:index")).content.decode()
        for marker in ("open-add-camera", "open-calibration", "delete-camera", "add-camera-dialog", "calibration-dialog"):
            self.assertNotIn(marker, html)
        self.assertIn(reverse("dashboard:admin_panel"), html)

    def test_halaman_pengaturan_memuat_kontrol_kamera(self):
        html = self.client.get(reverse("dashboard:admin_panel")).content.decode()
        self.assertIn("open-add-camera", html)
        self.assertIn("calibration-dialog", html)


class VerifierViewTests(CameraViewTests):
    """Halaman /verifikasi/: hanya verifikator dan admin; keputusan mencatat siapa yang memverifikasi."""

    def _login(self, username, group=False):
        from django.contrib.auth.models import Group
        user = get_user_model().objects.create_user(username, password="Sandi-Uji-123")
        if group:
            user.groups.add(Group.objects.get_or_create(name="Verifikator")[0])
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(user)
        self.token = self._token()
        return user

    def test_pengguna_biasa_ditolak(self):
        self._login("biasa")
        self.assertEqual(self.client.get(reverse("dashboard:verifier")).status_code, 403)
        self.assertEqual(self._post("dashboard:verifier_verify", {"decision": "confirmed"}, kwargs={"vid": 1}).status_code, 403)

    def test_verifikator_boleh_halaman_tapi_bukan_pengaturan(self):
        self._login("vera", group=True)
        self.assertEqual(self.client.get(reverse("dashboard:verifier")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:admin_panel")).status_code, 403)

    def test_admin_boleh_halaman_verifikasi(self):
        self.assertEqual(self.client.get(reverse("dashboard:verifier")).status_code, 200)

    def test_login_verifikator_diarahkan_ke_halaman_verifikasi(self):
        self._login("vera", group=True)
        c = Client()
        r = c.post(reverse("dashboard:login"), {"username": "vera", "password": "Sandi-Uji-123"})
        self.assertEqual(r["Location"], reverse("dashboard:verifier"))

    def test_admin_memberi_dan_mencabut_peran_verifikator(self):
        self._post("dashboard:admin_account_add", {"username": "petugas2", "password": "Rahasia-Kuat-77", "password2": "Rahasia-Kuat-77", "role": "verifier"})
        user = get_user_model().objects.get(username="petugas2")
        self.assertTrue(user.groups.filter(name="Verifikator").exists())
        self._post("dashboard:admin_account_role", kwargs={"uid": user.pk})  # balik peran
        self.assertFalse(user.groups.filter(name="Verifikator").exists())

    def test_peran_admin_tidak_bisa_diberikan_dari_formulir(self):
        self._post("dashboard:admin_account_add", {"username": "petugas3", "password": "Rahasia-Kuat-77", "password2": "Rahasia-Kuat-77", "role": "admin"})
        user = get_user_model().objects.get(username="petugas3")
        self.assertFalse(user.is_staff or user.is_superuser)


class LandingViewTests(CameraViewTests):
    """Landing page publik: tanpa login, hanya data aman, hanya kamera yang diberi lokasi."""

    def _camera(self, with_location=True):
        from apps.dashboard.services import registry
        store = registry.get_store()
        cam = store.add(name="Simpang Uji", source_url="rtsp://rahasia:sandi@10.0.0.9/stream", dir_a="A", dir_b="B", speed_limit=50)
        if with_location:
            store.update_location(cam.id, -7.78, 110.36)
        return cam

    def test_landing_terbuka_tanpa_login(self):
        self.client = Client()
        self.assertEqual(self.client.get(reverse("dashboard:landing")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:index")).status_code, 302)  # dashboard tetap butuh login

    def test_data_publik_tidak_membocorkan_url_atau_kredensial(self):
        self._camera()
        self.client = Client()
        body = self.client.get(reverse("dashboard:landing_cameras")).content.decode()
        self.assertIn("Simpang Uji", body)
        for secret in ("rahasia", "sandi", "10.0.0.9", "rtsp"):
            self.assertNotIn(secret, body)

    def test_kamera_tanpa_lokasi_tidak_tampil_dan_frame_404(self):
        cam = self._camera(with_location=False)
        self.client = Client()
        self.assertEqual(self.client.get(reverse("dashboard:landing_cameras")).json()["cameras"], [])
        self.assertEqual(self.client.get(reverse("dashboard:landing_frame", kwargs={"code": cam.id})).status_code, 404)

    def test_landing_tertutup_bila_dimatikan(self):
        from django.test import override_settings
        self._camera()
        self.client = Client()
        with override_settings(LANDING_PUBLIC=False):
            # middleware membaca pengaturan saat dibuat; buat klien baru lewat handler baru
            from config.middleware import LoginRequiredMiddleware
            mw = LoginRequiredMiddleware(lambda r: None)
            self.assertFalse(mw.landing_public)

    def test_admin_mengatur_lokasi(self):
        cam = self._camera(with_location=False)
        ok = self._post("dashboard:camera_location", {"location": "-7.78, 110.36"}, kwargs={"code": cam.id})
        self.assertEqual(ok.status_code, 200)
        bad = self._post("dashboard:camera_location", {"location": "ngawur"}, kwargs={"code": cam.id})
        self.assertEqual(bad.status_code, 400)

    def test_pengguna_biasa_tak_boleh_mengatur_lokasi(self):
        cam = self._camera(with_location=False)
        get_user_model().objects.create_user("biasa2", password="Sandi-Uji-123")
        self.client = Client(enforce_csrf_checks=True)
        self.client.login(username="biasa2", password="Sandi-Uji-123")
        self.token = self._token()
        self.assertEqual(self._post("dashboard:camera_location", {"location": "1,2"}, kwargs={"code": cam.id}).status_code, 403)

    def test_stream_publik_hanya_untuk_kamera_berlokasi(self):
        cam = self._camera(with_location=False)
        self.client = Client()
        self.assertEqual(self.client.get(reverse("dashboard:landing_stream", kwargs={"code": cam.id})).status_code, 404)
