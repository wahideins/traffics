"""Pengaturan Django untuk TrafficSense (MySQL; akun lewat django.contrib.auth)."""
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .env import env_bool, env_int, env_list, env_str, load_env

BASE_DIR = Path(__file__).resolve().parent.parent

# Semua nilai penting (kunci rahasia, basis data, host, jalur data) dibaca dari berkas .env di folder proyek
# (salin .env.example menjadi .env). Variabel lingkungan sistem tetap lebih diutamakan daripada .env.
load_env(BASE_DIR / ".env")

# --- Keamanan -------------------------------------------------------------
_DEV_KEY = "dev-only-tidak-aman-isi-DJANGO_SECRET_KEY-di-.env"
SECRET_KEY = env_str("DJANGO_SECRET_KEY", _DEV_KEY)
DEBUG = env_bool("DJANGO_DEBUG", True)
if not DEBUG and (SECRET_KEY == _DEV_KEY or len(SECRET_KEY) < 32):
    raise ImproperlyConfigured("DJANGO_SECRET_KEY di .env wajib diisi (min. 32 karakter) bila DJANGO_DEBUG=0.")
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")  # mis. https://cctv.contoh.id (di belakang proxy HTTPS)

# --- Aplikasi -------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "apps.dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "config.middleware.LoginRequiredMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "config.middleware.StaticRevalidateMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "config.context.assets",
            ],
        },
    },
]

# --- Basis data -------------------------------------------------------------
# Bawaan MySQL/MariaDB. Untuk uji coba cepat tanpa MySQL: TRAFFICSENSE_DB=sqlite.
# Kamera, pengaturan, keadaan analitik, indeks rekaman/klip, dan akun semuanya di sini;
# hanya berkas video dan model deteksi yang tetap di disk.
try:
    import MySQLdb  # noqa: F401  (mysqlclient)
except ImportError:
    try:  # cadangan murni-Python bila mysqlclient sulit dipasang (mis. Windows tanpa wheel)
        import pymysql

        pymysql.version_info = (2, 2, 1, "final", 0)
        pymysql.install_as_MySQLdb()
    except ImportError:
        pass

if env_str("TRAFFICSENSE_DB", "mysql").lower() == "sqlite":
    (BASE_DIR / "data").mkdir(exist_ok=True)  # folder harus ada sebelum SQLite membuat berkasnya
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "data" / "db.sqlite3"}}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": env_str("TRAFFICSENSE_DB_NAME", "trafficsense"),
            "USER": env_str("TRAFFICSENSE_DB_USER", "trafficsense"),
            "PASSWORD": env_str("TRAFFICSENSE_DB_PASSWORD", ""),
            "HOST": env_str("TRAFFICSENSE_DB_HOST", "127.0.0.1"),
            "PORT": env_str("TRAFFICSENSE_DB_PORT", "3306"),
            "OPTIONS": {"charset": "utf8mb4"},
            "CONN_MAX_AGE": 60,
            "CONN_HEALTH_CHECKS": True,
        }
    }

# --- Akun dan sesi ------------------------------------------------------------
LOGIN_URL = "/masuk/"
LOGIN_REDIRECT_URL = "/dashboard/"

# Django memakai "same-origin" secara bawaan sehingga browser tidak mengirim Referer ke server peta,
# dan OpenStreetMap menolak tile tanpa Referer (403 "Access blocked"). Kirim asal situs saja.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

# Sumber peta landing. Bawaan OpenStreetMap (hanya untuk pemakaian ringan, lihat operations.osmfoundation.org/policies/tiles).
# Untuk lalu lintas besar pakai penyedia tile sendiri/berbayar, mis. TRAFFICSENSE_TILE_URL="https://.../{z}/{x}/{y}.png".
LANDING_TILE_URL = env_str("TRAFFICSENSE_TILE_URL", "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
LANDING_TILE_ATTRIBUTION = env_str(
    "TRAFFICSENSE_TILE_ATTRIBUTION", '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>')

# Landing page (peta + CCTV tanpa deteksi) terbuka untuk umum. Set TRAFFICSENSE_LANDING_PUBLIC=0 agar butuh login.
LANDING_MAX_STREAMS = env_int("TRAFFICSENSE_LANDING_MAX_STREAMS", 20)  # penonton live view bersamaan
LANDING_PUBLIC = env_bool("TRAFFICSENSE_LANDING_PUBLIC", True)
SESSION_COOKIE_AGE = env_int("TRAFFICSENSE_SESSION_HOURS", 8) * 3600
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", False)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Lokalisasi -----------------------------------------------------------
LANGUAGE_CODE = env_str("DJANGO_LANGUAGE_CODE", "id")
TIME_ZONE = env_str("DJANGO_TIME_ZONE", "Asia/Jakarta")
USE_I18N = True
USE_TZ = True

# --- Berkas statis --------------------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CAMERA_STORE_PATH = Path(env_str("TRAFFICSENSE_CAMERA_STORE", str(BASE_DIR / "data" / "cameras.json")))
STATE_DIR = Path(env_str("TRAFFICSENSE_STATE_DIR", str(BASE_DIR / "data" / "analytics")))

# Lokasi berkas lama (hanya dibaca perintah `manage.py import_data_lama`) dan folder model.
SETTINGS_PATH = Path(env_str("TRAFFICSENSE_SETTINGS", str(BASE_DIR / "data" / "settings.json")))
MODELS_DIR = Path(env_str("TRAFFICSENSE_MODELS_DIR", str(BASE_DIR / "data" / "models")))

# Rekaman video dan klip: berkas di folder ini (indeksnya ada di basis data); RECORDINGS_DB hanya untuk impor data lama.
RECORDINGS_DIR = Path(env_str("TRAFFICSENSE_RECORDINGS_DIR", str(BASE_DIR / "data" / "recordings")))
RECORDINGS_DB = Path(env_str("TRAFFICSENSE_RECORDINGS_DB", str(BASE_DIR / "data" / "recordings.sqlite3")))
