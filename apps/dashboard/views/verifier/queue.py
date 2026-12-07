"""Halaman antrean verifikasi, berkas klip/gambar, dan keputusan."""
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from ...recording import get_recording_manager
from ...services import recordings_view
from ...services.verifier import queue_view
from .. import media
from .access import verifier_only


@require_GET
@never_cache
@verifier_only
def queue(request):
    return render(request, "verifier/queue.html", {"q": queue_view.build(request.GET)})


@require_GET
@verifier_only
def clip(request, vid):
    return media.serve_violation_file(request, vid, "clip_path", "video/mp4", ".mp4")


@require_GET
@verifier_only
def thumb(request, vid):
    return media.serve_violation_file(request, vid, "thumb_path", "image/jpeg", ".jpg")


@require_POST
@verifier_only
def verify(request, vid):
    decision = request.POST.get("decision", "")
    try:
        ok = get_recording_manager().violations.verify(
            vid, decision, request.POST.get("note", ""), by=request.user.get_username())
    except ValueError as exc:
        return JsonResponse({"ok": False, "message": str(exc)}, status=400)
    if not ok:
        return JsonResponse({"ok": False, "message": "Pelanggaran tidak ditemukan atau klip belum selesai."}, status=409)
    label = recordings_view.VERIFY_LABEL[decision]
    return JsonResponse({"ok": True, "verification": decision, "label": label,
                         "by": "" if decision == "unverified" else request.user.get_username(),
                         "message": f"Ditandai: {label}."})
