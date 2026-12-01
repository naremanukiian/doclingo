"""Django settings for the DocLingo relocation-document translation service."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path):
    """Minimal .env support: KEY=value lines, existing environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-insecure-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "documents",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "documents.context.ui",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

def _database():
    """DATABASE_URL=postgres://user:pass@host:5432/name enables PostgreSQL (SKIP LOCKED queue); default SQLite."""
    from urllib.parse import unquote, urlparse
    url = os.environ.get("DATABASE_URL")
    if url:
        u = urlparse(url)
        engine = {"postgres": "postgresql", "postgresql": "postgresql", "mysql": "mysql"}[u.scheme]
        return {"ENGINE": f"django.db.backends.{engine}", "NAME": u.path.lstrip("/"), "USER": unquote(u.username or ""),
                "PASSWORD": unquote(u.password or ""), "HOST": u.hostname or "", "PORT": str(u.port or ""),
                "CONN_MAX_AGE": 60}
    return {"ENGINE": "django.db.backends.sqlite3", "NAME": os.environ.get("DOCLINGO_DB", BASE_DIR / "db.sqlite3"),
            "OPTIONS": {"timeout": 30}}


DATABASES = {"default": _database()}

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "en"
LANGUAGES = [("hy", "Հայերեն"), ("en", "English"), ("ru", "Русский")]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Asia/Yerevan"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
WHITENOISE_USE_FINDERS = True        # serve app static files without collectstatic (dev + small deployments)
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.environ.get("DOCLINGO_MEDIA", BASE_DIR / "media"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/login/"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
# Behind HTTPS in production set DJANGO_HTTPS=1: redirect http -> https and send HSTS (left off for http://localhost)
if os.environ.get("DJANGO_HTTPS", "0") == "1":
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "31536000"))
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")   # TLS terminated by a reverse proxy
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
X_FRAME_OPTIONS = "DENY"

DATA_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024

# --- DocLingo pipeline configuration -------------------------------------
DOCLINGO = {
    # "auto" chains every configured engine: Claude -> Google -> DeepL -> MyMemory (free, no key) -> glossary.
    # Or force one: "claude", "google", "deepl", "mymemory", "libretranslate", "offline" (glossary only).
    "TRANSLATOR": os.environ.get("DOCLINGO_TRANSLATOR", "auto"),
    "ANTHROPIC_API_KEY": os.environ.get("ANTHROPIC_API_KEY", ""),
    "CLAUDE_MODEL": os.environ.get("DOCLINGO_CLAUDE_MODEL", "claude-sonnet-5-5"),
    "GOOGLE_TRANSLATE_API_KEY": os.environ.get("GOOGLE_TRANSLATE_API_KEY", ""),
    "LIBRETRANSLATE_URL": os.environ.get("LIBRETRANSLATE_URL", "http://localhost:5000"),
    "LIBRETRANSLATE_API_KEY": os.environ.get("LIBRETRANSLATE_API_KEY", ""),
    "DEEPL_API_KEY": os.environ.get("DEEPL_API_KEY", ""),
    "MYMEMORY_EMAIL": os.environ.get("MYMEMORY_EMAIL", ""),
    # Tesseract language packs to try, e.g. "eng+hye+rus+deu"
    "OCR_LANGS": os.environ.get("DOCLINGO_OCR_LANGS", "eng"),
    "OCR_DPI": int(os.environ.get("DOCLINGO_OCR_DPI", "300")),
    # "thread": jobs run in a background thread right after upload.
    # "worker": jobs wait in the DB queue for `manage.py run_worker`.
    # "sync":   jobs run inside the request (tests / debugging).
    "EXECUTION_MODE": os.environ.get("DOCLINGO_EXECUTION_MODE", "thread"),
    "MAX_ATTEMPTS": 3,
    "MAX_PAGES": int(os.environ.get("DOCLINGO_MAX_PAGES", "20")),
    # Public base URL printed in certificate QR codes
    "SITE_URL": os.environ.get("DOCLINGO_SITE_URL", "http://localhost:8000"),
    "ISSUER": os.environ.get("DOCLINGO_ISSUER", "DocLingo Certified Translation Service"),
    # 32-byte urlsafe-base64 Fernet key for encryption at rest (derived from SECRET_KEY if empty)
    "ENCRYPTION_KEY": os.environ.get("DOCLINGO_ENCRYPTION_KEY", ""),
    # Translator and notary must be different people
    "FOUR_EYES": os.environ.get("DOCLINGO_FOUR_EYES", "1") == "1",
    "SLA_HOURS": {"standard": 48, "express": 12},
    # Days after a job is closed before source scans and page images are destroyed (certificate stays verifiable)
    "RETENTION_DAYS": int(os.environ.get("DOCLINGO_RETENTION_DAYS", "90")),
    "WEBHOOK_RETRIES": 3,
    "WEBHOOK_BACKOFF": 1.0,
    # Finished translation: original spelling of names in brackets when the target uses another script
    # ("Պետրոսյան (PETROSYAN)"), and a copy of the original appended as an annex.
    "ORIGINAL_NAME_IN_BRACKETS": os.environ.get("DOCLINGO_ORIGINAL_NAME_IN_BRACKETS", "1") == "1",
    "ANNEX_ORIGINAL": os.environ.get("DOCLINGO_ANNEX_ORIGINAL", "1") == "1",
    # Fields below this OCR confidence are flagged for the reviewer.
    "LOW_CONFIDENCE": 70.0,
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"documents": {"handlers": ["console"], "level": "INFO"}},
}
