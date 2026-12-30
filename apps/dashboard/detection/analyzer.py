"""Penganalisis lalu lintas: dari deteksi per frame menjadi hitungan, kecepatan, lawan arah, kepadatan, dan kejadian.

Tidak bergantung Django maupun OpenCV (mudah diuji dengan deteksi skrip).
Seluruh metode publik aman dipanggil dari thread berbeda.
"""
import math
import threading
import time
from collections import deque
from datetime import datetime

from ..services.constants import DENSITY_MACET, DENSITY_PADAT, SPEED_BINS, VEHICLE_CLASSES
from ..services.metrics import classify_traffic, density_level
from .calibration import Calibration, RoadModel
from .bytetrack import ByteTracker

CLASS_KEYS = tuple(vc["key"] for vc in VEHICLE_CLASSES)
CLASS_NAMES = {vc["key"]: vc["name"] for vc in VEHICLE_CLASSES}

# Luas kendaraan sebagai persentase luas frame yang dianggap "penuh" (antre rapat).
FULL_OCCUPANCY = 0.45
SLOW_BODY_SPEED = 0.3  # panjang-badan per detik di bawah ini = merayap/diam (tak butuh kalibrasi)
MIN_TRACKS_FOR_JAM = 3
SPEED_WINDOW = 1.5  # detik jendela untuk menghitung kecepatan
MAX_PLAUSIBLE_KMH = 250.0
CONGESTION_HOLD = 20.0  # detik berstatus macet sebelum dicatat sebagai kejadian
WRONG_WAY_ACTIVE = 8.0  # detik peringatan lawan arah tampil di HUD
BUCKET_KEEP_SECONDS = 25 * 3600
MAX_EVENTS = 200
ZONE_EXIT_GRACE = 0.8  # detik di luar zona sebelum kunjungan dianggap selesai
STATE_VERSION = 1
HISTORY_DAYS = 120  # lama riwayat ringkasan harian yang disimpan untuk laporan


def _empty_counts():
    return {"a": {k: 0 for k in CLASS_KEYS}, "b": {k: 0 for k in CLASS_KEYS}}


def build_day_summary(date, counts, hist, speed_sum, speed_n, speed_max, speeding, wrong, buckets):
    """Ringkasan satu hari untuk laporan harian. `buckets`: {menit_epoch: {"c": {kelas: n}, "d": [jumlah, n]}}."""
    by_cls = {k: counts["a"].get(k, 0) + counts["b"].get(k, 0) for k in CLASS_KEYS}
    hours = [{"h": h, "total": 0, "classes": {k: 0 for k in CLASS_KEYS}, "d": [0.0, 0]} for h in range(24)]
    for minute, bucket in buckets.items():
        when = datetime.fromtimestamp(int(minute) * 60)
        if when.strftime("%Y-%m-%d") != date:
            continue
        row = hours[when.hour]
        for k, n in bucket["c"].items():
            if k in row["classes"]:
                row["classes"][k] += n
                row["total"] += n
        row["d"][0] += bucket["d"][0]
        row["d"][1] += bucket["d"][1]
    hourly = [
        {"h": r["h"], "total": r["total"], "classes": r["classes"],
         "density": round(r["d"][0] / r["d"][1], 1) if r["d"][1] else None}
        for r in hours
    ]
    peak = max(hourly, key=lambda r: r["total"])
    return {
        "date": date,
        "counts": {d: {k: int(counts[d].get(k, 0)) for k in CLASS_KEYS} for d in ("a", "b")},
        "total": sum(by_cls.values()),
        "by_cls": by_cls,
        "hist": list(hist),
        "speed_avg": round(speed_sum / speed_n, 1) if speed_n else None,
        "speed_max": round(speed_max, 1) if speed_n else None,
        "speed_n": int(speed_n),
        "speeding": int(speeding),
        "wrong": int(wrong),
        "hours": hourly,
        "peak_hour": peak["h"] if peak["total"] else None,
        "peak_total": peak["total"],
    }


class TrafficAnalyzer:
    def __init__(self, *, speed_limit, calibration=None, dir_a="Arah A", dir_b="Arah B",
                 track_max_age=1.5, track_min_hits=3, track_high_conf=0.35, track_low_conf=0.1,
                 full_occupancy=FULL_OCCUPANCY, mask_area=False, clock=time.time):
        self.speed_limit = speed_limit
        self.calibration = calibration or Calibration()
        self.dir_a, self.dir_b = dir_a, dir_b
        self._clock = clock
        self._full = full_occupancy
        self._mask_area = bool(mask_area)
        self._lock = threading.RLock()
        self._max_age = track_max_age
        self._zone_state = {}  # id track -> {zone, since, last}
        self._zone_stats = []  # per zona: entered, dwell_sum, dwell_n, dwell_max
        self._reset_zones()
        self._tracker = ByteTracker(max_age=track_max_age, min_hits=track_min_hits,
                                    high_conf=track_high_conf, low_conf=track_low_conf)

        self._frame_size = None
        self._frames = 0
        self._density = 0.0
        self._dir_density = {"a": 0.0, "b": 0.0}
        self._avg_live_speed = None
        self._jam = None
        self._dir_jam = {"a": None, "b": None}
        self._overlay = []
        self.on_violation = None  # callback(info, box, frame_size) untuk pelanggaran; dipasang manager

        self._date = self._today(clock())
        self._history = {}  # tanggal -> ringkasan hari yang sudah selesai
        self._counts = _empty_counts()
        self._hist = [0] * len(SPEED_BINS)
        self._speed_sum = 0.0
        self._speed_n = 0
        self._speed_max = 0.0
        self._speeding = 0
        self._wrong_today = 0
        self._last_wrong_t = None
        self._events = deque(maxlen=MAX_EVENTS)
        self._buckets = {}  # menit -> {"c": {kelas: n}, "d": [jumlah, n]}
        self._crossings = deque()  # (t, arah, kecepatan|None)
        self._macet_since = None
        self._ok_since = None
        self._macet_logged = False

    # --- masukan ---------------------------------------------------------
    def set_calibration(self, calibration, *, dir_a=None, dir_b=None, speed_limit=None):
        with self._lock:
            if calibration.zones != self.calibration.zones:
                self._reset_zones(calibration)
            self.calibration = calibration
            if dir_a:
                self.dir_a = dir_a
            if dir_b:
                self.dir_b = dir_b
            if speed_limit:
                self.speed_limit = speed_limit

    def process(self, detections, frame_size, t=None, area=None):
        """Proses deteksi satu frame. `frame_size`: (lebar, tinggi). Kembalikan track terkonfirmasi."""
        with self._lock:
            t = self._clock() if t is None else t
            self._roll_day(t)
            width, height = frame_size
            self._frame_size = frame_size
            road = RoadModel(self.calibration, width, height)

            tracks = self._tracker.update(detections, t)
            frame_area = float(area) if area else float(width * height)  # luas area deteksi bila ada

            zones_mode = self.calibration.detect_in_zones
            for tr in tracks:
                gx, gy = tr.ground
                s = road.s(gx, gy)
                tr.speed_kmh = self._speed_of(tr, road, t)
                tr.direction = self._direction_of(tr, road)
                if not zones_mode:  # mode zona: hitungan dan lawan arah diambil dari kunjungan zona
                    if tr.s_prev is not None:
                        self._check_crossing(tr, tr.s_prev, s, road, t)
                    self._check_wrong_way(tr, road, t)
                tr.s_prev = s

            self._update_zones(tracks, width, height, t)
            self._update_density(tracks, frame_area, t)
            self._update_live_speed(tracks, t)
            self._update_jam(tracks, t)
            self._check_congestion(t, road)
            self._overlay = [
                {
                    "id": tr.id, "cls": tr.cls, "box": tr.box, "speed": tr.speed_kmh, "polygon": tr.polygon if tr.missed == 0 else None,
                    "wrong": tr.wrong_flagged,
                    "speeding": tr.speed_kmh is not None and tr.speed_kmh > self.speed_limit,
                    **self._zone_info(tr.id, t),
                }
                for tr in tracks
            ]
            self._frames += 1
            return tracks

    # --- zona ---------------------------------------------------------------
    def _new_zone_stats(self):
        return {
            "entered": 0, "sum": 0.0, "n": 0, "max": 0.0,  # waktu tinggal
            "total": 0, "by_cls": {k: 0 for k in CLASS_KEYS},  # kendaraan yang menyelesaikan kunjungan
            "spd_sum": 0.0, "spd_n": 0, "spd_max": 0.0, "speeding": 0, "wrong": 0,
        }

    def _reset_zones(self, calibration=None):
        zones = (calibration or self.calibration).zones
        self._zone_state = {}
        self._zone_stats = [self._new_zone_stats() for _ in zones]

    def _visit_direction(self, state, road, zone_diag):
        """Arah gerak selama kunjungan relatif panah A ("a"/"b"), atau None bila geraknya terlalu kecil."""
        pts = state["pts"]
        if road is None or len(pts) < 2:
            return None
        (_, x0, y0), (_, x1, y1) = pts[0], pts[-1]
        ds = (x1 - x0) * road.ux + (y1 - y0) * road.uy
        if abs(ds) < max(10.0, 0.05 * zone_diag):
            return None
        return "a" if ds > 0 else "b"

    def _zone_diag(self, zone):
        w, h = self._frame_size or (1, 1)
        xs = [p[0] * w for p in zone.points]
        ys = [p[1] * h for p in zone.points]
        return math.hypot(max(xs) - min(xs), max(ys) - min(ys))

    def _finish_visit(self, state, t):
        """Akhiri kunjungan satu kendaraan di satu zona: catat waktu tinggal, hitungan, kecepatan, dan (mode zona) hitungan global."""
        zones = self.calibration.zones
        if state["zone"] >= len(zones):
            return
        zone = zones[state["zone"]]
        stats = self._zone_stats[state["zone"]]
        dwell = max(0.0, state["last"] - state["since"])
        stats["sum"] += dwell
        stats["n"] += 1
        stats["max"] = max(stats["max"], dwell)
        tr = state["tr"]
        if len(state["pts"]) < 2:  # sekadar menyentuh tepi zona / lacak sesaat: bukan kendaraan yang lewat
            return
        speed = state["spd_sum"] / state["spd_n"] if state["spd_n"] else None
        stats["total"] += 1
        stats["by_cls"][tr.cls] += 1
        if speed is not None:
            stats["spd_sum"] += speed
            stats["spd_n"] += 1
            stats["spd_max"] = max(stats["spd_max"], state["spd_max"])
            if speed > self.speed_limit:
                stats["speeding"] += 1
        if self.calibration.detect_in_zones and not tr.counted:
            road = self._road()
            direction = self._visit_direction(state, road, self._zone_diag(zone))
            if direction is None:
                direction = zone.direction if zone.direction in ("a", "b") else (tr.direction or "a")
            tr.counted = True
            self._register_pass(tr.cls, direction, speed, t, zone.name, tr)

    def _check_zone_wrong_way(self, state, zone, t):
        """Lawan arah di dalam zona: gerak selama kunjungan berlawanan dengan arah yang ditetapkan zona."""
        if state["wrong"] or zone.direction == "both" or not self.calibration.configured:
            return
        road = self._road()
        pts = state["pts"]
        if road is None or len(pts) < 5:
            return
        (_, x0, y0), (_, x1, y1) = pts[0], pts[-1]
        ds = (x1 - x0) * road.ux + (y1 - y0) * road.uy
        path = sum(math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(pts, pts[1:]))
        if abs(ds) < max(20.0, 0.12 * self._zone_diag(zone)) or abs(ds) < 0.7 * path:
            return  # belum cukup jauh atau zig-zag (kemungkinan salah lacak)
        if ("a" if ds > 0 else "b") == zone.direction:
            return
        state["wrong"] = True
        self._zone_stats[state["zone"]]["wrong"] += 1
        tr = state["tr"]
        if self.calibration.detect_in_zones and not tr.wrong_flagged:
            tr.wrong_flagged = True
            self._wrong_today += 1
            self._last_wrong_t = t
            self._add_event(t, "wrong", f"{CLASS_NAMES[tr.cls]} melawan arah di {zone.name}", zone.name, "high", track=tr, cls=tr.cls)

    def _update_zones(self, tracks, width, height, t):
        zones = self.calibration.zones
        if not zones:
            return
        seen = set()
        for tr in tracks:
            gx, gy = tr.ground
            nx, ny = gx / width, gy / height
            index = next((i for i, z in enumerate(zones) if z.contains(nx, ny)), None)
            state = self._zone_state.get(tr.id)
            seen.add(tr.id)
            if state is not None and index is not None and state["zone"] != index:
                self._finish_visit(state, t)
                del self._zone_state[tr.id]
                state = None
            if index is None:
                if state is not None:
                    state["inside"] = False
                    if t - state["last"] > ZONE_EXIT_GRACE:  # keluar sungguhan, bukan getar di tepi zona
                        self._finish_visit(state, t)
                        del self._zone_state[tr.id]
                continue
            if state is None:
                state = {"zone": index, "since": t, "last": t, "inside": True, "pts": [], "spd_sum": 0.0,
                         "spd_n": 0, "spd_max": 0.0, "wrong": False, "tr": tr}
                self._zone_state[tr.id] = state
                self._zone_stats[index]["entered"] += 1
            state["inside"] = True
            state["last"] = t
            state["tr"] = tr
            state["pts"].append((t, gx, gy))
            del state["pts"][:-80]
            if tr.speed_kmh is not None:
                state["spd_sum"] += tr.speed_kmh
                state["spd_n"] += 1
                state["spd_max"] = max(state["spd_max"], tr.speed_kmh)
            self._check_zone_wrong_way(state, zones[index], t)
        for tid in [k for k, s in self._zone_state.items() if k not in seen and t - s["last"] > self._max_age]:
            self._finish_visit(self._zone_state.pop(tid), t)

    def _zone_info(self, track_id, t):
        state = self._zone_state.get(track_id)
        if state is None or not state["inside"] or not self.calibration.zones:
            return {"zone": None, "dwell": None}
        return {"zone": self.calibration.zones[state["zone"]].name, "dwell": max(0.0, t - state["since"])}

    def _zones_snapshot(self):
        out = []
        now = {}
        for state in self._zone_state.values():
            if state["inside"]:
                now[state["zone"]] = now.get(state["zone"], 0) + 1
        for i, zone in enumerate(self.calibration.zones):
            stats = self._zone_stats[i] if i < len(self._zone_stats) else self._new_zone_stats()
            out.append({
                "name": zone.name, "color": zone.color, "direction": zone.direction,
                "now": now.get(i, 0), "entered": stats["entered"],
                "avg_dwell": stats["sum"] / stats["n"] if stats["n"] else None,
                "max_dwell": stats["max"] if stats["n"] else None,
                "total": stats["total"], "by_cls": dict(stats["by_cls"]),
                "avg_speed": stats["spd_sum"] / stats["spd_n"] if stats["spd_n"] else None,
                "max_speed": stats["spd_max"] if stats["spd_n"] else None,
                "speeding": stats["speeding"], "wrong": stats["wrong"],
            })
        return out

    # --- keluaran --------------------------------------------------------
    def overlay(self):
        """(daftar kotak untuk digambar, garis hitung dalam piksel, ukuran frame)."""
        with self._lock:
            if self._frame_size is None:
                return [], None, None
            road = RoadModel(self.calibration, *self._frame_size)
            return list(self._overlay), road.line_px(), self._frame_size

    def snapshot(self, t=None):
        with self._lock:
            t = self._clock() if t is None else t
            self._roll_day(t)
            road = self._road()
            self._prune_crossings(t)

            flow = len(self._crossings)
            speed_ready = road is not None and road.mpp is not None
            avg = self._avg_live_speed if speed_ready else None
            level = classify_traffic(avg, self._density, self.speed_limit, self._jam)

            directions = {}
            for key in ("a", "b"):
                samples = [sp for (ts, d, sp) in self._crossings if d == key and sp is not None]
                speed = sum(samples) / len(samples) if samples else None
                dens = self._dir_density[key]
                directions[key] = {
                    "speed": speed,
                    "density": dens,
                    "level": classify_traffic(speed, dens, self.speed_limit, self._dir_jam[key]),
                }

            hist_total = sum(self._hist)
            return {
                "ready": self._frames > 0,
                "frames": self._frames,
                "configured": self.calibration.configured,
                "speed_ready": speed_ready,
                "can_wrong_way": bool(road and road.can_detect_wrong_way),
                "density": self._density,
                "level": level,
                "avg_speed": avg,
                "flow": flow,
                "counts": {d: dict(c) for d, c in self._counts.items()},
                "directions": directions,
                "speed": {
                    "bins": list(self._hist),
                    "n": hist_total,
                    "avg": self._speed_sum / self._speed_n if self._speed_n else None,
                    "max": self._speed_max if self._speed_n else None,
                    "speeding": self._speeding,
                },
                "zones": self._zones_snapshot(),
                "wrong_today": self._wrong_today,
                "wrong_active": self._last_wrong_t is not None and t - self._last_wrong_t <= WRONG_WAY_ACTIVE,
                "events": [dict(e) for e in reversed(self._events)],  # terbaru dulu
                "dir_a": self.dir_a,
                "dir_b": self.dir_b,
                "speed_limit": self.speed_limit,
            }

    def series(self, points, step_minutes, t=None):
        """Data grafik: `points` interval berukuran `step_minutes`, berakhir sekarang (terlama dulu).

        Tiap elemen: {"classes": {kelas: n}, "total": n, "density": rata-rata|None}.
        """
        with self._lock:
            t = self._clock() if t is None else t
            now_minute = int(t // 60)
            result = []
            for i in range(points):
                end = now_minute - (points - 1 - i) * step_minutes
                start = end - step_minutes + 1
                classes = {k: 0 for k in CLASS_KEYS}
                d_sum, d_n = 0.0, 0
                for minute in range(start, end + 1):
                    bucket = self._buckets.get(minute)
                    if not bucket:
                        continue
                    for k, n in bucket["c"].items():
                        classes[k] = classes.get(k, 0) + n
                    d_sum += bucket["d"][0]
                    d_n += bucket["d"][1]
                result.append(
                    {"classes": classes, "total": sum(classes.values()), "density": d_sum / d_n if d_n else None}
                )
            return result

    def reset(self):
        """Hapus hitungan, grafik, dan kejadian (pelacak dibiarkan agar kendaraan di layar tetap terlacak)."""
        with self._lock:
            self._counts = _empty_counts()
            self._hist = [0] * len(SPEED_BINS)
            self._speed_sum, self._speed_n, self._speed_max = 0.0, 0, 0.0
            self._speeding = 0
            self._wrong_today = 0
            self._events.clear()
            self._buckets.clear()
            self._crossings.clear()
            self._macet_since = self._ok_since = None
            self._macet_logged = False
            self._reset_zones()

    # --- penyimpanan keadaan --------------------------------------------
    def export_state(self):
        with self._lock:
            return {
                "version": STATE_VERSION,
                "date": self._date,
                "counts": self._counts,
                "hist": self._hist,
                "speed_sum": self._speed_sum,
                "speed_n": self._speed_n,
                "speed_max": self._speed_max,
                "speeding": self._speeding,
                "wrong_today": self._wrong_today,
                "events": list(self._events),
                "buckets": {str(m): b for m, b in self._buckets.items()},
                "history": dict(self._history),
            }

    def load_state(self, state, t=None):
        """Pulihkan keadaan. Hitungan harian hanya dipulihkan bila tanggalnya hari ini."""
        try:
            if state.get("version") != STATE_VERSION:
                return False
            with self._lock:
                t = self._clock() if t is None else t
                for day, summary in (state.get("history") or {}).items():
                    if isinstance(summary, dict) and summary.get("date") == day:
                        self._history[day] = summary
                if state["date"] != self._today(t):  # server mati melewati tengah malam: arsipkan hari yang tertinggal
                    old = {int(m): b for m, b in state.get("buckets", {}).items()}
                    self._archive(build_day_summary(
                        state["date"], state["counts"], state["hist"], state["speed_sum"], state["speed_n"],
                        state["speed_max"], state["speeding"], state["wrong_today"], old))
                cutoff = int((t - BUCKET_KEEP_SECONDS) // 60)
                self._buckets = {
                    int(m): {"c": dict(b["c"]), "d": list(b["d"])}
                    for m, b in state.get("buckets", {}).items()
                    if int(m) >= cutoff
                }
                if state["date"] == self._today(t):
                    self._date = state["date"]
                    self._counts = {d: {k: int(state["counts"][d].get(k, 0)) for k in CLASS_KEYS} for d in ("a", "b")}
                    hist = list(state["hist"])
                    self._hist = (hist + [0] * len(SPEED_BINS))[: len(SPEED_BINS)]
                    self._speed_sum = float(state["speed_sum"])
                    self._speed_n = int(state["speed_n"])
                    self._speed_max = float(state["speed_max"])
                    self._speeding = int(state["speeding"])
                    self._wrong_today = int(state["wrong_today"])
                self._events = deque((dict(e) for e in state.get("events", [])), maxlen=MAX_EVENTS)
            return True
        except (KeyError, TypeError, ValueError, AttributeError):
            return False

    # --- internal --------------------------------------------------------
    @staticmethod
    def _today(t):
        return datetime.fromtimestamp(t).strftime("%Y-%m-%d")

    def _road(self):
        return RoadModel(self.calibration, *self._frame_size) if self._frame_size else None

    def _summary_now(self):
        return build_day_summary(self._date, self._counts, self._hist, self._speed_sum, self._speed_n,
                                 self._speed_max, self._speeding, self._wrong_today, self._buckets)

    def _archive(self, summary):
        if summary["total"] or summary["speeding"] or summary["wrong"]:  # hari kosong tidak disimpan
            self._history[summary["date"]] = summary
            for old in sorted(self._history)[:-HISTORY_DAYS]:
                del self._history[old]

    def daily_summary(self, date=None, t=None):
        """Ringkasan harian: hari ini (langsung) atau tanggal lampau dari riwayat. None bila tidak ada data."""
        with self._lock:
            t = self._clock() if t is None else t
            self._roll_day(t)
            if date is None or date == self._date:
                return self._summary_now()
            return self._history.get(date)

    def history_dates(self):
        with self._lock:
            return sorted(self._history)

    def _roll_day(self, t):
        today = self._today(t)
        if today != self._date:
            self._archive(self._summary_now())
            self._date = today
            self._counts = _empty_counts()
            self._hist = [0] * len(SPEED_BINS)
            self._speed_sum, self._speed_n, self._speed_max = 0.0, 0, 0.0
            self._speeding = 0
            self._wrong_today = 0

    def _bucket(self, t):
        minute = int(t // 60)
        bucket = self._buckets.get(minute)
        if bucket is None:
            bucket = self._buckets[minute] = {"c": {}, "d": [0.0, 0]}
            cutoff = int((t - BUCKET_KEEP_SECONDS) // 60)
            for old in [m for m in self._buckets if m < cutoff]:
                del self._buckets[old]
        return bucket

    def _prune_crossings(self, t):
        while self._crossings and t - self._crossings[0][0] > 60:
            self._crossings.popleft()

    def _speed_of(self, tr, road, t):
        if road.mpp is None:
            return None
        pts = [p for p in tr.points if t - p[0] <= SPEED_WINDOW]
        if len(pts) < 3 or pts[-1][0] - pts[0][0] < 0.6:
            return tr.speed_kmh
        dist = math.hypot(pts[-1][1] - pts[0][1], pts[-1][2] - pts[0][2])
        if dist < 3.0:  # getar kotak, bukan gerak
            dist = 0.0
        value = dist * road.mpp / (pts[-1][0] - pts[0][0]) * 3.6
        if value > MAX_PLAUSIBLE_KMH:
            return tr.speed_kmh
        return value if tr.speed_kmh is None else 0.6 * tr.speed_kmh + 0.4 * value

    @staticmethod
    def _direction_of(tr, road):
        if len(tr.points) < 4:
            return None
        (_, x0, y0), (_, x1, y1) = tr.points[0], tr.points[-1]
        ds = (x1 - x0) * road.ux + (y1 - y0) * road.uy
        if abs(ds) < max(8.0, 0.02 * road.length):
            return None
        return "a" if ds > 0 else "b"

    def _check_crossing(self, tr, s_prev, s, road, t):
        if tr.counted:
            return
        if s_prev < road.s0 <= s:
            direction = "a"
        elif s_prev > road.s0 >= s:
            direction = "b"
        else:
            return
        tr.counted = True
        self._register_pass(tr.cls, direction, tr.speed_kmh, t, self._lane(direction), tr)

    def _register_pass(self, cls, direction, speed, t, lane, tr=None):
        """Catat satu kendaraan yang lewat: hitungan per arah/kelas, arus, histogram kecepatan, dan pelanggaran."""
        self._counts[direction][cls] += 1
        bucket = self._bucket(t)
        bucket["c"][cls] = bucket["c"].get(cls, 0) + 1
        self._crossings.append((t, direction, speed))

        if speed is not None:
            self._speed_n += 1
            self._speed_sum += speed
            self._speed_max = max(self._speed_max, speed)
            idx = 0
            for i, (_, lower) in enumerate(SPEED_BINS):
                if speed >= lower:
                    idx = i
            self._hist[idx] += 1
            if speed > self.speed_limit:
                self._speeding += 1
                over = speed - self.speed_limit
                self._add_event(
                    t, "speed",
                    f"{CLASS_NAMES[cls]} {round(speed)} km/j (batas {self.speed_limit})",
                    lane,
                    "high" if over >= 20 else "mid" if over >= 10 else "low",
                    track=tr, speed=speed, cls=cls,
                )

    def _check_wrong_way(self, tr, road, t):
        if tr.wrong_flagged or not road.can_detect_wrong_way or len(tr.points) < 6:
            return
        pts = list(tr.points)
        x0, y0 = pts[0][1], pts[0][2]
        x1, y1 = pts[-1][1], pts[-1][2]
        ds = (x1 - x0) * road.ux + (y1 - y0) * road.uy
        path = sum(math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(pts, pts[1:]))
        if abs(ds) < max(30.0, 0.08 * road.length) or abs(ds) < 0.7 * path:
            return  # belum cukup jauh atau geraknya zig-zag (kemungkinan salah lacak)

        moving = 1 if ds > 0 else -1
        if road.one_way or road.median_t is None:
            expected = 1
        else:
            mean_t = sum(road.t(p[1], p[2]) for p in pts) / len(pts)
            side = 1 if mean_t >= road.median_t else -1
            if abs(mean_t - road.median_t) < 4.0:
                return  # di atas median: sisi tak jelas
            expected = 1 if side == road.a_side else -1
        if moving != expected:
            tr.wrong_flagged = True
            self._wrong_today += 1
            self._last_wrong_t = t
            lane = self._lane("a" if expected == 1 else "b")
            self._add_event(t, "wrong", f"{CLASS_NAMES[tr.cls]} melawan arah", lane, "high", track=tr, cls=tr.cls)

    def _update_density(self, tracks, frame_area, t):
        def area_of(tr):
            return tr.mask_area if self._mask_area and tr.mask_area else tr.area

        total = sum(area_of(tr) for tr in tracks)
        raw = min(100.0, total / (frame_area * self._full) * 100.0)
        self._density = raw if self._frames == 0 else 0.7 * self._density + 0.3 * raw
        for key in ("a", "b"):
            area = sum(area_of(tr) for tr in tracks if getattr(tr, "direction", None) == key)
            raw_dir = min(100.0, area / (frame_area * self._full / 2) * 100.0)
            self._dir_density[key] = 0.7 * self._dir_density[key] + 0.3 * raw_dir
        bucket = self._bucket(t)
        bucket["d"][0] += self._density
        bucket["d"][1] += 1

    @staticmethod
    def _is_crawling(tr, t):
        """True/False bila gerak track bisa dinilai (dalam panjang-badan per detik), else None."""
        pts = [p for p in tr.points if t - p[0] <= SPEED_WINDOW]
        if len(pts) < 3 or pts[-1][0] - pts[0][0] < 0.8:
            return None
        x1, y1, x2, y2 = tr.box
        body = math.sqrt(max((x2 - x1) * (y2 - y1), 1.0))
        dist = math.hypot(pts[-1][1] - pts[0][1], pts[-1][2] - pts[0][2])
        return dist / body / (pts[-1][0] - pts[0][0]) < SLOW_BODY_SPEED

    def _update_jam(self, tracks, t):
        """Porsi kendaraan yang merayap/diam, diperhalus. Tidak butuh skala meter."""
        def ratio(group):
            flags = [f for f in (self._is_crawling(tr, t) for tr in group) if f is not None]
            return sum(flags) / len(flags) if len(flags) >= MIN_TRACKS_FOR_JAM else None

        def smooth(old, new):
            if new is None:
                return None
            return new if old is None else 0.7 * old + 0.3 * new

        self._jam = smooth(self._jam, ratio(tracks))
        for key in ("a", "b"):
            self._dir_jam[key] = smooth(self._dir_jam[key], ratio([tr for tr in tracks if getattr(tr, "direction", None) == key]))

    def _update_live_speed(self, tracks, t):
        speeds = [tr.speed_kmh for tr in tracks if tr.speed_kmh is not None]
        if len(speeds) >= 2:
            self._avg_live_speed = sum(speeds) / len(speeds)
            return
        recent = [sp for (ts, _, sp) in self._crossings if sp is not None and t - ts <= 120]
        self._avg_live_speed = sum(recent) / len(recent) if len(recent) >= 3 else (speeds[0] if speeds else None)

    def _check_congestion(self, t, road):
        speed = self._avg_live_speed if road.mpp is not None else None
        macet = classify_traffic(speed, self._density, self.speed_limit, self._jam) == "macet"
        if macet:
            self._ok_since = None
            if self._macet_since is None:
                self._macet_since = t
            if not self._macet_logged and t - self._macet_since >= CONGESTION_HOLD:
                self._macet_logged = True
                self._add_event(t, "cong", f"Kepadatan {round(self._density)}% bertahan lebih dari {int(CONGESTION_HOLD)} detik",
                                "Kedua arah", "high")
        else:
            self._macet_since = None
            if self._ok_since is None:
                self._ok_since = t
            if t - self._ok_since >= CONGESTION_HOLD:
                self._macet_logged = False

    def _lane(self, direction):
        return f"Arah A · {self.dir_a}" if direction == "a" else f"Arah B · {self.dir_b}"

    def _add_event(self, t, type_, detail, lane, severity, *, track=None, speed=None, cls=None):
        self._events.append({"t": t, "type": type_, "detail": detail, "lane": lane, "severity": severity})
        sink = self.on_violation
        if sink is not None and type_ in ("speed", "wrong"):
            info = {"t": t, "type": type_, "detail": detail, "lane": lane, "severity": severity,
                    "speed": speed, "cls": CLASS_NAMES[cls] if cls is not None else ""}
            try:
                sink(info, tuple(track.box) if track is not None else None, self._frame_size)
            except Exception:  # noqa: BLE001  (klip gagal tak boleh mengganggu analitik)
                pass
