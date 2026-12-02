"""Versi aset statis untuk pembatal-cache (?v=...): berubah otomatis tiap berkas statis diubah."""
from pathlib import Path

_STATIC = Path(__file__).resolve().parent.parent / "static"


def _version():
    try:
        return int(max((p.stat().st_mtime for p in _STATIC.rglob("*") if p.is_file()), default=0))
    except OSError:
        return 0


ASSET_V = _version()


def assets(request):
    return {"ASSET_V": ASSET_V}
