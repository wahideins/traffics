from django.apps import AppConfig


class DashboardConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.dashboard"
    verbose_name = "Dashboard lalu lintas"

    def ready(self):
        from django.conf import settings

        from .detection import manager as detection_manager
        from .detection.state_store import DbSlot
        from .recording import manager as recording_manager
        from .services import app_settings, registry
        from .services.camera_store_db import DbCameraStore

        # Tidak ada akses basis data di sini (belum tentu sudah di-migrate); semua malas.
        registry.configure(DbCameraStore())
        app_settings.configure(app_settings.DbSettingsStore(settings.MODELS_DIR))
        detection_manager.set_state_factory(DbSlot)
        recording_manager.configure(settings.RECORDINGS_DIR)

        # Kamera berdeteksi dihidupkan sejak server berjalan agar penghitungan tak bergantung penonton.
        # `runserver` memakai proses induk + proses anak (reloader): hanya anak (RUN_MAIN) yang menyalakan.
        import os
        import sys
        import threading

        if len(sys.argv) > 1 and sys.argv[1] == "runserver":
            if os.environ.get("RUN_MAIN") == "true" or "--noreload" in sys.argv:
                from . import runtime

                # Di thread terpisah: ready() tidak boleh membuka koneksi basis data.
                threading.Timer(1.5, runtime.start_all).start()
