"""Batas jumlah live view publik yang berjalan bersamaan (murni Python)."""
import threading


class StreamLimiter:
    def __init__(self, maximum):
        self.maximum = max(1, int(maximum))
        self._active = 0
        self._lock = threading.Lock()

    @property
    def active(self):
        return self._active

    def acquire(self):
        with self._lock:
            if self._active >= self.maximum:
                return False
            self._active += 1
            return True

    def release(self):
        with self._lock:
            self._active = max(0, self._active - 1)

    def guard(self, stream):
        """Bungkus generator: slot dilepas saat klien terputus atau stream selesai (acquire() harus sudah True)."""
        try:
            yield from stream
        finally:
            self.release()
