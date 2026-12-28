"""Encode frame ke JPEG dan gambar placeholder status."""
from functools import lru_cache

from .capture import import_cv2


def target_size(width, height, max_width=0, max_height=0, min_width=0):
    """Ukuran keluaran tanpa mengubah rasio: diperkecil agar muat di batas maksimum, atau diperbesar
    sampai lebar minimum. Batas maksimum selalu menang bila bertentangan."""
    scale = 1.0
    if min_width and width < min_width:
        scale = min_width / width
    if max_width and width * scale > max_width:
        scale = max_width / width
    if max_height and height * scale > max_height:
        scale = max_height / height
    if abs(scale - 1.0) < 1e-6:
        return width, height
    return max(1, int(round(width * scale))), max(1, int(round(height * scale)))


def encode_jpeg(frame, quality=80, max_width=1280, max_height=0, min_width=0):
    """Frame BGR (numpy) -> bytes JPEG, diperkecil/diperbesar sesuai batas resolusi tayangan."""
    cv2 = import_cv2()
    height, width = frame.shape[:2]
    new_w, new_h = target_size(width, height, max_width, max_height, min_width)
    if (new_w, new_h) != (width, height):
        method = cv2.INTER_AREA if new_w < width else cv2.INTER_LINEAR
        frame = cv2.resize(frame, (new_w, new_h), interpolation=method)
    ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    if not ok:
        raise RuntimeError("Gagal menyandikan frame ke JPEG")
    return buffer.tobytes()


@lru_cache(maxsize=16)
def placeholder_jpeg(text, width=640, height=360):
    """Gambar gelap berisi teks (ASCII saja, font bawaan OpenCV tidak mendukung aksen)."""
    import numpy as np

    cv2 = import_cv2()
    image = np.full((height, width, 3), (38, 20, 10), dtype=np.uint8)  # biru gelap (BGR)
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale, thickness = 0.7, 2
    (text_w, text_h), _ = cv2.getTextSize(text, font, scale, thickness)
    origin = (max(8, (width - text_w) // 2), (height + text_h) // 2)
    cv2.putText(image, text, origin, font, scale, (255, 219, 201), thickness, cv2.LINE_AA)
    ok, buffer = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 80])
    if not ok:
        raise RuntimeError("Gagal membuat placeholder")
    return buffer.tobytes()
