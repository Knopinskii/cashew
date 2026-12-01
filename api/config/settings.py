from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv
import dj_database_url
import sentry_sdk
from django.core.exceptions import ImproperlyConfigured
import os
load_dotenv()


def env_list(name):
    value = os.getenv(name, "")
    return [item.strip() for item in value.split(",") if item.strip()]


SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured("SECRET_KEY is not set. Add it to api/.env")
# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


DEBUG = os.getenv("DEBUG") == "True"

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS")

# Only on the server: local development runs on plain http://localhost.
if not DEBUG:
    # Caddy terminates TLS and talks plain http to Django, so without this
    # Django never sees a "secure" request and sends no HSTS header at all.
    # Safe to trust: the api container only listens on 127.0.0.1, so Caddy
    # is the only thing that can set this header.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    # An hour on purpose. Browsers remember HSTS for this long, so a mistake
    # fixes itself quickly; raise it (a day, then a year) once it has proven fine.
    SECURE_HSTS_SECONDS = 3600
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

SILENCED_SYSTEM_CHECKS = [
    "security.W008",  # Caddy already redirects http to https before Django sees it
    "security.W005",  # HSTS for subdomains: nothing to protect, and hard to undo
    "security.W021",  # HSTS preload list: effectively permanent, not worth it here
]

# Enable Banking: the application id and the path to its private key (a .pem
# file kept on the server, never in the repo). Banking calls fail loudly if unset.
ENABLE_BANKING_APP_ID = os.getenv("ENABLE_BANKING_APP_ID")
ENABLE_BANKING_KEY_PATH = os.getenv("ENABLE_BANKING_KEY_PATH")
# Where the bank sends the user back to; must be whitelisted in the Control Panel.
BANK_REDIRECT_URL = os.getenv("BANK_REDIRECT_URL", "http://localhost:5173/bank/callback")

# Off unless SENTRY_DSN is set, so local runs and CI never report anything.
# The SDK collects cookies, headers (incl. Authorization) and request bodies by
# default; here that means tokens and transaction data, so all of it is off.
SENTRY_DSN = os.getenv("SENTRY_DSN")
if SENTRY_DSN:
    sentry_sdk.init(
        dsn=SENTRY_DSN,
        environment="development" if DEBUG else "production",
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_headers": {"request": {"mode": "off"}},
            "url_query_params": {"mode": "off"},
            "http_bodies": [],
            "max_request_body_size": "never",
        },
    )


# Application definition

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third party
    "corsheaders",
    "rest_framework",
    "rest_framework.authtoken",
    # local
    "users",
    "finance",
    "banking",
    'core',
    # auth
    'djoser',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',


]

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    # An unbounded list endpoint is a promise you cannot keep: it works for a
    # month of data and times out after a year of it.
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 50,
    # Per client address. Five a minute is invisible to a person mistyping a
    # password and useless to a script guessing thousands.
    'DEFAULT_THROTTLE_RATES': {'login': '5/min'},
    # Behind Caddy every request arrives from Caddy's address; one proxy means
    # "trust the last X-Forwarded-For entry", which is the real client.
    'NUM_PROXIES': 1,
}

SIMPLE_JWT = {
    'AUTH_HEADER_TYPES': ('JWT',),
    # Short access, long refresh. A 24 hour access token stays useful to
    # whoever takes it for a whole day; an hour narrows that window, and the
    # frontend renews it in the background so nobody notices. The refresh token
    # is what keeps the user signed in, which is why it outlives it by a month.
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=1),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=30),
    # Every refresh hands out a new refresh token and burns the old one, so a
    # copy of the cookie that leaks is useful until the real owner next opens
    # the app, not for the full thirty days.
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
}

DJOSER = {
    'LOGIN_FIELD': 'email',
}


AUTH_USER_MODEL = 'users.User'

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")
# The refresh token travels in a cookie, which the browser only sends with
# cross-origin requests when the server allows credentials. That is safe with an
# explicit origin list (never "*") like the one above.
CORS_ALLOW_CREDENTIALS = True

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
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
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASES = {
    "default": dj_database_url.config(default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
}


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = "static/"

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
