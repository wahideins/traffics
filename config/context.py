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
    from apps.dashboard.services.verifier.access import is_verifier

    user = getattr(request, "user", None)
    return {"ASSET_V": ASSET_V, "is_verifier": bool(user and is_verifier(user))}
