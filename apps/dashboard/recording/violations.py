"""Catatan pelanggaran beserta klipnya (tabel SQLite yang sama dengan indeks rekaman)."""
import os

SCHEMA = """
CREATE TABLE IF NOT EXISTS violations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    camera TEXT NOT NULL,
    t REAL NOT NULL,
    type TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    lane TEXT NOT NULL DEFAULT '',
    severity TEXT NOT NULL DEFAULT 'low',
    speed REAL,
    cls TEXT NOT NULL DEFAULT '',
    clip_path TEXT,
    thumb_path TEXT,
    clip_bytes INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending'
);
CREATE INDEX IF NOT EXISTS idx_vio_time ON violations (t DESC);
CREATE INDEX IF NOT EXISTS idx_vio_camera ON violations (camera, t DESC);
"""
COLUMNS = ("id", "camera", "t", "type", "detail", "lane", "severity", "speed", "cls",
           "clip_path", "thumb_path", "clip_bytes", "status", "verification", "verified_at", "verified_note", "verified_by")
VERIFICATIONS = ("unverified", "confirmed", "rejected")
NOTE_MAX = 300
# Kolom yang ditambahkan setelah rilis pertama: dimigrasikan pada basis data lama.
MIGRATIONS = (
    ("verification", "TEXT NOT NULL DEFAULT 'unverified'"),
    ("verified_at", "REAL"),
    ("verified_note", "TEXT NOT NULL DEFAULT ''"),
    ("verified_by", "TEXT NOT NULL DEFAULT ''"),
)


class ViolationStore:
    def __init__(self, store):
        self._s = store
        with store.lock:
            store.db.executescript(SCHEMA)
            have = {r["name"] for r in store.db.execute("PRAGMA table_info(violations)").fetchall()}
            for name, ddl in MIGRATIONS:
                if name not in have:
                    store.db.execute(f"ALTER TABLE violations ADD COLUMN {name} {ddl}")
            # Klip yang belum selesai saat server mati tak akan pernah selesai.
            store.db.execute("UPDATE violations SET status = 'failed' WHERE status = 'pending'")
            store.db.commit()

    def add(self, camera, info):
        with self._s.lock:
            cur = self._s.db.execute(
                "INSERT INTO violations (camera, t, type, detail, lane, severity, speed, cls) VALUES (?,?,?,?,?,?,?,?)",
                (camera, info["t"], info["type"], info.get("detail", ""), info.get("lane", ""),
                 info.get("severity", "low"), info.get("speed"), info.get("cls", "")),
            )
            self._s.db.commit()
            return cur.lastrowid

    def set_clip(self, ids, clip_rel, thumb_rel, status):
        size = 0
        if clip_rel:
            try:
                size = os.path.getsize(self._s.full_path(clip_rel))
            except (OSError, ValueError):
                size = 0
        with self._s.lock:
            self._s.db.executemany(
                "UPDATE violations SET clip_path = ?, thumb_path = ?, clip_bytes = ?, status = ? WHERE id = ?",
                [(clip_rel, thumb_rel, size, status, i) for i in ids],
            )
            self._s.db.commit()

    def get(self, vid):
        with self._s.lock:
            row = self._s.db.execute("SELECT * FROM violations WHERE id = ?", (vid,)).fetchone()
        return {c: row[c] for c in COLUMNS} if row else None

    def verify(self, vid, decision, note="", now=None, by=""):
        """Tandai hasil pemeriksaan manual. decision: confirmed | rejected | unverified (reset)."""
        import time

        if decision not in VERIFICATIONS:
            raise ValueError("Keputusan tidak dikenal.")
        note = (note or "").strip()[:NOTE_MAX]
        with self._s.lock:
            cur = self._s.db.execute(
                "UPDATE violations SET verification = ?, verified_at = ?, verified_note = ?, verified_by = ? WHERE id = ? AND status != 'pending'",
                (decision, None if decision == "unverified" else (now or time.time()),
                 "" if decision == "unverified" else note,
                 "" if decision == "unverified" else (by or "")[:150], vid),
            )
            self._s.db.commit()
            return cur.rowcount > 0

    def counts_by_verification(self):
        with self._s.lock:
            rows = self._s.db.execute("SELECT verification, COUNT(*) AS n FROM violations GROUP BY verification").fetchall()
        out = {v: 0 for v in VERIFICATIONS}
        out.update({r["verification"]: r["n"] for r in rows})
        return out

    def list(self, camera=None, type_=None, verification=None, limit=50, offset=0):
        where, args = [], []
        if verification:
            where.append("verification = ?"); args.append(verification)
        if camera:
            where.append("camera = ?"); args.append(camera)
        if type_:
            where.append("type = ?"); args.append(type_)
        sql = "SELECT * FROM violations" + (" WHERE " + " AND ".join(where) if where else "")
        sql += " ORDER BY t DESC LIMIT ? OFFSET ?"
        with self._s.lock:
            rows = self._s.db.execute(sql, args + [int(limit), int(offset)]).fetchall()
        return [{c: r[c] for c in COLUMNS} for r in rows]

    def count(self, camera=None, type_=None, verification=None):
        where, args = [], []
        for col, val in (("verification", verification), ("camera", camera), ("type", type_)):
            if val:
                where.append(f"{col} = ?"); args.append(val)
        sql = "SELECT COUNT(*) FROM violations" + (" WHERE " + " AND ".join(where) if where else "")
        with self._s.lock:
            return self._s.db.execute(sql, args).fetchone()[0]

    def total_bytes(self):
        """Ukuran klip unik (satu berkas bisa dipakai beberapa pelanggaran yang berdekatan)."""
        with self._s.lock:
            rows = self._s.db.execute("SELECT clip_path, clip_bytes FROM violations WHERE clip_path IS NOT NULL").fetchall()
        return sum({r["clip_path"]: r["clip_bytes"] for r in rows}.values())

    def delete(self, vid):
        """Hapus catatan; berkas klip ikut dihapus bila tak dipakai catatan lain."""
        with self._s.lock:
            row = self._s.db.execute("SELECT clip_path, thumb_path, status FROM violations WHERE id = ?", (vid,)).fetchone()
            if row is None or row["status"] == "pending":
                return False
            self._s.db.execute("DELETE FROM violations WHERE id = ?", (vid,))
            shared = row["clip_path"] and self._s.db.execute(
                "SELECT 1 FROM violations WHERE clip_path = ? LIMIT 1", (row["clip_path"],)).fetchone()
            self._s.db.commit()
        if not shared:
            for rel in (row["clip_path"], row["thumb_path"]):
                if rel:
                    try:
                        self._s.full_path(rel).unlink()
                    except (OSError, ValueError):
                        pass
        return True

    def enforce_limit(self, max_bytes):
        if max_bytes <= 0:
            return 0
        removed = 0
        while self.total_bytes() > max_bytes:
            with self._s.lock:
                row = self._s.db.execute(
                    "SELECT id FROM violations WHERE status != 'pending' AND clip_path IS NOT NULL "
                    "ORDER BY CASE verification WHEN 'rejected' THEN 0 WHEN 'unverified' THEN 1 ELSE 2 END, t ASC LIMIT 1").fetchone()
            if row is None or not self.delete(row["id"]):
                break
            removed += 1
        return removed
