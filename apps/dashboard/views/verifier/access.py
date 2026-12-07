from functools import wraps

from django.http import JsonResponse
from django.shortcuts import render

from ...services.verifier.access import is_verifier


def verifier_only(view):
    """Hanya verifikator atau admin. Yang belum masuk sudah dialihkan middleware login."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if is_verifier(request.user):
            return view(request, *args, **kwargs)
        wants_json = request.method != "GET" or request.headers.get("Accept", "").startswith("application/json")
        if wants_json:
            return JsonResponse({"ok": False, "message": "Akses ditolak: butuh akun verifikator."}, status=403)
        return render(request, "verifier/forbidden.html", status=403)

    return wrapper
