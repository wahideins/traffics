"""Akun pengguna untuk halaman admin: daftar dan perubahan (ORM django.contrib.auth)."""
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from . import accounts


def _fmt(dt):
    return timezone.localtime(dt).strftime("%d/%m/%Y %H:%M") if dt else "Belum pernah"


def overview(current_user):
    User = get_user_model()
    rows = []
    for u in User.objects.order_by("-is_superuser", "-is_staff", "username"):
        admin = u.is_staff or u.is_superuser
        can, _ = accounts.can_manage(u, current_user)
        rows.append({
            "id": u.pk, "username": u.username, "admin": admin, "active": u.is_active,
            "role": "Admin" if admin else "Pengguna", "last_login": _fmt(u.last_login),
            "joined": _fmt(u.date_joined), "manageable": can, "self": u.pk == current_user.pk,
        })
    return {"rows": rows, "count": len(rows)}


def _password_errors(password, user=None):
    try:
        validate_password(password, user=user)
    except ValidationError as exc:
        return " ".join(exc.messages)
    return ""


def create_user(data):
    """Buat akun pengguna biasa (bukan staf). Kembalikan (user | None, errors)."""
    User = get_user_model()
    exists = lambda name: User.objects.filter(username__iexact=name).exists()  # noqa: E731
    username, errors = accounts.validate_new_account(
        data.get("username"), data.get("password"), data.get("password2"), exists)
    if not errors:
        problem = _password_errors(data["password"], User(username=username))
        if problem:
            errors["password"] = problem
    if errors:
        return None, errors
    with transaction.atomic():
        user = User.objects.create_user(username=username, password=data["password"], is_staff=False, is_superuser=False)
    return user, {}


def _target(uid, actor):
    """(user, error, status)."""
    User = get_user_model()
    user = User.objects.filter(pk=uid).first()
    if user is None:
        return None, "Akun tidak ditemukan.", 404
    ok, why = accounts.can_manage(user, actor)
    if not ok:
        return None, why, 403
    return user, "", 200


def set_password(uid, data, actor):
    user, error, status = _target(uid, actor)
    if user is None:
        return False, {"message": error}, status
    errors = accounts.validate_password_pair(data.get("password"), data.get("password2"))
    if not errors:
        problem = _password_errors(data["password"], user)
        if problem:
            errors["password"] = problem
    if errors:
        return False, {"errors": errors, "message": "Sandi belum valid."}, 400
    user.set_password(data["password"])
    user.save(update_fields=["password"])
    return True, {"message": f"Sandi {user.username} diubah."}, 200


def toggle_active(uid, actor):
    user, error, status = _target(uid, actor)
    if user is None:
        return False, {"message": error}, status
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    return True, {"message": f"{user.username} {'diaktifkan' if user.is_active else 'dinonaktifkan'}.", "active": user.is_active}, 200


def delete_user(uid, actor):
    user, error, status = _target(uid, actor)
    if user is None:
        return False, {"message": error}, status
    user.delete()
    return True, {"message": f"Akun {user.username} dihapus."}, 200
