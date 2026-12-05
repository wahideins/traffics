"""Penyimpanan keadaan analitik per kamera (hitungan harian, dsb.).

Satu "slot" per kamera dengan antarmuka load()/save(data)/delete().
FileSlot dipakai uji dan impor; DbSlot (tabel CameraState di MySQL) dipakai produksi.
"""
import json
import os
import tempfile
from pathlib import Path


class FileSlot:
    def __init__(self, path):
        self.path = Path(path)

    def load(self):
        try:
            return json.loads(self.path.read_text())
        except FileNotFoundError:
            return None

    def save(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh)
        os.replace(tmp, self.path)

    def delete(self):
        try:
            self.path.unlink()
        except OSError:
            pass


class DbSlot:
    def __init__(self, code):
        self.code = code

    def load(self):
        from ..services.dbutil import db_op

        @db_op
        def run():
            from ..models import CameraState

            row = CameraState.objects.filter(code=self.code).first()
            return row.data if row else None

        return run()

    def save(self, data):
        from ..services.dbutil import db_op

        @db_op
        def run():
            from ..models import CameraState

            CameraState.objects.update_or_create(code=self.code, defaults={"data": data})

        run()

    def delete(self):
        from ..services.dbutil import db_op

        @db_op
        def run():
            from ..models import CameraState

            CameraState.objects.filter(code=self.code).delete()

        run()
