"""Pembaca berkas .env tanpa dependensi tambahan.

Format: KUNCI=nilai, satu per baris. Komentar diawali #, nilai boleh dikutip ("..." atau '...'),
awalan `export ` diabaikan. Variabel yang sudah ada di lingkungan sistem tidak ditimpa
(jadi `set VAR=...` / env server tetap menang atas .env).
"""
import os
import re
from pathlib import Path

_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")


def parse_env(text):
    values = {}
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        m = _LINE.match(raw)
        if not m:
            continue
        key, value = m.groups()
        if value[:1] in ("'", '"') and value.count(value[0]) >= 2:
            quote = value[0]
            value = value[1 : value.index(quote, 1)]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()  # komentar di akhir baris
        values[key] = value
    return values


def load_env(path, environ=None):
    """Baca `path` ke `environ` (bawaan os.environ) tanpa menimpa yang sudah ada. Kembalikan dict yang dimuat."""
    environ = os.environ if environ is None else environ
    path = Path(path)
    if not path.is_file():
        return {}
    loaded = {}
    for key, value in parse_env(path.read_text(encoding="utf-8-sig")).items():
        if key not in environ:
            environ[key] = value
            loaded[key] = value
    return loaded


def env_str(name, default="", environ=None):
    return (os.environ if environ is None else environ).get(name, default)


def env_bool(name, default=False, environ=None):
    value = (os.environ if environ is None else environ).get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def env_int(name, default, environ=None):
    value = (os.environ if environ is None else environ).get(name)
    try:
        return int(value) if value not in (None, "") else default
    except ValueError:
        return default


def env_list(name, default="", environ=None):
    return [x.strip() for x in env_str(name, default, environ).split(",") if x.strip()]
