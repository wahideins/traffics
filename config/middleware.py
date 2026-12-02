"""Berkas statis selalu divalidasi ulang oleh browser (If-Modified-Since), agar JS/CSS baru
tidak tertahan cache lama. Modul ES yang diimpor dari admin.js tidak bisa diberi ?v=, jadi ini perlu."""
from django.conf import settings


class StaticRevalidateMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.prefix = settings.STATIC_URL

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/" + self.prefix.lstrip("/")):
            response["Cache-Control"] = "no-cache"
        return response
