"""Kebijakan akses (murni Python, mudah diuji).

Akun memakai django.contrib.auth. Admin = akun staf/superuser (dibuat dengan `manage.py createsuperuser`);
akun biasa (dibuat di halaman admin) hanya boleh melihat dashboard.
"""
import threading
import time


def is_admin(user):
    return bool(user is not None and user.is_authenticated and user.is_active and (user.is_staff or user.is_superuser))


class LoginThrottle:
    """Batasi percobaan login salah per kunci (di memori; cukup untuk satu proses)."""

    def __init__(self, max_failures=5, window=300.0, clock=time.monotonic):
        self._max, self._window, self._clock = max_failures, window, clock
        self._failures = {}
        self._lock = threading.Lock()

    def _recent(self, key):
        now = self._clock()
        recent = [t for t in self._failures.get(key, []) if now - t < self._window]
        self._failures[key] = recent
        return recent

    def allowed(self, key):
        with self._lock:
            return len(self._recent(key)) < self._max

    def fail(self, key):
        with self._lock:
            self._recent(key).append(self._clock())

    def reset(self, key):
        with self._lock:
            self._failures.pop(key, None)
