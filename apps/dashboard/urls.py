from django.urls import path

from .views import accounts, admin_panel, cameras, clips, pages, panels, reports
from .views.landing import pages as landing
from .views.verifier import queue as verifier

app_name = "dashboard"

urlpatterns = [
    # Masuk / keluar (satu-satunya halaman yang boleh dibuka tanpa login)
    path("masuk/", accounts.login_view, name="login"),
    path("keluar/", accounts.logout_view, name="logout"),
    path("klip/<int:vid>/", clips.clip, name="clip"),
    path("klip/<int:vid>/gambar/", clips.thumb, name="clip_thumb"),
    # Verifikator (folder terpisah: views/verifier, templates/verifier, static/*/verifier)
    path("verifikasi/", verifier.queue, name="verifier"),
    path("verifikasi/<int:vid>/klip/", verifier.clip, name="verifier_clip"),
    path("verifikasi/<int:vid>/gambar/", verifier.thumb, name="verifier_thumb"),
    path("verifikasi/<int:vid>/putusan/", verifier.verify, name="verifier_verify"),
    # Landing page publik (folder terpisah: views/landing, templates/landing, static/*/landing)
    path("", landing.index, name="landing"),
    path("publik/kamera/", landing.camera_list, name="landing_cameras"),
    path("publik/kamera/<slug:code>/live.mjpg", landing.stream, name="landing_stream"),
    path("publik/kamera/<slug:code>/frame.jpg", landing.frame, name="landing_frame"),
    # Dashboard (butuh login)
    path("dashboard/", pages.index, name="index"),
    # Laporan harian
    path("laporan/", reports.daily, name="report"),
    path("laporan/unduh.csv", reports.daily_csv, name="report_csv"),
    # Potongan HTML per panel (dipakai JS untuk pembaruan berkala)
    path("panels/<slug:name>/", panels.panel, name="panel"),
    # Kelola kamera
    path("cameras/probe/", cameras.probe, name="camera_probe"),
    path("cameras/add/", cameras.add, name="camera_add"),
    path("cameras/<slug:code>/stream.mjpg", cameras.stream, name="camera_stream"),
    path("cameras/<slug:code>/snapshot.jpg", cameras.snapshot, name="camera_snapshot"),
    path("cameras/<slug:code>/reconnect/", cameras.reconnect, name="camera_reconnect"),
    path("cameras/<slug:code>/location/", cameras.location, name="camera_location"),
    path("cameras/<slug:code>/calibration/", cameras.calibration, name="camera_calibration"),
    path("cameras/<slug:code>/delete/", cameras.delete, name="camera_delete"),
    # Panel admin (pengaturan model, deteksi, stream, kamera)
    path("pengaturan/", admin_panel.panel, name="admin_panel"),
    path("pengaturan/akun/<int:uid>/peran/", accounts.account_role, name="admin_account_role"),
    path("pengaturan/akun/tambah/", accounts.account_add, name="admin_account_add"),
    path("pengaturan/akun/<int:uid>/sandi/", accounts.account_password, name="admin_account_password"),
    path("pengaturan/akun/<int:uid>/aktif/", accounts.account_toggle, name="admin_account_toggle"),
    path("pengaturan/akun/<int:uid>/hapus/", accounts.account_delete, name="admin_account_delete"),
    path("pengaturan/simpan/", admin_panel.save, name="admin_save"),
    path("pengaturan/bawaan/", admin_panel.reset, name="admin_reset"),
    path("pengaturan/kamera/", admin_panel.cameras_fragment, name="admin_cameras"),
    path("pengaturan/kamera/<slug:code>/kalibrasi/", admin_panel.calibration_page, name="admin_calibration"),
    path("pengaturan/kamera/<slug:code>/zona/", admin_panel.zone_stats, name="admin_zone_stats"),
    path("pengaturan/kamera/<slug:code>/mulai-ulang/", admin_panel.camera_restart, name="admin_camera_restart"),
    path("pengaturan/kamera/<slug:code>/reset-hitungan/", admin_panel.camera_reset_counts, name="admin_camera_reset"),
    path("pengaturan/rekaman/<int:rec_id>/berkas/", admin_panel.recording_file, name="admin_recording_file"),
    path("pengaturan/rekaman/<int:rec_id>/hapus/", admin_panel.recording_delete, name="admin_recording_delete"),
    path("pengaturan/pelanggaran/<int:vid>/klip/", admin_panel.violation_clip, name="admin_violation_clip"),
    path("pengaturan/pelanggaran/<int:vid>/gambar/", admin_panel.violation_thumb, name="admin_violation_thumb"),
    path("pengaturan/pelanggaran/<int:vid>/verifikasi/", admin_panel.violation_verify, name="admin_violation_verify"),
    path("pengaturan/pelanggaran/<int:vid>/hapus/", admin_panel.violation_delete, name="admin_violation_delete"),
    path("pengaturan/model/unggah/", admin_panel.model_upload, name="admin_model_upload"),
    path("pengaturan/model/<str:name>/uji/", admin_panel.model_test, name="admin_model_test"),
    path("pengaturan/model/<str:name>/pakai/", admin_panel.model_use, name="admin_model_use"),
    path("pengaturan/model/<str:name>/hapus/", admin_panel.model_delete, name="admin_model_delete"),
]
