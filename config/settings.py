"""
Django settings for Shellui hosting-service.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tomllib
from datetime import timedelta
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured
from shellui_django.admin_sso import admin_sso_from_env

from config.cookies import cookie_name
from config.s3utils import (
    infer_addressing_style,
    infer_s3_region,
    normalize_custom_domain,
    normalize_s3_endpoint,
)

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / '.env')


def _env_csv(name, default):
    raw = os.getenv(name, '').strip()
    if not raw:
        return list(default)
    return [item.strip() for item in raw.split(',') if item.strip()]


_DURATION_RE = re.compile(r'^(\d+(?:\.\d+)?)(s|m|h|d)?$', re.IGNORECASE)
_DURATION_UNITS = {
    's': 1,
    'm': 60,
    'h': 3600,
    'd': 86400,
}


def _env_duration(name, default):
    raw = os.getenv(name, '').strip()
    if not raw:
        return default
    match = _DURATION_RE.fullmatch(raw)
    if not match:
        raise ImproperlyConfigured(
            f'{name} must be a duration like 30s, 5m, 2h, or 7d (bare integer = seconds). '
            f'Got: {raw!r}'
        )
    amount = float(match.group(1))
    unit = (match.group(2) or 's').lower()
    if amount <= 0:
        raise ImproperlyConfigured(f'{name} must be greater than zero. Got: {raw!r}')
    return timedelta(seconds=amount * _DURATION_UNITS[unit])


def _env_float(name, default):
    raw = os.getenv(name, '').strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ImproperlyConfigured(f'{name} must be a number. Got: {raw!r}') from exc


def _env_int(name, default):
    raw = os.getenv(name, '').strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ImproperlyConfigured(f'{name} must be an integer. Got: {raw!r}') from exc


def _env_bool(name, default: bool) -> bool:
    raw = os.getenv(name, '').strip()
    if not raw:
        return default
    return raw.lower() in {'1', 'true', 'yes', 'on'}


def _celery_broker_url(redis_url: str, override: str) -> str:
    """Broker for the scheduled jobs: ``CELERY_BROKER_URL`` when set, else ``REDIS_URL``."""
    return (override or '').strip() or (redis_url or '').strip()


def scheduled_jobs_beat_schedule() -> dict:
    """
    Celery beat entries for the scheduled jobs.

    ``expires`` drops a message that waited longer than its period (worker down or
    busy), so a backlog never turns into a burst of runs.
    """
    from celery.schedules import crontab

    return {
        'purge-deleted-companies': {
            'task': 'actions.purge_deleted_companies',
            'schedule': timedelta(seconds=60),
            'options': {'expires': 55},
        },
        'retry-webhooks': {
            'task': 'actions.retry_webhooks',
            'schedule': timedelta(seconds=60),
            'options': {'expires': 55},
        },
        'purge-expired-data': {
            'task': 'actions.purge_expired_data',
            # Hourly at minute 17: off the top of the hour, where many jobs start.
            'schedule': crontab(minute=17),
            'options': {'expires': 3000},
        },
    }


def _caches_config(redis_url: str) -> dict:
    """
    Shared cache for hosting rate limits (deploy, upload, destructive, access request).

    When ``REDIS_URL`` is set, use Django's Redis backend (requires the ``redis`` package).
    Otherwise use in-process LocMem (fine for single-process dev; not shared across Gunicorn workers).
    """
    if redis_url:
        return {
            'default': {
                'BACKEND': 'django.core.cache.backends.redis.RedisCache',
                'LOCATION': redis_url,
            }
        }
    return {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'hosting-service',
        }
    }


def _env_bytes(name, default):
    raw = os.getenv(name, '').strip()
    if not raw:
        return default
    match = re.fullmatch(r'(\d+)([KkMmGgTt])?', raw)
    if not match:
        raise ImproperlyConfigured(
            f'{name} must be an integer byte count or size like 10G, 500M. Got: {raw!r}'
        )
    amount = int(match.group(1))
    unit = (match.group(2) or '').upper()
    multipliers = {'': 1, 'K': 1024, 'M': 1024**2, 'G': 1024**3, 'T': 1024**4}
    return amount * multipliers[unit]


_secret_key = os.getenv('SECRET_KEY', '').strip()
if not _secret_key:
    raise ImproperlyConfigured(
        '\n'
        'SECRET_KEY is not set. hosting-service cannot start.\n'
        '\n'
        'How to fix:\n'
        '  1. Copy the example env file:\n'
        '       cp .env.example .env\n'
        '  2. Set SECRET_KEY in .env.\n'
        '  3. Generate a strong key:\n'
        '       python -c "from django.core.management.utils import '
        'get_random_secret_key; print(get_random_secret_key())"\n'
    )
SECRET_KEY = _secret_key

DEBUG = os.getenv('DEBUG', 'false').strip().lower() in {'1', 'true', 'yes', 'on'}
# One-time web bootstrap token for creating the first superuser when DEBUG=false.
SETUP_TOKEN = os.getenv('SETUP_TOKEN', '').strip()
LOG_LEVEL = os.getenv('LOG_LEVEL', 'DEBUG' if DEBUG else 'INFO').strip().upper() or (
    'DEBUG' if DEBUG else 'INFO'
)

ALLOWED_HOSTS = _env_csv('ALLOWED_HOSTS', ('localhost', '127.0.0.1'))
CSRF_TRUSTED_ORIGINS = _env_csv(
    'CSRF_TRUSTED_ORIGINS',
    (
        'http://localhost:8002',
        'http://127.0.0.1:8002',
        'http://localhost:8003',
        'http://127.0.0.1:8003',
        'http://localhost:4000',
        'http://127.0.0.1:4000',
        'http://localhost:5173',
        'http://127.0.0.1:5173',
        'http://localhost:5174',
        'http://127.0.0.1:5174',
        'https://admin.shellui.com',
    ),
)
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Reverse proxies that may set X-Forwarded-For (IPs or CIDRs). Empty = trust REMOTE_ADDR only.
# See docs/security-hardening.md.
TRUSTED_PROXY_IPS = _env_csv('TRUSTED_PROXY_IPS', ())


def _project_version():
    pyproject = BASE_DIR / 'pyproject.toml'
    with pyproject.open('rb') as fh:
        data = tomllib.load(fh)
    version = str(data.get('project', {}).get('version', '')).strip()
    if not version:
        raise ImproperlyConfigured(f'project.version is missing in {pyproject}')
    return version


VERSION = _project_version()

INSTALLED_APPS = [
    # Before django.contrib.admin: its admin/login.html adds Connect with Shellui.
    'shellui_django.admin_sso',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'corsheaders',
    'rest_framework',
    'drf_spectacular',
    'drf_spectacular_sidecar',
    'storages',
    'apps.authapi',
    'apps.hosting',
    'apps.actions',
]

# Django admin sign-in with a Shellui identity staff account. Off until ADMIN_SSO_CLIENT_ID is set.
SHELLUI_ADMIN_SSO = admin_sso_from_env(
    {
        'ADMIN_SSO_CLIENT_ID': os.getenv('ADMIN_SSO_CLIENT_ID', ''),
        'ADMIN_SSO_CLIENT_SECRET': os.getenv('ADMIN_SSO_CLIENT_SECRET', ''),
        'ADMIN_SSO_ISSUER': os.getenv('ADMIN_SSO_ISSUER', ''),
        'ADMIN_SSO_JWKS': os.getenv('ADMIN_SSO_JWKS', ''),
        'ADMIN_SSO_REDIRECT_URI': os.getenv('ADMIN_SSO_REDIRECT_URI', ''),
        'ADMIN_SSO_TOKEN_BASE_URL': os.getenv('ADMIN_SSO_TOKEN_BASE_URL', ''),
    },
    debug=DEBUG,
)
# With a client ID, true turns the username and password form off: Connect with Shellui only.
ADMIN_SSO_ONLY = _env_bool('ADMIN_SSO_ONLY', False)
if ADMIN_SSO_ONLY:
    # The admin session lasts 1 hour, since no back-channel logout ends it when staff is removed on identity.
    ADMIN_SSO_SESSION_AGE = 3600

# Shellui Actions (webhook outbox)
ACTIONS_OUTBOX_MAX_ATTEMPTS = _env_int('ACTIONS_OUTBOX_MAX_ATTEMPTS', 8)
ACTIONS_WEBHOOK_TIMEOUT_SECONDS = _env_float('ACTIONS_WEBHOOK_TIMEOUT_SECONDS', 5.0)
ACTIONS_WEBHOOK_RETRY_LEASE_SECONDS = _env_int('ACTIONS_WEBHOOK_RETRY_LEASE_SECONDS', 120)
ACTIONS_WEBHOOK_DISPATCH_WORKERS = _env_int('ACTIONS_WEBHOOK_DISPATCH_WORKERS', 4)
ACTIONS_WEBHOOK_SYNC_DELIVERY = _env_bool('ACTIONS_WEBHOOK_SYNC_DELIVERY', False)
ACTIONS_WEBHOOK_ALLOW_PRIVATE = _env_bool('ACTIONS_WEBHOOK_ALLOW_PRIVATE', DEBUG)
# Days kept in the event log and webhook delivery history; `manage.py purge_expired_data` deletes older rows.
EVENT_LOG_RETENTION_DAYS = _env_int('EVENT_LOG_RETENTION_DAYS', 7)

# email-service event ingest. An empty API key disables forwarding (nothing is sent).
EMAIL_SERVICE_URL = (
    os.getenv('EMAIL_SERVICE_URL', 'https://email.shellui.com').strip().rstrip('/') or 'https://email.shellui.com'
)
EMAIL_SERVICE_API_KEY = os.getenv('EMAIL_SERVICE_API_KEY', '').strip()
# Private and loopback EMAIL_SERVICE_URL values are refused unless this is true.
EMAIL_SERVICE_ALLOW_PRIVATE = _env_bool('EMAIL_SERVICE_ALLOW_PRIVATE', False)

REST_FRAMEWORK = {
    'DEFAULT_SCHEMA_CLASS': 'apps.authapi.mcp_schema.McpAutoSchema',
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'apps.hosting.deploy_tokens.DeployTokenAuthentication',
        'apps.authapi.authentication.IdentityJWKSAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'apps.authapi.permissions.IsAuthenticatedPrincipal',
    ],
    'EXCEPTION_HANDLER': 'config.exceptions.exception_handler',
    # JSON only: browsers get the same error body as API clients, never the
    # browsable API page. Views that need another format set renderer_classes.
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ],
}

SPECTACULAR_SETTINGS = {
    'TITLE': 'Shellui Hosting API',
    'DESCRIPTION': (
        'App hosting API for Shellui. '
        'Authenticate with a Bearer JWT issued by identity-service. '
        'Use **Authorize** and enter `Bearer <token>` or paste the raw JWT; '
        'when opened from Shellui Admin, the session token is applied automatically.'
    ),
    'VERSION': VERSION,
    'SERVE_INCLUDE_SCHEMA': False,
    # ReDoc and Swagger UI ship from the sidecar package, pinned with the app, and are served
    # from our own static files. The CDN's redoc@latest moved to 3.x (an ES module) and broke
    # the page, so nothing on the docs pages loads from an unpinned CDN anymore.
    'REDOC_DIST': 'SIDECAR',
    'SWAGGER_UI_DIST': 'SIDECAR',
    'SWAGGER_UI_FAVICON_HREF': 'SIDECAR',
    'SWAGGER_UI_SETTINGS': {
        'persistAuthorization': True,
    },
    'TAGS': [
        {'name': 'health', 'description': 'Service health checks.'},
        {'name': 'access', 'description': 'Company hosting access / waitlist.'},
        {'name': 'sites', 'description': 'Hosted microfrontend apps (company sites).'},
        {'name': 'deployments', 'description': 'App deployment artifacts and lifecycle.'},
        {'name': 'previews', 'description': 'Preview deploys (7-day TTL).'},
        {'name': 'deploy-tokens', 'description': 'Company deploy tokens for CI preview deploys.'},
        {'name': 'webhooks', 'description': 'Shellui Actions webhook rules and deliveries.'},
        {'name': 'event-log', 'description': 'Company domain event log.'},
        {'name': 'stats', 'description': 'Hosting statistics.'},
        {'name': 'operations', 'description': 'Custom domains, environment variables, and operational logs.'},
        {'name': 'mcp-tools', 'description': 'Operations exposed to Shellui MCP agents.'},
    ],
    'PREPROCESSING_HOOKS': ['apps.authapi.spectacular_hooks.preprocessing_exclude_internal_endpoints'],
    'POSTPROCESSING_HOOKS': [
        'apps.authapi.spectacular_hooks.postprocess_mcp_tool_tags',
        'apps.hosting.mcp_openapi_enums.postprocess_mcp_enums',
    ],
}

MCP_RATE_LIMITS = {
    'mcp_agent': {'limit': _env_int('MCP_RATE_LIMIT_AGENT', 120), 'window': 60},
}

MIDDLEWARE = [
    # Outermost: every response, including /health/live and redirects, carries X-Request-ID.
    'config.request_context.RequestIdMiddleware',
    # First: /health/live answers before host checks, https redirect and app serving.
    'config.health.LivenessMiddleware',
    # Next, so a hosted app cannot emit a Domain cookie after inner middleware.
    'apps.hosting.middleware.HostedAppCookieScopeMiddleware',
    # Inside the server span once OpenTelemetry inserts its middleware in front.
    'config.telemetry.ShelluiSpanMiddleware',
    'django.middleware.security.SecurityMiddleware',
    # Inside SecurityMiddleware so hosted-app COOP is set before its setdefault.
    'apps.hosting.middleware.HostedAppNavigationPolicyMiddleware',
    # Outside the serve middleware. Serve returns the app-host response without
    # calling get_response, so the logger has to wrap it to see that response.
    # The row stores the path only, and record_hosted_request keeps the per-app cap.
    'apps.hosting.middleware.HostedAppRequestLogMiddleware',
    # App subdomains → hosted site for all paths (before admin/API URLConf).
    'apps.hosting.middleware.HostedAppServeMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'config.admin_login.AdminSsoOnlyMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Branded page for browsers, JSON under the API prefixes (config/errors.py).
CSRF_FAILURE_VIEW = 'config.errors.csrf_failure'

POSTGRES_DATABASE_URL = os.getenv('POSTGRES_DATABASE_URL', '').strip()

if POSTGRES_DATABASE_URL:
    _postgres_ssl_require = _env_bool('POSTGRES_SSL_REQUIRE', not DEBUG)
    DATABASES = {
        'default': dj_database_url.parse(
            POSTGRES_DATABASE_URL,
            conn_max_age=600,
            ssl_require=_postgres_ssl_require,
        )
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': os.getenv('SQLITE_PATH', str(BASE_DIR / 'db.sqlite3')),
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']

if DEBUG:
    # Local dev: serve watch-built assets from STATICFILES_DIRS without collectstatic.
    WHITENOISE_USE_FINDERS = True
    WHITENOISE_AUTOREFRESH = True

MEDIA_URL = '/media/'
_media_root = os.getenv('MEDIA_ROOT', '').strip()
MEDIA_ROOT = Path(_media_root) if _media_root else (BASE_DIR / 'data' / 'media')

# ---------------------------------------------------------------------------
# Artifact storage backend: s3 (production) or filesystem (local)
# ---------------------------------------------------------------------------
HOSTING_BACKEND = os.getenv('HOSTING_BACKEND', 'filesystem').strip().lower()
if HOSTING_BACKEND not in {'s3', 'filesystem'}:
    raise ImproperlyConfigured(
        f'HOSTING_BACKEND must be "s3" or "filesystem". Got: {HOSTING_BACKEND!r}'
    )

AWS_ACCESS_KEY_ID = os.getenv('AWS_ACCESS_KEY_ID', '').strip()
AWS_SECRET_ACCESS_KEY = os.getenv('AWS_SECRET_ACCESS_KEY', '').strip()
AWS_STORAGE_BUCKET_NAME = os.getenv('AWS_STORAGE_BUCKET_NAME', '').strip()
_raw_s3_endpoint = os.getenv('AWS_S3_ENDPOINT_URL', '').strip() or None
AWS_S3_ENDPOINT_URL = normalize_s3_endpoint(_raw_s3_endpoint, AWS_STORAGE_BUCKET_NAME)
AWS_S3_REGION_NAME = infer_s3_region(
    AWS_S3_ENDPOINT_URL,
    os.getenv('AWS_S3_REGION_NAME', 'us-east-1'),
)
AWS_S3_CUSTOM_DOMAIN = normalize_custom_domain(
    os.getenv('AWS_S3_CUSTOM_DOMAIN', '').strip() or None,
    AWS_S3_ENDPOINT_URL,
)
AWS_DEFAULT_ACL = None
AWS_QUERYSTRING_AUTH = True
AWS_S3_FILE_OVERWRITE = True
AWS_S3_OBJECT_PARAMETERS = {'CacheControl': 'max-age=3600'}
AWS_S3_SIGNATURE_VERSION = os.getenv('AWS_S3_SIGNATURE_VERSION', 's3v4').strip() or 's3v4'
AWS_S3_ADDRESSING_STYLE = infer_addressing_style(
    AWS_S3_ENDPOINT_URL,
    os.getenv('AWS_S3_ADDRESSING_STYLE', ''),
)
if AWS_S3_ADDRESSING_STYLE not in {'path', 'virtual', 'auto'}:
    raise ImproperlyConfigured(
        f'AWS_S3_ADDRESSING_STYLE must be path, virtual, or auto. Got: {AWS_S3_ADDRESSING_STYLE!r}'
    )
HOSTING_KEY_PREFIX = os.getenv('HOSTING_KEY_PREFIX', 'hosting').strip().strip('/')

if HOSTING_BACKEND == 's3':
    if not AWS_STORAGE_BUCKET_NAME:
        raise ImproperlyConfigured(
            'HOSTING_BACKEND=s3 requires AWS_STORAGE_BUCKET_NAME '
            '(and usually AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY).'
        )
    _default_storage = {
        'BACKEND': 'storages.backends.s3.S3Storage',
        'OPTIONS': {
            'bucket_name': AWS_STORAGE_BUCKET_NAME,
            'region_name': AWS_S3_REGION_NAME,
            'access_key': AWS_ACCESS_KEY_ID or None,
            'secret_key': AWS_SECRET_ACCESS_KEY or None,
            'endpoint_url': AWS_S3_ENDPOINT_URL,
            'custom_domain': AWS_S3_CUSTOM_DOMAIN,
            'addressing_style': AWS_S3_ADDRESSING_STYLE,
            'default_acl': None,
            'querystring_auth': True,
            'file_overwrite': True,
            'signature_version': AWS_S3_SIGNATURE_VERSION,
        },
    }
else:
    _default_storage = {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
        'OPTIONS': {
            'location': str(MEDIA_ROOT / 'artifacts'),
            'base_url': f'{MEDIA_URL}artifacts/',
        },
    }

STORAGES = {
    'default': _default_storage,
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}

TEST_RUNNER = 'config.test_runner.IsolatedMediaDiscoverRunner'

# ---------------------------------------------------------------------------
# Identity / JWKS authentication
# ---------------------------------------------------------------------------
def _parse_jwks_document(raw: str, *, source: str) -> dict:
    try:
        document = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ImproperlyConfigured(f'{source} is not valid JSON: {exc}') from exc
    if not isinstance(document, dict) or not isinstance(document.get('keys'), list):
        raise ImproperlyConfigured(f'{source} must be a JWKS object with a "keys" array.')
    if not document['keys']:
        allow_empty = DEBUG and bool(os.getenv('JWT_HS256_FALLBACK_SECRET', '').strip())
        if not allow_empty:
            raise ImproperlyConfigured(f'{source} has an empty "keys" array.')
    return document


def _load_static_jwks() -> tuple[dict | None, str | None, str | None]:
    file_path = os.getenv('IDENTITY_JWKS_FILE', '').strip()
    if file_path:
        path = Path(file_path)
        if not path.is_absolute():
            path = BASE_DIR / path
        if not path.is_file():
            raise ImproperlyConfigured(f'IDENTITY_JWKS_FILE not found: {path}')
        return _parse_jwks_document(path.read_text(encoding='utf-8'), source=str(path)), 'file', str(path)

    raw = os.getenv('IDENTITY_JWKS', '').strip()
    if raw:
        return _parse_jwks_document(raw, source='IDENTITY_JWKS'), 'env', None
    return None, None, None


def _resolve_identity_jwks_url() -> str:
    explicit = os.getenv('IDENTITY_JWKS_URL', '').strip()
    if explicit:
        return explicit.rstrip('/')
    base = os.getenv('IDENTITY_SERVICE_URL', '').strip().rstrip('/')
    if base:
        return f'{base}/.well-known/jwks.json'
    return 'http://localhost:8000/.well-known/jwks.json'


def _identity_jwks_configured_in_env() -> bool:
    """True when JWKS is pinned or a non-default fetch URL is configured."""
    if os.getenv('IDENTITY_JWKS_FILE', '').strip():
        return True
    if os.getenv('IDENTITY_JWKS', '').strip():
        return True
    if os.getenv('IDENTITY_JWKS_URL', '').strip():
        return True
    if os.getenv('IDENTITY_SERVICE_URL', '').strip():
        return True
    return False


IDENTITY_JWKS_DOCUMENT, IDENTITY_JWKS_SOURCE, IDENTITY_JWKS_FILE = _load_static_jwks()
IDENTITY_SERVICE_URL = os.getenv('IDENTITY_SERVICE_URL', '').strip().rstrip('/') or None
if IDENTITY_JWKS_DOCUMENT is not None:
    IDENTITY_JWKS_URL = os.getenv('IDENTITY_JWKS_URL', '').strip().rstrip('/') or None
else:
    IDENTITY_JWKS_URL = _resolve_identity_jwks_url()
    if not IDENTITY_JWKS_URL.startswith(('http://', 'https://')):
        raise ImproperlyConfigured(
            f'IDENTITY_JWKS_URL must be an absolute http(s) URL. Got: {IDENTITY_JWKS_URL!r}'
        )
IDENTITY_ISSUER = os.getenv('IDENTITY_ISSUER', '').strip() or None
IDENTITY_AUDIENCE = os.getenv('IDENTITY_AUDIENCE', '').strip() or None

# Base URL for forwarding the caller's JWT to register/remove OAuth redirect origins.
IDENTITY_SYNC_TIMEOUT = _env_float('IDENTITY_SYNC_TIMEOUT', 10)
# Canonical Identity path for live delegated RegionalAgent row checks (Storage #59 contract).
IDENTITY_DELEGATED_AGENT_AUTHORITY_PATH = os.getenv(
    'IDENTITY_DELEGATED_AGENT_AUTHORITY_PATH', '/api/v1/mcp/internal/mcp-agent-delegated-authority'
).strip()
JWKS_CACHE_TTL = _env_int('JWKS_CACHE_TTL', 900)
JWKS_TIMEOUT = _env_float('JWKS_TIMEOUT', 15)
JWKS_RETRIES = _env_int('JWKS_RETRIES', 2)
JWT_HS256_FALLBACK_SECRET = os.getenv('JWT_HS256_FALLBACK_SECRET', '').strip() or None
ALLOW_JWT_HS256_FALLBACK = os.getenv('ALLOW_JWT_HS256_FALLBACK', '').strip().lower() in {
    '1',
    'true',
    'yes',
    'on',
}
if JWT_HS256_FALLBACK_SECRET and not DEBUG and not ALLOW_JWT_HS256_FALLBACK:
    raise ImproperlyConfigured(
        'JWT_HS256_FALLBACK_SECRET is set but DEBUG is false. '
        'HS256 fallback must not be enabled in production.'
    )
JWT_ALGORITHMS = _env_csv('JWT_ALGORITHMS', ('RS256',))

# ---------------------------------------------------------------------------
# Hosting quotas
# ---------------------------------------------------------------------------
HOSTING_MAX_APPS_PER_COMPANY = _env_int('HOSTING_MAX_APPS_PER_COMPANY', 5)
HOSTING_MAX_DEPLOYMENTS_PER_APP = _env_int('HOSTING_MAX_DEPLOYMENTS_PER_APP', 20)
HOSTING_MAX_UPLOAD_BYTES = _env_bytes('HOSTING_MAX_UPLOAD_BYTES', 100 * 1024**2)
HOSTING_ARTIFACT_UPLOAD_URL_EXPIRES = _env_int('HOSTING_ARTIFACT_UPLOAD_URL_EXPIRES', 900)
HOSTING_MAX_EXTRACT_FILES = _env_int('HOSTING_MAX_EXTRACT_FILES', 5000)
HOSTING_MAX_EXTRACT_MEMBERS = _env_int('HOSTING_MAX_EXTRACT_MEMBERS', 10000)
HOSTING_MAX_EXTRACT_BYTES = _env_bytes('HOSTING_MAX_EXTRACT_BYTES', 500 * 1024**2)
HOSTING_MAX_EXTRACT_FILE_BYTES = _env_bytes(
    'HOSTING_MAX_EXTRACT_FILE_BYTES',
    HOSTING_MAX_UPLOAD_BYTES,
)
HOSTING_PREVIEW_TTL_DAYS = _env_int('HOSTING_PREVIEW_TTL_DAYS', 7)

# In-process cache for hosted-app slug → App lookups (no Redis). 0 disables.
# Invalidated automatically on deploy finalize. Safe default for local + prod.
HOSTING_SERVE_CACHE_TTL_SECONDS = _env_int('HOSTING_SERVE_CACHE_TTL_SECONDS', 45)

# Bounded access logs for app subdomains (operations APIs).
HOSTING_REQUEST_LOG_ENABLED = _env_bool('HOSTING_REQUEST_LOG_ENABLED', True)
HOSTING_REQUEST_LOG_MAX_PER_APP = _env_int('HOSTING_REQUEST_LOG_MAX_PER_APP', 5000)
HOSTING_REQUEST_LOG_PAGE_MAX = _env_int('HOSTING_REQUEST_LOG_PAGE_MAX', 200)
HOSTING_RUNTIME_LOG_MAX_LINES = _env_int('HOSTING_RUNTIME_LOG_MAX_LINES', 500)

# Optional 301 target for the apex landing page (`/`). Unset → render home.html.
# Does not affect hosted-app subdomain serving (e.g. `{slug}.shellui.app`).
ROOT_REDIRECT_URL = os.getenv('ROOT_REDIRECT_URL', '').strip() or None

# Public product links shown on the apex landing (shellui.app).
SHELLUI_WEBSITE_URL = os.getenv('SHELLUI_WEBSITE_URL', 'https://shellui.com').strip() or 'https://shellui.com'
SHELLUI_DOCS_URL = os.getenv('SHELLUI_DOCS_URL', 'https://docs.shellui.com').strip() or 'https://docs.shellui.com'
SHELLUI_PLAYGROUND_URL = (
    os.getenv('SHELLUI_PLAYGROUND_URL', 'https://playground.shellui.com').strip()
    or 'https://playground.shellui.com'
)
SHELLUI_GITHUB_URL = os.getenv('SHELLUI_GITHUB_URL', 'https://github.com/shellui').strip() or 'https://github.com/shellui'
SHELLUI_AI_URL = os.getenv('SHELLUI_AI_URL', 'https://shellui.ai').strip() or 'https://shellui.ai'
# Region label on the apex landing, for example EU. Empty hides the region line.
HOSTING_REGION = os.getenv('HOSTING_REGION', '').strip()
HOSTING_PUBLIC_URL = os.getenv('HOSTING_PUBLIC_URL', '').strip().rstrip('/') or None
HOSTING_MCP_RESOURCE = os.getenv('HOSTING_MCP_RESOURCE', '').strip().rstrip('/') or None

# Public browsable app URLs ({slug}.{HOSTING_APP_DOMAIN} — domain is canonical for API links only)
HOSTING_APP_DOMAIN = os.getenv('HOSTING_APP_DOMAIN', '').strip().lstrip('.')
# Identity and admin hosts. Startup fails when one shares a cookie parent with HOSTING_APP_DOMAIN.
HOSTING_COOKIE_PARENT_HOSTS = _env_csv('HOSTING_COOKIE_PARENT_HOSTS', [])
# CSP frame-ancestors source list for hosted apps. Unset sends no frame-ancestors header.
# When set it is validated strictly at startup (hosting.E003): 'self', 'none' alone, or exact https origins.
HOSTING_FRAME_ANCESTORS = os.getenv('HOSTING_FRAME_ANCESTORS', '').strip()
if not HOSTING_APP_DOMAIN:
    if DEBUG:
        HOSTING_APP_DOMAIN = 'shellui.local'
    else:
        raise ImproperlyConfigured(
            'HOSTING_APP_DOMAIN is required in production (e.g. shellui.app).'
        )

_app_scheme = os.getenv('HOSTING_APP_SCHEME', '').strip().lower()
if not _app_scheme:
    _app_scheme = 'http' if DEBUG else 'https'
if _app_scheme not in {'http', 'https'}:
    raise ImproperlyConfigured(
        f'HOSTING_APP_SCHEME must be "http" or "https". Got: {_app_scheme!r}'
    )
HOSTING_APP_SCHEME = _app_scheme

# Accept any Host header in DEBUG (local /etc/hosts setups). Production uses explicit allowlist.
_allow_any_host = os.getenv('HOSTING_ALLOW_ANY_HOST', '').strip().lower()
if not _allow_any_host:
    HOSTING_ALLOW_ANY_HOST = DEBUG
else:
    HOSTING_ALLOW_ANY_HOST = _allow_any_host in {'1', 'true', 'yes', 'on'}

if HOSTING_ALLOW_ANY_HOST and DEBUG:
    if '*' not in ALLOWED_HOSTS:
        ALLOWED_HOSTS = [*ALLOWED_HOSTS, '*']
else:
    _app_domain_wildcard = f'.{HOSTING_APP_DOMAIN}'
    if _app_domain_wildcard not in ALLOWED_HOSTS:
        ALLOWED_HOSTS = [*ALLOWED_HOSTS, _app_domain_wildcard]

# Local dev: skip waitlist gate (never enable in production).
# Fail closed: only explicit truthy env values enable bypass (DEBUG does not auto-enable).
_HOSTING_DEBUG_OPEN_RAW = os.getenv('HOSTING_DEBUG_OPEN', '').strip().lower()
HOSTING_DEBUG_OPEN = _HOSTING_DEBUG_OPEN_RAW in {'1', 'true', 'yes', 'on'}
if not DEBUG and HOSTING_DEBUG_OPEN:
    raise ImproperlyConfigured(
        'HOSTING_DEBUG_OPEN cannot be enabled when DEBUG=false '
        '(company waitlist bypass is dev-only).'
    )
DATA_UPLOAD_MAX_MEMORY_SIZE = _env_bytes('DATA_UPLOAD_MAX_MEMORY_SIZE', 12 * 1024**2)
FILE_UPLOAD_MAX_MEMORY_SIZE = DATA_UPLOAD_MAX_MEMORY_SIZE

# API auth is Bearer JWT (not cookies). Multi-tenant shells run on unknown domains,
# so permissive CORS is intentional when CORS_ALLOW_CREDENTIALS=false (Supabase-style).
# Token delivery stays strict via identity OAuth redirect allowlist (not CORS).
# See docs/security-hardening.md.
CORS_ALLOW_ALL_ORIGINS = _env_bool('CORS_ALLOW_ALL_ORIGINS', True)
CORS_ALLOWED_ORIGINS = [
    'http://localhost:4000',
    'http://127.0.0.1:4000',
    'http://localhost:5174',
    'http://127.0.0.1:5174',
    'https://admin.shellui.com',
]
for _origin in os.getenv('CORS_ALLOWED_ORIGINS', '').split(','):
    _origin = _origin.strip()
    if _origin and _origin not in CORS_ALLOWED_ORIGINS:
        CORS_ALLOWED_ORIGINS.append(_origin)

CORS_ALLOW_CREDENTIALS = _env_bool('CORS_ALLOW_CREDENTIALS', False)
if CORS_ALLOW_ALL_ORIGINS and CORS_ALLOW_CREDENTIALS:
    raise ImproperlyConfigured(
        'CORS_ALLOW_ALL_ORIGINS=true with CORS_ALLOW_CREDENTIALS=true is unsafe — '
        'use explicit CORS_ALLOWED_ORIGINS when credentials are enabled.'
    )

# HTTPS / cookie hardening (production defaults; override via env for local HTTP).
SECURE_SSL_REDIRECT = _env_bool('SECURE_SSL_REDIRECT', not DEBUG)
SECURE_HSTS_SECONDS = _env_int('SECURE_HSTS_SECONDS', 31536000 if not DEBUG else 0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool('SECURE_HSTS_INCLUDE_SUBDOMAINS', not DEBUG)
SECURE_HSTS_PRELOAD = _env_bool('SECURE_HSTS_PRELOAD', False)
SESSION_COOKIE_SECURE = _env_bool('SESSION_COOKIE_SECURE', not DEBUG)
CSRF_COOKIE_SECURE = _env_bool('CSRF_COOKIE_SECURE', not DEBUG)
# __Host- requires Secure, Path=/, and no Domain. Plain HTTP keeps the old names
# so Django admin on http://localhost still sets a cookie the browser will store.
SESSION_COOKIE_NAME = cookie_name('sessionid', secure=SESSION_COOKIE_SECURE)
CSRF_COOKIE_NAME = cookie_name('csrftoken', secure=CSRF_COOKIE_SECURE)
SESSION_COOKIE_PATH = '/'
CSRF_COOKIE_PATH = '/'
SESSION_COOKIE_DOMAIN = None
CSRF_COOKIE_DOMAIN = None
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True

# Django admin UI (cross-tenant). Disable when unused — see docs/security-hardening.md.
DJANGO_ADMIN_ENABLED = _env_bool('DJANGO_ADMIN_ENABLED', True)

# Cache-backed rate limits for deploy/upload/finalize and related abuse-prone endpoints.
# Required when DEBUG=false: the deploy check authapi.E004 and the Docker entrypoint
# refuse to start without it. Redis is also the broker for scheduled jobs.
REDIS_URL = os.getenv('REDIS_URL', '').strip()
CACHES = _caches_config(REDIS_URL)

# Scheduled jobs (Celery worker + beat, started by the Docker entrypoint).
# See docs/maintenance-jobs.md. The broker is REDIS_URL unless CELERY_BROKER_URL is set.
# SCHEDULER_ENABLED is read by the entrypoint; it is here so tests and checks see it.
SCHEDULER_ENABLED = _env_bool('SCHEDULER_ENABLED', True)
CELERY_BROKER_URL = _celery_broker_url(REDIS_URL, os.getenv('CELERY_BROKER_URL', ''))
# Own queue and lock prefix, so services sharing one Redis never take each other's tasks.
CELERY_TASK_DEFAULT_QUEUE = 'hosting-service'
SCHEDULER_LOCK_PREFIX = 'hosting-service:scheduler'
CELERY_TIMEZONE = 'UTC'
CELERY_ENABLE_UTC = True
CELERY_TASK_IGNORE_RESULT = True
CELERY_RESULT_EXPIRES = None
CELERY_RESULT_BACKEND = None
CELERY_TASK_SERIALIZER = 'json'
CELERY_ACCEPT_CONTENT = ['json']
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_WORKER_HIJACK_ROOT_LOGGER = False
CELERY_WORKER_REDIRECT_STDOUTS = False
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_BEAT_SCHEDULE = scheduled_jobs_beat_schedule()
# In-memory scheduler. PersistentScheduler writes a shelve/dbm file, and on
# Python 3.13 and later the default dbm is sqlite, which can crash Beat with
# "locking protocol". Last-run times are not kept; the schedule is CELERY_BEAT_SCHEDULE.
CELERY_BEAT_SCHEDULER = 'celery.beat.Scheduler'
HOSTING_RATE_LIMIT_ENABLED = _env_bool('HOSTING_RATE_LIMIT_ENABLED', True)
HOSTING_RATE_LIMITS = {
    'default': {'limit': 60, 'window': 60},
    'deploy': {'limit': _env_int('HOSTING_RATE_LIMIT_DEPLOY', 30), 'window': 60},
    'upload': {'limit': _env_int('HOSTING_RATE_LIMIT_UPLOAD', 20), 'window': 60},
    'destructive': {'limit': _env_int('HOSTING_RATE_LIMIT_DESTRUCTIVE', 10), 'window': 60},
    'access_request': {'limit': _env_int('HOSTING_RATE_LIMIT_ACCESS_REQUEST', 10), 'window': 300},
}
CORS_ALLOW_PRIVATE_NETWORK = os.getenv(
    'CORS_ALLOW_PRIVATE_NETWORK', 'true'
).strip().lower() in {'1', 'true', 'yes', 'on'}
CORS_ALLOW_HEADERS = list(
    {
        'accept',
        'accept-encoding',
        'authorization',
        'content-type',
        'dnt',
        'origin',
        'user-agent',
        'x-csrftoken',
        'x-requested-with',
        'x-request-id',
    }
)
CORS_EXPOSE_HEADERS = ['X-Request-ID']

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'request_id': {
            '()': 'config.request_context.RequestIdFilter',
        },
    },
    'formatters': {
        'console': {
            '()': 'shellui_django.telemetry.TraceContextFormatter',
            'format': (
                '{asctime} {levelname} [{name}] [req={request_id}] '
                'trace_id={trace_id} span_id={span_id} {message}'
            ),
            'style': '{',
            'datefmt': '%Y-%m-%d %H:%M:%S',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'console',
            'filters': ['request_id'],
        },
    },
    'root': {
        'handlers': ['console'],
        'level': LOG_LEVEL,
    },
    'loggers': {
        'django': {'handlers': ['console'], 'level': 'INFO', 'propagate': False},
        'django.request': {'handlers': ['console'], 'level': 'WARNING', 'propagate': False},
        'apps': {'handlers': ['console'], 'level': LOG_LEVEL, 'propagate': False},
        'config': {'handlers': ['console'], 'level': LOG_LEVEL, 'propagate': False},
        # Celery's own DEBUG output is internals only, so it stops at INFO.
        'celery': {
            'handlers': ['console'],
            'level': 'INFO' if LOG_LEVEL == 'DEBUG' else LOG_LEVEL,
            'propagate': False,
        },
        # "Task received" and "Task succeeded" lines every minute are noise. Failures
        # are still logged as errors. LOG_LEVEL=DEBUG shows them.
        'celery.app.trace': {
            'handlers': ['console'],
            'level': 'INFO' if LOG_LEVEL == 'DEBUG' else 'WARNING',
            'propagate': False,
        },
        'celery.worker.strategy': {
            'handlers': ['console'],
            'level': 'INFO' if LOG_LEVEL == 'DEBUG' else 'WARNING',
            'propagate': False,
        },
    },
}

SENTRY_DSN = os.getenv('SENTRY_DSN', '').strip()
SENTRY_ENVIRONMENT = os.getenv('SENTRY_ENVIRONMENT', '').strip() or (
    'development' if DEBUG else 'production'
)
SENTRY_RELEASE = os.getenv('SENTRY_RELEASE', '').strip() or VERSION
SENTRY_TRACES_SAMPLE_RATE = _env_float('SENTRY_TRACES_SAMPLE_RATE', 0.0)

if not DEBUG:
    _production_config_errors: list[str] = []
    if len(SECRET_KEY) < 50 or SECRET_KEY.startswith('django-insecure-') or 'change-me' in SECRET_KEY:
        # Never print the value. generate_env prints a strong key.
        _production_config_errors.append(
            'SECRET_KEY is shorter than 50 characters or a known placeholder when DEBUG=false. '
            'Run: python manage.py generate_env'
        )
    if not IDENTITY_ISSUER:
        _production_config_errors.append('IDENTITY_ISSUER is required when DEBUG=false.')
    if not IDENTITY_AUDIENCE:
        _production_config_errors.append('IDENTITY_AUDIENCE is required when DEBUG=false.')
    if not _identity_jwks_configured_in_env():
        _production_config_errors.append(
            'Set IDENTITY_JWKS_FILE, IDENTITY_JWKS, IDENTITY_JWKS_URL, or IDENTITY_SERVICE_URL '
            'when DEBUG=false. Pinned IDENTITY_JWKS_FILE or IDENTITY_JWKS is preferred; '
            'otherwise JWKS is fetched from IDENTITY_JWKS_URL or '
            '{IDENTITY_SERVICE_URL}/.well-known/jwks.json.'
        )
    if _production_config_errors:
        raise ImproperlyConfigured('\n'.join(_production_config_errors))

if SENTRY_DSN:
    import sentry_sdk
    from sentry_sdk.integrations.celery import CeleryIntegration
    from sentry_sdk.integrations.django import DjangoIntegration
    from sentry_sdk.integrations.logging import LoggingIntegration

    from config.sentry_scrub import scrub_sentry_event

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[
            DjangoIntegration(),
            CeleryIntegration(),
            LoggingIntegration(level=logging.INFO, event_level=logging.ERROR),
        ],
        environment=SENTRY_ENVIRONMENT,
        release=SENTRY_RELEASE,
        traces_sample_rate=SENTRY_TRACES_SAMPLE_RATE,
        send_default_pii=False,
        include_local_variables=False,
        max_request_body_size='never',
        before_send=scrub_sentry_event,
        attach_stacktrace=True,
    )

# Company deletion (apps/actions/company_deletion.py): removes a deleted company's files first.
COMPANY_DELETION_BLOB_HOOK = 'apps.hosting.company_deletion.delete_company_artifacts'

# A failing log call must never print its arguments (headers, tokens) to stderr.
logging.raiseExceptions = False

# RS256 key this service signs internal MCP assertions to Identity with (config/service_signing.py).
# Identity trusts it from HOSTING_SERVICE_ISSUER and reads the public key at /.well-known/jwks.json.
from config.service_signing import read_signing_pem  # noqa: E402

MCP_SIGNING_KEY_PEM = read_signing_pem(
    value=os.getenv('HOSTING_SERVICE_SIGNING_KEY', ''),
    file_path=os.getenv('HOSTING_SERVICE_SIGNING_KEY_FILE', '').strip(),
    base_dir=BASE_DIR,
)
MCP_SIGNING_ISSUER = os.getenv('HOSTING_SERVICE_ISSUER', '').strip().rstrip('/')
