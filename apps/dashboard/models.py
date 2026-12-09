"""Model data TrafficSense (MySQL). Akun memakai django.contrib.auth (tabel auth_user).

Berkas video (rekaman dan klip) tetap di disk; tabel hanya menyimpan metadatanya.
"""
from django.db import models


class Camera(models.Model):
    """Kamera tambahan (RTSP/HLS/ZoneMinder). URL berisi kredensial: jaga akses ke basis data."""

    code = models.CharField(max_length=32, primary_key=True)
    name = models.CharField(max_length=120)
    short = models.CharField(max_length=40)
    source_url = models.TextField()
    speed_limit = models.PositiveIntegerField()
    dir_a = models.CharField(max_length=100)
    dir_b = models.CharField(max_length=100)
    created_at = models.CharField(max_length=40)
    calibration = models.JSONField(default=dict, blank=True)
    lat = models.FloatField(null=True, blank=True)  # lokasi untuk peta landing
    lng = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "code"]

    def __str__(self):
        return f"{self.code} {self.name}"


class AppConfig(models.Model):
    """Pasangan kunci-nilai JSON; kunci 'overrides' menyimpan pengaturan dari panel admin."""

    key = models.CharField(max_length=64, primary_key=True)
    value = models.JSONField(default=dict)


class CameraState(models.Model):
    """Keadaan analitik per kamera (hitungan harian, dsb.) agar bertahan saat server dimulai ulang."""

    code = models.CharField(max_length=32, primary_key=True)
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)


class Recording(models.Model):
    camera = models.CharField(max_length=32)
    started_at = models.FloatField()
    ended_at = models.FloatField(null=True, blank=True)
    duration = models.FloatField(default=0)
    frames = models.PositiveIntegerField(default=0)
    size_bytes = models.BigIntegerField(default=0)
    path = models.CharField(max_length=255)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    fps = models.FloatField(null=True, blank=True)
    codec = models.CharField(max_length=16, blank=True, default="")
    status = models.CharField(max_length=16, default="recording")

    class Meta:
        indexes = [models.Index(fields=["camera", "-started_at"], name="rec_camera_time")]


class Violation(models.Model):
    camera = models.CharField(max_length=32)
    t = models.FloatField()
    type = models.CharField(max_length=16)
    detail = models.CharField(max_length=255, blank=True, default="")
    lane = models.CharField(max_length=100, blank=True, default="")
    severity = models.CharField(max_length=8, default="low")
    speed = models.FloatField(null=True, blank=True)
    cls = models.CharField(max_length=32, blank=True, default="")
    clip_path = models.CharField(max_length=255, null=True, blank=True)
    thumb_path = models.CharField(max_length=255, null=True, blank=True)
    clip_bytes = models.BigIntegerField(default=0)
    status = models.CharField(max_length=16, default="pending")
    verification = models.CharField(max_length=16, default="unverified")
    verified_at = models.FloatField(null=True, blank=True)
    verified_note = models.CharField(max_length=300, blank=True, default="")
    verified_by = models.CharField(max_length=150, blank=True, default="")

    class Meta:
        indexes = [
            models.Index(fields=["-t"], name="vio_time"),
            models.Index(fields=["camera", "-t"], name="vio_camera_time"),
        ]
