"""Laporan harian per kamera: ringkasan lalu lintas satu hari (hari ini langsung, hari lampau dari riwayat)."""
import csv
import io
from datetime import date as date_cls, datetime, timedelta

from ..detection.manager import get_detection_manager
from .constants import SPEED_BINS, VEHICLE_CLASSES
from .formatting import format_decimal, format_int

NO_DATA = "—"
MONTHS = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember")
DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")


def parse_date(text, today=None):
    """Tanggal dari ?tanggal=YYYY-MM-DD; tidak sah/di masa depan -> hari ini."""
    today = today or date_cls.today()
    try:
        value = datetime.strptime((text or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return today
    return min(value, today)


def long_date(value):
    return f"{DAYS[value.weekday()]}, {value.day} {MONTHS[value.month - 1]} {value.year}"


def violation_counts(camera_code, day):
    """Jumlah pelanggaran tercatat pada tanggal itu: per jenis dan status verifikasi."""
    from ..models import Violation

    start = datetime.combine(day, datetime.min.time()).timestamp()
    end = datetime.combine(day + timedelta(days=1), datetime.min.time()).timestamp()
    rows = Violation.objects.filter(camera=camera_code, t__gte=start, t__lt=end).values_list("type", "verification")
    result = {"speed": 0, "wrong": 0, "confirmed": 0, "rejected": 0, "unverified": 0, "total": 0}
    for kind, verification in rows:
        result["total"] += 1
        if kind in result:
            result[kind] += 1
        if verification in result:
            result[verification] += 1
    return result


def summary_for(camera_code, day, manager=None):
    """Ringkasan mentah (dict analyzer) atau None bila tidak ada data hari itu."""
    manager = manager or get_detection_manager()
    pipeline = manager.get(camera_code)
    if pipeline is None:
        return None
    iso = day.isoformat()
    return pipeline.analyzer.daily_summary(None if iso == date_cls.today().isoformat() else iso)


def available_dates(camera_code, manager=None):
    manager = manager or get_detection_manager()
    pipeline = manager.get(camera_code)
    dates = set(pipeline.analyzer.history_dates()) if pipeline else set()
    dates.add(date_cls.today().isoformat())
    return sorted(dates, reverse=True)


def build_report(camera, day, manager=None, violations=None):
    """Data siap tampil. `camera`: objek kamera (code/id, name, speed_limit, dir_a, dir_b)."""
    summary = summary_for(camera.id, day, manager)
    violations = violations if violations is not None else violation_counts(camera.id, day)
    base = {
        "camera": camera, "day": day, "title": long_date(day), "iso": day.isoformat(),
        "is_today": day == date_cls.today(), "violations": violations, "has_data": bool(summary and summary["total"]),
    }
    if summary is None:
        return {**base, "summary": None}
    total = summary["total"]
    classes = [
        {"key": vc["key"], "name": vc["name"], "a": summary["counts"]["a"][vc["key"]], "b": summary["counts"]["b"][vc["key"]],
         "total": summary["by_cls"][vc["key"]],
         "pct": round(summary["by_cls"][vc["key"]] / total * 100) if total else 0}
        for vc in VEHICLE_CLASSES
    ]
    peak = max((r["total"] for r in summary["hours"]), default=0) or 1
    hours = [
        {**r, "h_label": f"{r['h']:02d}", "bar": round(r["total"] / peak * 100), "peak": r["h"] == summary["peak_hour"],
         "density_text": format_decimal(r["density"]) + " %" if r["density"] is not None else NO_DATA}
        for r in summary["hours"]
    ]
    hist_max = max(summary["hist"]) or 1
    bins = [{"label": label, "count": n, "bar": round(n / hist_max * 100)} for (label, _), n in zip(SPEED_BINS, summary["hist"])]
    side_a = sum(summary["counts"]["a"].values())
    side_b = sum(summary["counts"]["b"].values())
    peak_hour = summary["peak_hour"]
    return {
        **base,
        "summary": summary,
        "total": total, "side_a": side_a, "side_b": side_b,
        "classes": classes, "hours": hours, "bins": bins,
        "peak_text": f"{peak_hour:02d}.00–{peak_hour + 1:02d}.00 ({format_int(summary['peak_total'])} kendaraan)" if peak_hour is not None else NO_DATA,
        "speed_avg": format_decimal(summary["speed_avg"]) + " km/j" if summary["speed_avg"] is not None else NO_DATA,
        "speed_max": format_decimal(summary["speed_max"]) + " km/j" if summary["speed_max"] is not None else NO_DATA,
        "speed_ready": summary["speed_n"] > 0,
    }


def to_csv(report):
    """CSV laporan satu kamera/hari (pemisah titik koma agar terbuka benar di Excel berlokal Indonesia)."""
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    cam, summary = report["camera"], report["summary"]
    w.writerow(["Laporan harian", cam.name, report["iso"]])
    if summary is None:
        w.writerow(["Tidak ada data"])
        return out.getvalue()
    w.writerow([])
    w.writerow(["Kelas", cam.dir_a, cam.dir_b, "Total"])
    for c in report["classes"]:
        w.writerow([c["name"], c["a"], c["b"], c["total"]])
    w.writerow(["Total", report["side_a"], report["side_b"], report["total"]])
    w.writerow([])
    w.writerow(["Kecepatan rata-rata (km/j)", summary["speed_avg"] if summary["speed_avg"] is not None else ""])
    w.writerow(["Kecepatan tertinggi (km/j)", summary["speed_max"] if summary["speed_max"] is not None else ""])
    w.writerow(["Melebihi batas", summary["speeding"]])
    w.writerow(["Lawan arah", summary["wrong"]])
    w.writerow([])
    w.writerow(["Jam", "Total"] + [vc["name"] for vc in VEHICLE_CLASSES] + ["Kepadatan rata-rata (%)"])
    for r in summary["hours"]:
        w.writerow([f"{r['h']:02d}:00", r["total"]] + [r["classes"][vc["key"]] for vc in VEHICLE_CLASSES]
                   + ["" if r["density"] is None else r["density"]])
    return out.getvalue()
