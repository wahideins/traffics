"""Penulis video. ffmpeg (H.264, bisa diputar di browser) dipakai bila ada; cadangannya OpenCV (mp4v)."""
import shutil
import subprocess
from pathlib import Path

PLAYABLE_CODECS = ("h264", "vp8")  # bisa diputar langsung di <video> browser


def find_ffmpeg():
    """ffmpeg dari PATH, atau yang dibawa paket pip `imageio-ffmpeg`. None bila tak ada."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001  (paket tak ada / biner tak ditemukan)
        return None


class WriterError(RuntimeError):
    pass


class FfmpegWriter:
    codec = "h264"

    def __init__(self, path, width, height, fps, ffmpeg):
        self.path = Path(path)
        # MP4 pecahan (fragmented): berkas tetap bisa diputar walau server mati mendadak.
        cmd = [
            ffmpeg, "-loglevel", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}", "-r", f"{fps:g}", "-i", "-",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p",
            "-movflags", "+frag_keyframe+empty_moov+default_base_moof", str(path),
        ]
        try:
            self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            raise WriterError("ffmpeg tidak bisa dijalankan.") from exc

    def write(self, frame):
        try:
            self._proc.stdin.write(frame.tobytes())
        except (OSError, ValueError) as exc:
            raise WriterError("ffmpeg berhenti.") from exc

    def close(self):
        try:
            self._proc.stdin.close()
        except OSError:
            pass
        try:
            self._proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self._proc.kill()


class CvWriter:
    """Cadangan tanpa ffmpeg. Urutan: H.264 (jarang ada), VP8/WebM (ikut roda OpenCV dan diputar
    semua browser), terakhir mp4v (hanya bisa diunduh)."""

    CHOICES = (("avc1", ".mp4", "h264"), ("VP80", ".webm", "vp8"), ("mp4v", ".mp4", "mp4v"))

    def __init__(self, path, width, height, fps):
        import cv2

        self._w = None
        for fourcc, ext, codec in self.CHOICES:
            target = Path(path).with_suffix(ext)
            w = cv2.VideoWriter(str(target), cv2.VideoWriter_fourcc(*fourcc), fps, (width, height))
            if w.isOpened():
                self._w, self.codec, self.path = w, codec, target
                break
            w.release()
            target.unlink(missing_ok=True)
        if self._w is None:
            raise WriterError("OpenCV tidak bisa membuat berkas video.")

    def write(self, frame):
        self._w.write(frame)

    def close(self):
        self._w.release()


def default_writer_factory(path, width, height, fps):
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        return FfmpegWriter(path, width, height, fps, ffmpeg)
    return CvWriter(path, width, height, fps)
