"""Satu perekam per kamera, plus toko indeks bersama."""
import threading

from .config import RecordingConfig, load_config
from .clips import ClipRecorder
from .db_store import DbRecordingStore, DbViolationStore
from .recorder import CameraRecorder
from .store import RecordingStore
from .violations import ViolationStore

_lock = threading.RLock()
_manager = None
_paths = {"db": None, "root": None}


def configure(root, db_path=None):
    """Set folder rekaman. Tanpa db_path: indeks di MySQL (ORM Django); dengan db_path: SQLite (uji)."""
    _paths["db"], _paths["root"] = db_path, root
    reset_recording_manager()


def _effective_config() -> RecordingConfig:
    try:
        from ..services import app_settings

        return app_settings.effective_recording_config()
    except ImportError:
        return load_config()


class RecordingManager:
    def __init__(self, config=None, store=None, recorder_factory=CameraRecorder, clip_factory=ClipRecorder):
        self.config = config or _effective_config()
        self._store = store
        self._factory = recorder_factory
        self._recorders = {}
        self._clips = {}
        self._violations = None
        self._clip_factory = clip_factory
        self._lock = threading.RLock()

    @property
    def enabled(self):
        return self.config.enabled

    @property
    def store(self) -> RecordingStore:
        with self._lock:
            if self._store is None:
                from pathlib import Path

                root = Path(_paths["root"] or Path.cwd() / "data" / "recordings")
                if _paths["db"]:
                    self._store = RecordingStore(_paths["db"], root)
                else:
                    self._store = DbRecordingStore(root)
                    self._store.recover()
            return self._store

    @property
    def clips_enabled(self):
        return self.config.clips_enabled

    @property
    def violations(self) -> ViolationStore:
        with self._lock:
            if self._violations is None:
                if _paths["db"]:
                    self._violations = ViolationStore(self.store)
                else:
                    self._violations = DbViolationStore(self.store)
                    self._violations.recover()
            return self._violations

    def clip_recorder(self, camera):
        """Perekam klip pelanggaran kamera (dibuat bila perlu). None bila dimatikan."""
        if not self.clips_enabled:
            return None
        with self._lock:
            rec = self._clips.get(camera)
            if rec is None:
                rec = self._clips[camera] = self._clip_factory(camera, self.store, self.violations, self.config)
            return rec

    def recorder(self, camera):
        """Perekam kamera (dibuat bila perlu). None bila perekaman dimatikan."""
        if not self.enabled:
            return None
        with self._lock:
            rec = self._recorders.get(camera)
            if rec is None:
                rec = self._recorders[camera] = self._factory(camera, self.store, self.config)
            return rec

    def is_recording(self, camera):
        rec = self._recorders.get(camera)
        return bool(rec and rec.recording)

    def stop(self, camera):
        with self._lock:
            rec = self._recorders.pop(camera, None)
            clip = self._clips.pop(camera, None)
        for item in (rec, clip):
            if item is not None:
                item.stop()

    def shutdown(self):
        with self._lock:
            codes = list(set(self._recorders) | set(self._clips))
        for code in codes:
            self.stop(code)
        with self._lock:
            if self._store is not None:
                self._store.close()
                self._store = None
                self._violations = None


def get_recording_manager() -> RecordingManager:
    global _manager
    with _lock:
        if _manager is None:
            _manager = RecordingManager()
        return _manager


def reset_recording_manager():
    global _manager
    with _lock:
        old, _manager = _manager, None
    if old is not None:
        old.shutdown()
