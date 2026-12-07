"""Peran akun (murni Python). Admin = staf/superuser (createsuperuser); Verifikator = anggota grup 'Verifikator'."""
ROLE_ADMIN, ROLE_VERIFIER, ROLE_USER = "admin", "verifier", "user"
VERIFIER_GROUP = "Verifikator"
ROLE_LABEL = {ROLE_ADMIN: "Admin", ROLE_VERIFIER: "Verifikator", ROLE_USER: "Pengguna"}
ASSIGNABLE = (ROLE_USER, ROLE_VERIFIER)  # peran yang boleh diberikan dari halaman admin


def role_from(is_admin, in_verifier_group):
    if is_admin:
        return ROLE_ADMIN
    return ROLE_VERIFIER if in_verifier_group else ROLE_USER


def clean_role(value):
    """Peran dari formulir; tidak dikenal/admin -> pengguna biasa (admin hanya lewat createsuperuser)."""
    value = (value or "").strip()
    return value if value in ASSIGNABLE else ROLE_USER


def can_verify(role):
    return role in (ROLE_ADMIN, ROLE_VERIFIER)
