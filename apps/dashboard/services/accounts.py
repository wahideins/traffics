"""Aturan akun (murni Python, mudah diuji). Pemeriksaan sandi Django (validate_password) ada di accounts_view."""
import re

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.@+-]{3,150}$")
PASSWORD_MAX = 128


def validate_username(username, exists):
    username = (username or "").strip()
    if not USERNAME_RE.match(username):
        return username, "3–150 karakter: huruf, angka, dan @ . + - _ (tanpa spasi)."
    if exists(username):
        return username, "Nama pengguna sudah dipakai."
    return username, ""


def validate_password_pair(password, password2):
    errors = {}
    if not password:
        errors["password"] = "Sandi wajib diisi."
    elif len(password) > PASSWORD_MAX:
        errors["password"] = f"Sandi maksimum {PASSWORD_MAX} karakter."
    elif password != password2:
        errors["password2"] = "Konfirmasi sandi tidak sama."
    return errors


def validate_new_account(username, password, password2, exists):
    """Kembalikan (username_bersih, errors)."""
    username, error = validate_username(username, exists)
    errors = {"username": error} if error else {}
    errors.update(validate_password_pair(password, password2))
    return username, errors


def can_manage(target, actor):
    """Akun admin (staf/superuser) hanya dikelola lewat createsuperuser; tak boleh mengubah diri sendiri."""
    if target.pk == actor.pk:
        return False, "Tidak bisa mengubah akun yang sedang dipakai."
    if target.is_staff or target.is_superuser:
        return False, "Akun admin dikelola lewat perintah createsuperuser."
    return True, ""
