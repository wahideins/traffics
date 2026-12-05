"""Pindahkan data versi lama (berkas JSON dan SQLite di data/) ke basis data.

    python manage.py import_data_lama            # impor yang belum ada
    python manage.py import_data_lama --dry-run  # hanya tampilkan jumlahnya

Aman dijalankan berulang: data yang sudah ada dilewati. Berkas lama tidak dihapus.
"""
import json
import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.dashboard.models import AppConfig, Camera, CameraState, Recording, Violation
from apps.dashboard.services.app_settings import SETTINGS_VERSION, SettingsStore
from apps.dashboard.services.camera_store import CameraStore


class Command(BaseCommand):
    help = "Impor kamera, pengaturan, keadaan analitik, rekaman, dan pelanggaran dari berkas lama."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Hitung saja, jangan menulis.")

    def handle(self, *args, dry_run=False, **options):
        counts = {
            "kamera": self._cameras(dry_run),
            "pengaturan": self._settings(dry_run),
            "keadaan analitik": self._states(dry_run),
        }
        rec, vio = self._sqlite(dry_run)
        counts["rekaman"], counts["pelanggaran"] = rec, vio
        prefix = "Akan diimpor" if dry_run else "Diimpor"
        for name, n in counts.items():
            self.stdout.write(f"{prefix} {name}: {n}")

    def _cameras(self, dry):
        path = Path(settings.CAMERA_STORE_PATH)
        if not path.exists():
            return 0
        n = 0
        for cam in CameraStore(path).list():
            if Camera.objects.filter(code=cam.id).exists():
                continue
            n += 1
            if not dry:
                Camera.objects.create(
                    code=cam.id, name=cam.name, short=cam.short, source_url=cam.source_url,
                    speed_limit=cam.speed_limit, dir_a=cam.dir_a, dir_b=cam.dir_b,
                    created_at=cam.created_at, calibration=cam.calibration or {})
        return n

    def _settings(self, dry):
        path = Path(settings.SETTINGS_PATH)
        if not path.exists() or AppConfig.objects.filter(key="overrides").exists():
            return 0
        values = SettingsStore(path, settings.MODELS_DIR).overrides()
        if values and not dry:
            AppConfig.objects.create(key="overrides", value={"version": SETTINGS_VERSION, "values": values})
        return 1 if values else 0

    def _states(self, dry):
        folder = Path(settings.STATE_DIR)
        if not folder.is_dir():
            return 0
        n = 0
        for file in sorted(folder.glob("*.json")):
            if CameraState.objects.filter(code=file.stem).exists():
                continue
            try:
                data = json.loads(file.read_text())
            except (OSError, ValueError):
                self.stderr.write(f"Dilewati (tidak terbaca): {file.name}")
                continue
            n += 1
            if not dry:
                CameraState.objects.create(code=file.stem, data=data)
        return n

    def _sqlite(self, dry):
        path = Path(settings.RECORDINGS_DB)
        if not path.exists():
            return 0, 0
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        rec = vio = 0
        try:
            for r in con.execute("SELECT * FROM recordings ORDER BY id"):
                if Recording.objects.filter(camera=r["camera"], started_at=r["started_at"], path=r["path"]).exists():
                    continue
                rec += 1
                if not dry:
                    status = "interrupted" if r["status"] == "recording" else r["status"]
                    Recording.objects.create(
                        camera=r["camera"], started_at=r["started_at"], ended_at=r["ended_at"], duration=r["duration"],
                        frames=r["frames"], size_bytes=r["size_bytes"], path=r["path"], width=r["width"],
                        height=r["height"], fps=r["fps"], codec=r["codec"], status=status)
            have = {c[1] for c in con.execute("PRAGMA table_info(violations)")}
            if have:
                for r in con.execute("SELECT * FROM violations ORDER BY id"):
                    if Violation.objects.filter(camera=r["camera"], t=r["t"], type=r["type"]).exists():
                        continue
                    vio += 1
                    if not dry:
                        extra = {}
                        if "verification" in have:
                            extra = {"verification": r["verification"], "verified_at": r["verified_at"],
                                     "verified_note": r["verified_note"]}
                        Violation.objects.create(
                            camera=r["camera"], t=r["t"], type=r["type"], detail=r["detail"], lane=r["lane"],
                            severity=r["severity"], speed=r["speed"], cls=r["cls"], clip_path=r["clip_path"],
                            thumb_path=r["thumb_path"], clip_bytes=r["clip_bytes"],
                            status="failed" if r["status"] == "pending" else r["status"], **extra)
        finally:
            con.close()
        return rec, vio
