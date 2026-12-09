"""Koordinat peta (murni Python)."""
import re

_NUM = r"[-+]?\d{1,3}(?:\.\d+)?"
_PAIR = re.compile(rf"^\(?\s*({_NUM})\s*[,;\s]\s*({_NUM})\s*\)?$")


def parse_coordinates(text):
    """'-6.2088, 106.8456' (urutan lintang, bujur; juga hasil salin Google Maps) -> ((lat, lng), "").

    Kosong -> (None, ""): artinya hapus lokasi. Tidak valid -> (None, pesan).
    """
    text = (text or "").strip().replace("°", "").replace("\u2212", "-")
    if not text:
        return None, ""
    m = _PAIR.match(text)
    if not m:
        return None, "Tulis koordinat seperti: -6.2088, 106.8456 (lintang, bujur)."
    lat, lng = float(m.group(1)), float(m.group(2))
    if not -90 <= lat <= 90:
        return None, "Lintang harus antara -90 dan 90."
    if not -180 <= lng <= 180:
        return None, "Bujur harus antara -180 dan 180."
    return (round(lat, 6), round(lng, 6)), ""
