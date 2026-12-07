"""Akun pengguna untuk halaman admin: daftar dan perubahan (ORM django.contrib.auth)."""
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from . import accounts, roles


def _fmt(dt):
    return timezone.localtime(dt).strftime("%d/%m/%Y %H:%M") if dt else "Belum pernah"


def overview(current_user):
    User = get_user_model()
    rows = []
    verifier_ids = set(User.objects.filter(groups__name=roles.VERIFIER_GROUP).values_list("pk", flat=True))
    for u in User.objects.order_by("-is_superuser", "-is_staff", "username"):
        admin = u.is_staff or u.is_superuser
        role = roles.role_from(admin, u.pk in verifier_ids)
        can, _ = accounts.can_manage(u, current_user)
        rows.append({
            "id": u.pk, "username": u.username, "admin": admin, "active": u.is_active,
            "role": roles.ROLE_LABEL[role], "role_key": role, "last_login": _fmt(u.last_login),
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
        _apply_role(user, roles.clean_role(data.get("role")))
    return user, {}


def _apply_role(user, role):
    """Pengguna biasa <-> verifikator lewat grup. Admin tidak diatur di sini."""
    from django.contrib.auth.models import Group

    group, _ = Group.objects.get_or_create(name=roles.VERIFIER_GROUP)
    if role == roles.ROLE_VERIFIER:
        user.groups.add(group)
    else:
        user.groups.remove(group)


def set_role(uid, data, actor):
    user, error, status = _target(uid, actor)
    if user is None:
        return False, {"message": error}, status
    given = data.get("role")
    if not given:  # tanpa isian: balik peran sekarang
        given = roles.ROLE_USER if user.groups.filter(name=roles.VERIFIER_GROUP).exists() else roles.ROLE_VERIFIER
    role = roles.clean_role(given)
    _apply_role(user, role)
    return True, {"message": f"{user.username} sekarang {roles.ROLE_LABEL[role]}.", "role": role}, 200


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
