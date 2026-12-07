"""Login/keluar dan pengelolaan akun pengguna (admin). Logika di services/accounts_view.py."""
from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from ..services import accounts_view
from ..services.verifier.access import is_verifier_only
from ..services.admin_access import LoginThrottle
from .admin_panel import admin_only

_throttle = LoginThrottle(max_failures=5, window=300.0)
_ip_throttle = LoginThrottle(max_failures=20, window=300.0)


def _client_ip(request):
    return request.META.get("REMOTE_ADDR") or ""


def _next_url(request):
    target = request.POST.get("next") or request.GET.get("next") or ""
    ok = url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure())
    return target if ok else ""


@require_http_methods(["GET", "POST"])
@never_cache
def login_view(request):
    target = _next_url(request)
    if request.user.is_authenticated:
        return redirect(target or "dashboard:index")
    if request.method == "GET":
        return render(request, "dashboard/login.html", {"next": target})

    username = (request.POST.get("username") or "").strip()
    ip = _client_ip(request)
    user_key = f"{ip}|{username.lower()}"
    if not _throttle.allowed(user_key) or not _ip_throttle.allowed(ip):
        return render(request, "dashboard/login.html", {
            "next": target, "username": username,
            "error": "Terlalu banyak percobaan. Coba lagi beberapa menit lagi."}, status=429)
    user = authenticate(request, username=username, password=request.POST.get("password", ""))
    if user is None:
        _throttle.fail(user_key)
        _ip_throttle.fail(ip)
        return render(request, "dashboard/login.html", {
            "next": target, "username": username, "error": "Nama pengguna atau sandi salah."}, status=401)
    _throttle.reset(user_key)
    login(request, user)
    return redirect(target or ("dashboard:verifier" if is_verifier_only(user) else "dashboard:index"))


@require_POST
def logout_view(request):
    logout(request)
    return redirect("dashboard:login")


def _result(ok, payload, status):
    return JsonResponse({"ok": ok, **payload}, status=status)


@require_POST
@admin_only
def account_add(request):
    user, errors = accounts_view.create_user(request.POST)
    if errors:
        return _result(False, {"errors": errors, "message": "Isian belum valid."}, 400)
    return _result(True, {"message": f"Akun {user.username} dibuat."}, 200)


@require_POST
@admin_only
def account_password(request, uid):
    return _result(*accounts_view.set_password(uid, request.POST, request.user))


@require_POST
@admin_only
def account_toggle(request, uid):
    return _result(*accounts_view.toggle_active(uid, request.user))


@require_POST
@admin_only
def account_role(request, uid):
    return _result(*accounts_view.set_role(uid, request.POST, request.user))


@require_POST
@admin_only
def account_delete(request, uid):
    return _result(*accounts_view.delete_user(uid, request.user))
