"""Indeks rekaman dan pelanggaran di basis data (MySQL) lewat ORM Django.

Antarmuka sama dengan RecordingStore/ViolationStore (SQLite, store.py/violations.py, dipakai uji).
Berkas video tetap di disk di bawah `root`.
"""
from pathlib import Path

from ..services.dbutil import db_op
from .paths import RootedPaths
from .violations import NOTE_MAX, VERIFICATIONS

REC_COLUMNS = ("id", "camera", "started_at", "ended_at", "duration", "frames", "size_bytes", "path",
               "width", "height", "fps", "codec", "status")
VIO_COLUMNS = ("id", "camera", "t", "type", "detail", "lane", "severity", "speed", "cls", "clip_path",
               "thumb_path", "clip_bytes", "status", "verification", "verified_at", "verified_note", "verified_by")


class DbRecordingStore(RootedPaths):
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._recovered = False

    def close(self):
        pass

    @db_op
    def recover(self):
        """Rekaman yang masih 'recording' berarti server mati mendadak: tandai dan hitung ukurannya."""
        from ..models import Recording

        for rec in Recording.objects.filter(status="recording"):
            rec.status, rec.size_bytes = "interrupted", self._size(rec.path)
            rec.ended_at = rec.ended_at or rec.started_at
            rec.save(update_fields=["status", "size_bytes", "ended_at"])
        self._recovered = True

    # --- tulis ------------------------------------------------------------
    @db_op
    def start(self, camera, started_at, rel_path, width, height, fps, codec):
        from ..models import Recording

        return Recording.objects.create(camera=camera, started_at=started_at, path=rel_path,
                                        width=width, height=height, fps=fps, codec=codec).id

    @db_op
    def finish(self, rec_id, ended_at, frames, status="done"):
        from ..models import Recording

        rec = Recording.objects.filter(id=rec_id).first()
        if rec is None:
            return
        fps = rec.fps or 1.0
        Recording.objects.filter(id=rec_id).update(
            ended_at=ended_at, frames=frames, duration=frames / fps, size_bytes=self._size(rec.path), status=status)

    @db_op
    def delete(self, rec_id):
        """Hapus baris dan berkasnya. True bila ada yang dihapus."""
        from ..models import Recording

        rec = Recording.objects.filter(id=rec_id).first()
        if rec is None or rec.status == "recording":
            return False
        Recording.objects.filter(id=rec_id).delete()
        try:
            self.full_path(rec.path).unlink()
        except (OSError, ValueError):
            pass
        return True

    def delete_camera(self, camera):
        for rec in self.list(camera=camera, limit=100000):
            self.delete(rec["id"])

    def enforce_limit(self, max_bytes):
        """Hapus rekaman selesai tertua sampai total <= max_bytes. Kembalikan jumlah yang dihapus."""
        from ..models import Recording

        if max_bytes <= 0:
            return 0
        removed = 0
        while self.total_bytes() > max_bytes:
            oldest = db_op(lambda: Recording.objects.exclude(status="recording").order_by("started_at").first())()
            if oldest is None or not self.delete(oldest.id):
                break
            removed += 1
        return removed

    # --- baca -------------------------------------------------------------
    @db_op
    def list(self, camera=None, limit=50, offset=0):
        from ..models import Recording

        qs = Recording.objects.all()
        if camera:
            qs = qs.filter(camera=camera)
        out = []
        for item in qs.order_by("-started_at").values(*REC_COLUMNS)[int(offset): int(offset) + int(limit)]:
            if item["status"] == "recording":
                item["size_bytes"] = self._size(item["path"])
            out.append(item)
        return out

    @db_op
    def get(self, rec_id):
        from ..models import Recording

        return Recording.objects.filter(id=rec_id).values(*REC_COLUMNS).first()

    @db_op
    def count(self, camera=None):
        from ..models import Recording

        qs = Recording.objects.filter(camera=camera) if camera else Recording.objects.all()
        return qs.count()

    @db_op
    def total_bytes(self):
        from django.db.models import Sum

        from ..models import Recording

        done = Recording.objects.exclude(status="recording").aggregate(n=Sum("size_bytes"))["n"] or 0
        live = Recording.objects.filter(status="recording").values_list("path", flat=True)
        return done + sum(self._size(p) for p in live)


class DbViolationStore:
    def __init__(self, store):
        self._s = store

    @db_op
    def recover(self):
        """Klip yang belum selesai saat server mati tak akan pernah selesai."""
        from ..models import Violation

        Violation.objects.filter(status="pending").update(status="failed")

    @db_op
    def add(self, camera, info):
        from ..models import Violation

        return Violation.objects.create(
            camera=camera, t=info["t"], type=info["type"], detail=(info.get("detail") or "")[:255],
            lane=(info.get("lane") or "")[:100], severity=info.get("severity", "low"),
            speed=info.get("speed"), cls=(info.get("cls") or "")[:32]).id

    @db_op
    def set_clip(self, ids, clip_rel, thumb_rel, status):
        from ..models import Violation

        size = 0
        if clip_rel:
            try:
                import os

                size = os.path.getsize(self._s.full_path(clip_rel))
            except (OSError, ValueError):
                size = 0
        Violation.objects.filter(id__in=list(ids)).update(
            clip_path=clip_rel, thumb_path=thumb_rel, clip_bytes=size, status=status)

    @db_op
    def get(self, vid):
        from ..models import Violation

        return Violation.objects.filter(id=vid).values(*VIO_COLUMNS).first()

    @db_op
    def list(self, camera=None, type_=None, verification=None, limit=50, offset=0):
        from ..models import Violation

        qs = Violation.objects.all()
        if camera:
            qs = qs.filter(camera=camera)
        if type_:
            qs = qs.filter(type=type_)
        if verification:
            qs = qs.filter(verification=verification)
        return list(qs.order_by("-t").values(*VIO_COLUMNS)[int(offset): int(offset) + int(limit)])

    @db_op
    def count(self, camera=None, type_=None, verification=None):
        from ..models import Violation

        qs = Violation.objects.all()
        if camera:
            qs = qs.filter(camera=camera)
        if type_:
            qs = qs.filter(type=type_)
        if verification:
            qs = qs.filter(verification=verification)
        return qs.count()

    @db_op
    def total_bytes(self):
        """Ukuran klip unik (satu berkas bisa dipakai beberapa pelanggaran yang berdekatan)."""
        from ..models import Violation

        rows = Violation.objects.exclude(clip_path__isnull=True).values_list("clip_path", "clip_bytes")
        return sum(dict(rows).values())

    @db_op
    def delete(self, vid):
        """Hapus catatan; berkas klip ikut dihapus bila tak dipakai catatan lain."""
        from ..models import Violation

        row = Violation.objects.filter(id=vid).values("clip_path", "thumb_path", "status").first()
        if row is None or row["status"] == "pending":
            return False
        Violation.objects.filter(id=vid).delete()
        shared = row["clip_path"] and Violation.objects.filter(clip_path=row["clip_path"]).exists()
        if not shared:
            for rel in (row["clip_path"], row["thumb_path"]):
                if rel:
                    try:
                        self._s.full_path(rel).unlink()
                    except (OSError, ValueError):
                        pass
        return True

    def enforce_limit(self, max_bytes):
        """Hapus klip tertua dulu; 'salah deteksi' lebih dulu, lalu belum diverifikasi, terverifikasi terakhir."""
        from django.db.models import Case, IntegerField, Value, When

        from ..models import Violation

        if max_bytes <= 0:
            return 0
        removed = 0
        while self.total_bytes() > max_bytes:
            row = db_op(lambda: Violation.objects.exclude(status="pending").exclude(clip_path__isnull=True).annotate(
                rank=Case(When(verification="rejected", then=Value(0)), When(verification="unverified", then=Value(1)),
                          default=Value(2), output_field=IntegerField())).order_by("rank", "t").first())()
            if row is None or not self.delete(row.id):
                break
            removed += 1
        return removed

    @db_op
    def verify(self, vid, decision, note="", now=None, by=""):
        """Tandai hasil pemeriksaan manual. decision: confirmed | rejected | unverified (reset)."""
        import time

        from ..models import Violation

        if decision not in VERIFICATIONS:
            raise ValueError("Keputusan tidak dikenal.")
        note = (note or "").strip()[:NOTE_MAX]
        updated = Violation.objects.filter(id=vid).exclude(status="pending").update(
            verification=decision,
            verified_at=None if decision == "unverified" else (now or time.time()),
            verified_note="" if decision == "unverified" else note,
            verified_by="" if decision == "unverified" else (by or "")[:150])
        return updated > 0

    @db_op
    def counts_by_verification(self):
        from django.db.models import Count

        from ..models import Violation

        out = {v: 0 for v in VERIFICATIONS}
        for row in Violation.objects.values("verification").annotate(n=Count("id")):
            out[row["verification"]] = row["n"]
        return out
