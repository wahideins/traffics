"""Berkas statis selalu divalidasi ulang oleh browser (If-Modified-Since), agar JS/CSS baru
tidak tertahan cache lama. Modul ES yang diimpor dari admin.js tidak bisa diberi ?v=, jadi ini perlu."""
from urllib.parse import urlencode

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect


class StaticRevalidateMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.prefix = settings.STATIC_URL

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/" + self.prefix.lstrip("/")):
            response["Cache-Control"] = "no-cache"
        return response


class LoginRequiredMiddleware:
    """Seluruh situs butuh login, kecuali halaman masuk, berkas statis, dan landing page publik (/ dan /publik/).

    Permintaan HTML dialihkan ke halaman masuk; permintaan yang dibuat skrip (fetch/POST, potongan panel,
    stream gambar) dijawab 401 JSON agar JS bisa mengarahkan ulang dan <img> tidak memuat halaman HTML.
    """

    SCRIPT_PREFIXES = ("/panels/", "/cameras/", "/publik/")

    def __init__(self, get_response):
        self.get_response = get_response
        self.static = "/" + settings.STATIC_URL.lstrip("/")
        self.login = settings.LOGIN_URL
        self.landing_public = getattr(settings, "LANDING_PUBLIC", False)

    def __call__(self, request):
        if request.user.is_authenticated or request.path.startswith((self.static, self.login)) or self._is_public(request):
            return self.get_response(request)
        if self._is_script(request):
            return JsonResponse({"ok": False, "message": "Sesi berakhir. Masuk lagi.", "login": self.login}, status=401)
        return redirect(f"{self.login}?{urlencode({'next': request.get_full_path()})}")

    def _is_public(self, request):
        """Landing page dan datanya (JSON + frame polos): hanya GET/HEAD."""
        if not self.landing_public or request.method not in ("GET", "HEAD"):
            return False
        return request.path == "/" or request.path.startswith("/publik/")

    def _is_script(self, request):
        return (
            request.method not in ("GET", "HEAD")
            or request.headers.get("Accept", "").startswith("application/json")
            or request.headers.get("X-Requested-With") == "XMLHttpRequest"
            or request.path.startswith(self.SCRIPT_PREFIXES)
        )
