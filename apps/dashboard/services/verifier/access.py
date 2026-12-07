"""Akses verifikator: admin atau anggota grup Verifikator yang aktif."""
from ..admin_access import is_admin
from ..roles import VERIFIER_GROUP, role_from


def role_of(user):
    if user is None or not user.is_authenticated or not user.is_active:
        return None
    return role_from(is_admin(user), user.groups.filter(name=VERIFIER_GROUP).exists())


def is_verifier(user):
    """True bagi verifikator dan admin."""
    return role_of(user) in ("admin", "verifier")


def is_verifier_only(user):
    return role_of(user) == "verifier"
