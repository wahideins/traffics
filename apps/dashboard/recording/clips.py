"""Klip pelanggaran: buffer frame bergulir (JPEG) per kamera. Saat ada pelanggaran, potongan
video [kejadian - sebelum, kejadian + sesudah] ditulis ke mp4 dan dicatat di basis data."""
import logging
import queue
import threading
import time
from collections import deque
from datetime import datetime

from .writers import WriterError, default_writer_factory

LOG = logging.getLogger(__name__)
CLIP_FPS = 10.0
JPEG_QUALITY = 80
BUFFER_MARGIN = 15.0  # detik tambahan di buffer: keterlambatan deteksi + menunggu sesudah-kejadian
GRACE = 3.0  # tunggu sebanyak ini setelah akhir jendela bila frame berhenti datang
_STOP = object()


def _even(n):
    return max(2, int(n) // 2 * 2)


class _Job:
    def __init__(self, t, ids, info, box, size):
        self.t, self.ids, self.info, self.box, self.size = t, list(ids), info, box, size
        self.types = {info["type"]}


class ClipRecorder:
    def __init__(self, camera, store, vstore, config, *, writer_factory=default_writer_factory,
                 clock=time.time, mono=time.monotonic):
        self.camera = camera
        self._store, self._v, self._cfg = store, vstore, config
        self._factory, self._clock, self._mono = writer_factory, clock, mono
        self._q = queue.Queue(maxsize=120)
        self._last_accept = 0.0
        self._buf = deque()  # (waktu, jpeg)
        self._jobs = []
        self._jobs_lock = threading.Lock()
        self.dropped = 0
        self.failed = 0
        self._thread = threading.Thread(target=self._run, name=f"clip-{camera}", daemon=True)
        self._thread.start()

    # --- thread pembaca ----------------------------------------------------
    def submit(self, frame):
        now = self._mono()
        if now - self._last_accept < 1.0 / CLIP_FPS:
            return
        self._last_accept = now
        h, w = frame.shape[:2]
        limit = self._cfg.record_max_width
        if limit and w > limit:
            import cv2

            frame = cv2.resize(frame, (limit, int(h * limit / w)), interpolation=cv2.INTER_AREA)
        else:
            frame = frame.copy()
        try:
            self._q.put_nowait((self._clock(), frame))
        except queue.Full:
            self.dropped += 1

    # --- thread deteksi (analyzer.on_violation) --------------------------------
    def trigger(self, info, box, size):
        """Catat pelanggaran dan jadwalkan klipnya. Pelanggaran berdekatan berbagi satu klip."""
        vid = self._v.add(self.camera, info)
        post = self._cfg.clip_post_seconds
        with self._jobs_lock:
            for job in self._jobs:
                if abs(info["t"] - job.t) < post:
                    job.ids.append(vid)
                    job.types.add(info["type"])
                    return vid
            self._jobs.append(_Job(info["t"], [vid], info, box, size))
        return vid

    def stop(self, timeout=30.0):
        try:
            self._q.put(_STOP, timeout=2)
        except queue.Full:
            pass
        self._thread.join(timeout)

    # --- thread penulis ------------------------------------------------------
    def _run(self):
        import cv2

        try:
            while True:
                try:
                    item = self._q.get(timeout=0.5)
                except queue.Empty:
                    self._finish_due()
                    continue
                if item is _STOP:
                    break
                t, frame = item
                ok, enc = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
                if ok:
                    self._buf.append((t, enc.tobytes()))
                keep = self._cfg.clip_pre_seconds + self._cfg.clip_post_seconds + BUFFER_MARGIN
                while self._buf and t - self._buf[0][0] > keep:
                    self._buf.popleft()
                self._finish_due()
        finally:
            self._finish_due(flush=True)

    def _finish_due(self, flush=False):
        with self._jobs_lock:
            jobs, self._jobs = self._jobs, []
        latest = self._buf[-1][0] if self._buf else None
        now = self._clock()
        keep = []
        for job in jobs:
            end = job.t + self._cfg.clip_post_seconds
            due = flush or (latest is not None and latest >= end) or now >= end + GRACE
            if due:
                try:
                    self._write_clip(job)
                except Exception:  # noqa: BLE001
                    LOG.exception("Kamera %s: gagal membuat klip pelanggaran", self.camera)
                    self.failed += 1
                    self._v.set_clip(job.ids, None, None, "failed")
            else:
                keep.append(job)
        if keep:
            with self._jobs_lock:
                self._jobs.extend(keep)

    def _write_clip(self, job):
        import cv2
        import numpy as np

        lo, hi = job.t - self._cfg.clip_pre_seconds, job.t + self._cfg.clip_post_seconds
        frames = [(t, j) for t, j in list(self._buf) if lo <= t <= hi]
        if len(frames) < 2:
            self._v.set_clip(job.ids, None, None, "failed")
            self.failed += 1
            return
        span = frames[-1][0] - frames[0][0]
        fps = min(30.0, max(2.0, (len(frames) - 1) / span)) if span > 0 else CLIP_FPS

        first = cv2.imdecode(np.frombuffer(frames[0][1], np.uint8), cv2.IMREAD_COLOR)
        h, w = first.shape[:2]
        size = (_even(w), _even(h))
        stamp = datetime.fromtimestamp(job.t)
        kind = "wrong" if "wrong" in job.types and "speed" not in job.types else "speed" if "speed" in job.types and "wrong" not in job.types else "multi"
        base = f"clips/{self.camera}/{stamp:%Y%m%d}/{self.camera}_{stamp:%H%M%S}_{kind}"
        clip_rel, thumb_rel = base + ".mp4", base + ".jpg"
        clip_path, thumb_path = self._store.full_path(clip_rel), self._store.full_path(thumb_rel)  # ekstensi klip bisa berubah (.webm)
        clip_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            writer = self._factory(clip_path, size[0], size[1], fps)
        except (WriterError, OSError, ImportError) as exc:
            LOG.warning("Kamera %s: penulis klip tak tersedia (%s)", self.camera, exc)
            self._v.set_clip(job.ids, None, None, "failed")
            self.failed += 1
            return
        clip_rel = self._store.relative(getattr(writer, "path", clip_path), clip_rel)
        nearest = min(frames, key=lambda f: abs(f[0] - job.t))
        try:
            for _, jpg in frames:
                img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
                if img is None:
                    continue
                writer.write(img[: size[1], : size[0]])
        finally:
            writer.close()

        thumb = cv2.imdecode(np.frombuffer(nearest[1], np.uint8), cv2.IMREAD_COLOR)
        if job.box and job.size:
            sx, sy = thumb.shape[1] / job.size[0], thumb.shape[0] / job.size[1]
            x1, y1, x2, y2 = job.box
            cv2.rectangle(thumb, (int(x1 * sx), int(y1 * sy)), (int(x2 * sx), int(y2 * sy)), (75, 85, 255), 3)
        cv2.imwrite(str(thumb_path), thumb, [cv2.IMWRITE_JPEG_QUALITY, 85])
        self._v.set_clip(job.ids, clip_rel, thumb_rel, "ready")
        limit = int(self._cfg.clip_max_gb * 1024 ** 3)
        if limit > 0:
            self._v.enforce_limit(limit)
