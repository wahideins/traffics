"""Pengaturan Django untuk TrafficSense (MySQL; akun lewat django.contrib.auth)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# --- Keamanan -------------------------------------------------------------
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-ganti-di-produksi")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [
    host
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host
]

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

if os.environ.get("TRAFFICSENSE_DB", "mysql").lower() == "sqlite":
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "data" / "db.sqlite3"}}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.environ.get("TRAFFICSENSE_DB_NAME", "traffics"),
            "USER": os.environ.get("TRAFFICSENSE_DB_USER", "wahideins"),
            "PASSWORD": os.environ.get("TRAFFICSENSE_DB_PASSWORD", "177013"),
            "HOST": os.environ.get("TRAFFICSENSE_DB_HOST", "10.10.10.221"),
            "PORT": os.environ.get("TRAFFICSENSE_DB_PORT", "3306"),
            "OPTIONS": {"charset": "utf8mb4"},
            "CONN_MAX_AGE": 60,
            "CONN_HEALTH_CHECKS": True,
        }
    }

# --- Akun dan sesi ------------------------------------------------------------
LOGIN_URL = "/masuk/"
LOGIN_REDIRECT_URL = "/"
SESSION_COOKIE_AGE = 8 * 3600
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = os.environ.get("DJANGO_SECURE_COOKIES", "0") == "1"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Lokalisasi -----------------------------------------------------------
LANGUAGE_CODE = "id"
TIME_ZONE = "Asia/Jakarta"
USE_I18N = True
USE_TZ = True

# --- Berkas statis --------------------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CAMERA_STORE_PATH = Path(os.environ.get("TRAFFICSENSE_CAMERA_STORE", BASE_DIR / "data" / "cameras.json"))
STATE_DIR = Path(os.environ.get("TRAFFICSENSE_STATE_DIR", BASE_DIR / "data" / "analytics"))

# Lokasi berkas lama (hanya dibaca perintah `manage.py import_data_lama`) dan folder model.
SETTINGS_PATH = Path(os.environ.get("TRAFFICSENSE_SETTINGS", BASE_DIR / "data" / "settings.json"))
MODELS_DIR = Path(os.environ.get("TRAFFICSENSE_MODELS_DIR", BASE_DIR / "data" / "models"))

# Rekaman video dan klip: berkas di folder ini (indeksnya ada di basis data); RECORDINGS_DB hanya untuk impor data lama.
RECORDINGS_DIR = Path(os.environ.get("TRAFFICSENSE_RECORDINGS_DIR", BASE_DIR / "data" / "recordings"))
RECORDINGS_DB = Path(os.environ.get("TRAFFICSENSE_RECORDINGS_DB", BASE_DIR / "data" / "recordings.sqlite3"))
