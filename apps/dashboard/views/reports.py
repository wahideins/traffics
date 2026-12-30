"""Halaman laporan harian (butuh login) dan unduhan CSV."""
from datetime import date, timedelta

from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from ..services import registry, reports


def _selected(request):
    cameras = registry.list_cameras()
    chosen = registry.get_camera(request.GET.get("kamera", "")) if cameras else None
    return cameras, chosen, reports.parse_date(request.GET.get("tanggal", ""))


@require_GET
def daily(request):
    cameras, camera, day = _selected(request)
    context = {"cameras": cameras, "camera": camera, "day": day, "iso": day.isoformat(), "max_date": date.today().isoformat()}
    if camera is not None:
        context["report"] = reports.build_report(camera, day)
        context["prev_iso"] = (day - timedelta(days=1)).isoformat()
        context["next_iso"] = (day + timedelta(days=1)).isoformat() if day < date.today() else None
        context["known_dates"] = reports.available_dates(camera.id)[:14]
    return render(request, "dashboard/report.html", context)


@require_GET
def daily_csv(request):
    _, camera, day = _selected(request)
    if camera is None:
        return HttpResponse("Belum ada kamera.", status=404, content_type="text/plain; charset=utf-8")
    report = reports.build_report(camera, day, violations={})
    response = HttpResponse("\ufeff" + reports.to_csv(report), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="laporan-{camera.id}-{day.isoformat()}.csv"'
    return response
