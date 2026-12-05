"""Pemetaan path relatif <-> absolut di dalam folder rekaman (dipakai semua penyimpanan)."""
import os
from pathlib import Path


class RootedPaths:
    root: Path

    def _size(self, rel):
        try:
            return os.path.getsize(self.root / rel)
        except OSError:
            return 0

    def full_path(self, rel):
        """Path absolut di dalam folder rekaman; ValueError bila keluar dari folder."""
        path = (self.root / rel).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("Path di luar folder rekaman.")
        return path

    def relative(self, actual, default):
        """Path relatif (gaya POSIX) dari berkas yang benar-benar ditulis; `default` bila di luar folder."""
        try:
            return Path(actual).resolve().relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return default
