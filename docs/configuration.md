---
description: Environment variables for hosting-service, grouped by topic, with the defaults from settings and .env.example.
---

# Configuration

hosting-service reads configuration from environment variables. Copy [`.env.example`](../.env.example) to `.env` for local runs. Pass the same keys to Docker, Coolify, or your orchestrator in production.

For the shared Shellui compose stack (`shellui/shellui/dev`), see [Local dev stack](local-dev-stack.md) for port **8003**, internal identity URLs, and the `HOSTING_*` keys in `dev/.env.local`.

An empty boolean uses the default. `1`, `true`, `yes`, and `on` are true. Any other value, including `false`, is false. Byte sizes accept a bare integer or a `K`, `M`, `G`, or `T` suffix. Each suffix is a multiple of 1024, so `100M` is 104857600 bytes.

## Generate the env

`python manage.py generate_env --host hosting.example.com` prints every production setting with a fresh `SECRET_KEY`. It runs with no env, database or Redis. Replace each `change-me` value. Add `--optional` to also list the optional settings with their defaults. The output holds secrets, so store it in a secret manager and never commit it.

`.env.example` is generated from `config/env_registry.py` with `python manage.py generate_env --example > .env.example`. A test fails when the registry, the code, this page or `.env.example` drift apart.

## Required to start

`SECRET_KEY` is required in every mode. Django uses it to sign sessions and CSRF tokens. With `DEBUG=false` it must be at least 50 characters and not a placeholder, otherwise startup fails. The error names the variable and never prints its value.

`.env.example` leaves `SECRET_KEY` empty. `manage.py check --deploy` reports `authapi.E005` when `DEBUG=false` and the key is empty, starts with `django-insecure-`, matches another known placeholder, or is shorter than 50 characters. The container entrypoint runs that check before it serves traffic.

## Required when DEBUG is false

The Docker image sets `DEBUG=false`. Startup fails until these are set:

| Variable | Purpose |
| --- | --- |
| `IDENTITY_ISSUER` | JWT `iss` must match this value |
| `IDENTITY_AUDIENCE` | JWT `aud` must match this value |
| `IDENTITY_JWKS_FILE`, `IDENTITY_JWKS`, `IDENTITY_JWKS_URL`, or `IDENTITY_SERVICE_URL` | JWKS for JWT verification. Pin with `IDENTITY_JWKS_FILE` or `IDENTITY_JWKS`, or fetch from `IDENTITY_JWKS_URL` or `{IDENTITY_SERVICE_URL}/.well-known/jwks.json`. At least one must be set; the service does not fall back to localhost when `DEBUG=false` |
| `HOSTING_APP_DOMAIN` | Apps domain, for example `shellui.app`, or `eu.shellui.app` for a region. Used in browse links, OAuth redirect sync, and `ALLOWED_HOSTS` |
| `HOSTING_COOKIE_PARENT_HOSTS` or `IDENTITY_SERVICE_URL` | At least one host to compare with `HOSTING_APP_DOMAIN`. `check --deploy` fails when no identity or admin host is known. It also fails when one of them shares a cookie parent with `HOSTING_APP_DOMAIN` |

`HOSTING_DEBUG_OPEN=true` is also refused while `DEBUG=false`. `JWT_HS256_FALLBACK_SECRET` is refused unless you also set `ALLOW_JWT_HS256_FALLBACK=true`.

## Runtime

| Variable | Default | Purpose |
| --- | --- | --- |
| `DEBUG` | `false` | Local mode. The image sets `false`. Never enable it in production |
| `LOG_LEVEL` | `INFO`, or `DEBUG` when `DEBUG=true` | Python log level |
| `SETUP_TOKEN` | empty | One-time token for the web form that creates the first superuser when `DEBUG=false` |
| `HOSTING_SERVICE_PORT` | `8003` | Host port published by Docker Compose. Gunicorn inside the image listens on 8000 |
| `ALLOWED_HOSTS` | `localhost`, `127.0.0.1` | Comma-separated hostnames, no scheme |
| `CSRF_TRUSTED_ORIGINS` | local dev origins and `https://admin.shellui.com` | Full origins for Django admin form posts |
| `DJANGO_ADMIN_ENABLED` | `true` | `false` removes `/admin/` routes |

When `HOSTING_ALLOW_ANY_HOST` is on (the default while `DEBUG=true`), `ALLOWED_HOSTS` includes `*`. Otherwise the service adds `.{HOSTING_APP_DOMAIN}` so app subdomains are allowed.

## Identity and JWT

| Variable | Default | Purpose |
| --- | --- | --- |
| `IDENTITY_SERVICE_URL` | empty | identity-service base URL for server-to-server OAuth redirect sync. In the local dev stack, set this to `http://identity:8000` while `IDENTITY_ISSUER` stays `http://localhost:8001`. If it is empty and JWKS is pinned (`IDENTITY_JWKS` or `IDENTITY_JWKS_FILE`), sync uses the origin of `IDENTITY_JWKS_URL` when that URL ends in `/.well-known/jwks.json`. `http://localhost:8000` and `http://127.0.0.1:8000` are ignored |
| `IDENTITY_JWKS_URL` | `{IDENTITY_SERVICE_URL}/.well-known/jwks.json` when `IDENTITY_SERVICE_URL` is set, else `http://localhost:8000/.well-known/jwks.json` in local dev | JWKS fetch URL when no document is pinned. Set explicitly (for example `http://identity:8000/.well-known/jwks.json`) when the issuer is public but JWKS must be fetched on the internal network |
| `IDENTITY_JWKS_FILE` | empty | Path to a JWKS file. Relative paths are from the repository root |
| `IDENTITY_JWKS` | empty | JWKS JSON in the environment, used when no file is set |
| `IDENTITY_ISSUER` | empty | Expected `iss`. Required when `DEBUG=false` |
| `IDENTITY_AUDIENCE` | empty | Expected `aud`. Required when `DEBUG=false` |
| `JWKS_CACHE_TTL` | `900` | Seconds to cache a fetched JWKS document |
| `JWKS_TIMEOUT` | `15` | Seconds for one JWKS HTTP call |
| `JWKS_RETRIES` | `2` | Retries when fetching JWKS |
| `HOSTING_SERVICE_ISSUER` | empty | Public origin of this service, the `iss` of its internal MCP assertions to Identity. Set the same `HOSTING_SERVICE_ISSUER` on Identity. Unset: MCP calls to Identity fail closed |
| `HOSTING_SERVICE_SIGNING_KEY` | empty | RSA private key (PEM, 2048 bits or more) that signs internal MCP assertions (RS256). Public key served at `/.well-known/jwks.json`. Never log or commit it |
| `HOSTING_SERVICE_SIGNING_KEY_FILE` | empty | Path to that PEM instead of the variable. Relative paths are from the repository root. Wins over `HOSTING_SERVICE_SIGNING_KEY` |
| `JWT_ALGORITHMS` | `RS256` | Comma-separated algorithms accepted for RS256 verification |
| `JWT_HS256_FALLBACK_SECRET` | empty | HS256 secret for local identity debug tokens. Set it to the identity `SECRET_KEY` |
| `ALLOW_JWT_HS256_FALLBACK` | `false` | Allow the HS256 secret when `DEBUG=false` |
| `IDENTITY_SYNC_TIMEOUT` | `10` | Seconds for the OAuth redirect sync call |
| `IDENTITY_DELEGATED_AGENT_AUTHORITY_PATH` | `/api/v1/mcp/internal/mcp-agent-delegated-authority` | Identity internal route for the live delegated agent row check (POST JSON matches the token). Retire alternate spellings; canonical path is in [identity-service docs](https://github.com/shellui/identity-service/blob/d79d433278ac18695a6165448bf0b8cfe56c88a5/docs/mcp-and-agents.md) |

See [JWT and claim trust](claim-trust.md).

## Public URLs and serving

| Variable | Default | Purpose |
| --- | --- | --- |
| `HOSTING_APP_DOMAIN` | `shellui.local` when `DEBUG=true`, else required | Domain written into API browse links |
| `HOSTING_APP_SCHEME` | `http` when `DEBUG=true`, else `https` | Scheme of those links |
| `HOSTING_FRAME_ANCESTORS` | unset | CSP `frame-ancestors` source list for hosted apps. Unset sends no `frame-ancestors` header. Set values are strict, see below |
| `HOSTING_COOKIE_PARENT_HOSTS` | empty | Comma-separated identity and admin hosts, compared with `HOSTING_APP_DOMAIN` together with the hosts in `IDENTITY_SERVICE_URL`, `IDENTITY_ISSUER` and `CSRF_TRUSTED_ORIGINS`. Startup fails when one shares a cookie parent |
| `HOSTING_ALLOW_ANY_HOST` | same as `DEBUG` | Accept any `Host` header. Leave this off in production |
| `HOSTING_PREVIEW_TTL_DAYS` | `7` | Days added to `expires_at` when a preview finalize succeeds |
| `HOSTING_SERVE_CACHE_TTL_SECONDS` | `45` | In-process cache of slug-to-app lookups. `0` disables it. Cleared on finalize and rollback |
| `HOSTING_REQUEST_LOG_ENABLED` | `true` | When true, records one anonymized row per HTTP response on app subdomains (method, path with no query string, status, optional request id) for operations APIs |
| `HOSTING_REQUEST_LOG_MAX_PER_APP` | `5000` | Deletes oldest rows after this many per app |
| `HOSTING_REQUEST_LOG_PAGE_MAX` | `200` | Maximum `limit` on `GET .../logs/requests` |
| `HOSTING_RUNTIME_LOG_MAX_LINES` | `500` | Upper cap on the `limit` query for `GET .../logs/runtime` (response stays empty until a runtime exists) |
| `HOSTING_DEBUG_OPEN` | `false` | Skip the company waitlist. Refused when `DEBUG=false`. [`.env.example`](../.env.example) sets `true` for local clones |

The public URL is `{scheme}://{slug}.{HOSTING_APP_DOMAIN}/`. Serving itself uses the first hostname label, not only this domain. `HOSTING_APP_DOMAIN` and `www.{HOSTING_APP_DOMAIN}` show the landing page. See [Preview sites and public URLs](preview-and-serving.md).

Use a different registrable domain from identity-service and Django admin. `shellui.app` for hosted apps and `shellui.com` for identity and admin keeps a cookie set on an app host from reaching those services. Set `HOSTING_COOKIE_PARENT_HOSTS` to those identity and admin hostnames. `manage.py check` fails (`hosting.E001`) when `HOSTING_APP_DOMAIN` shares a cookie parent with one of them, or with the host of `IDENTITY_SERVICE_URL`, `IDENTITY_ISSUER` or an entry in `CSRF_TRUSTED_ORIGINS`. `check --deploy` fails (`hosting.E002`) when none of those names a host and `DEBUG=false`.

`HOSTING_FRAME_ANCESTORS` is the CSP `frame-ancestors` source list sent on hosted responses. Unset (the default) sends no `frame-ancestors` header, as before. When it is set, it is enforced and validated source by source, separated by spaces:

- `'self'`
- `'none'`, only on its own (it also sends `X-Frame-Options: DENY`)
- exact `https` origins such as `https://shellui.com` or `https://shell.example.com:8443`

`*`, bare schemes such as `https:`, wildcard hosts such as `https://*.shellui.app`, commas, `http` origins, paths, and `'none'` next to other sources are refused. An invalid value fails `manage.py check` (`hosting.E003`) and stops startup. Per-deployment frame settings are planned for a later release.

## Quotas

| Variable | Default | Purpose |
| --- | --- | --- |
| `HOSTING_MAX_APPS_PER_COMPANY` | `5` | App rows per company. Preview creates skip expired sites. `POST /hosting/v1/apps` counts every row |
| `HOSTING_MAX_DEPLOYMENTS_PER_APP` | `20` | Deployment rows kept per app, including superseded ones |
| `HOSTING_MAX_UPLOAD_BYTES` | `100M` | Maximum gzip archive size |
| `HOSTING_MAX_EXTRACT_FILES` | `5000` | Maximum regular files extracted from one archive |
| `HOSTING_MAX_EXTRACT_MEMBERS` | `10000` | Maximum archive members (files, directories, and other headers) read from one archive |
| `HOSTING_MAX_EXTRACT_BYTES` | `500M` | Maximum total uncompressed size. It counts every member, including ones that are skipped, and the gzip stream itself is cut off a little above it |
| `HOSTING_ARTIFACT_UPLOAD_URL_EXPIRES` | `900` | Lifetime in seconds for MCP artifact upload URLs (presigned S3 or direct hosting PUT) |
| `HOSTING_MAX_EXTRACT_FILE_BYTES` | same as the upload cap | Maximum size of one extracted file |
| `DATA_UPLOAD_MAX_MEMORY_SIZE` | `12M` | Django in-memory limit for form and JSON bodies. Artifact uploads are streamed and only capped by `HOSTING_MAX_UPLOAD_BYTES` |

## Artifact storage

| Variable | Default | Purpose |
| --- | --- | --- |
| `HOSTING_BACKEND` | `filesystem` | `filesystem` or `s3` |
| `MEDIA_ROOT` | `data/media`, `/app/data/media` in Docker | Filesystem root. Artifacts live in `artifacts/` under it |
| `HOSTING_KEY_PREFIX` | `hosting` | Key prefix in front of every artifact path |
| `AWS_STORAGE_BUCKET_NAME` | empty | Required when `HOSTING_BACKEND=s3` |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | empty | S3 credentials |
| `AWS_S3_REGION_NAME` | `us-east-1` | Region. Inferred from the endpoint when possible |
| `AWS_S3_ENDPOINT_URL` | empty | Custom S3 endpoint. Leave empty for AWS |
| `AWS_S3_CUSTOM_DOMAIN` | empty | Public host for the bucket, if it differs from the endpoint |
| `AWS_S3_SIGNATURE_VERSION` | `s3v4` | Signature version |
| `AWS_S3_ADDRESSING_STYLE` | inferred | `path`, `virtual`, or `auto` |

Objects are stored at `{HOSTING_KEY_PREFIX}/{app_id}/deployments/{deployment_id}/artifact.tar.gz`. Extracted files sit under `extracted/` next to that archive. `app_id` is the app UUID, not the public slug.

## Database

| Variable | Default | Purpose |
| --- | --- | --- |
| `POSTGRES_DATABASE_URL` | empty | PostgreSQL DSN. Unset uses SQLite |
| `SQLITE_PATH` | `db.sqlite3`, `/app/data/db.sqlite3` in Docker | SQLite file |
| `POSTGRES_SSL_REQUIRE` | `true` when `DEBUG=false` | Require TLS to PostgreSQL. Set `false` for a private database without TLS |

## Cache and rate limits

`REDIS_URL` is required when `DEBUG=false`. Django uses it for the rate-limit cache and for the scheduled-job broker. `manage.py check --deploy` reports `authapi.E004` when it is missing, and the container exits before migrations with the same message. `CELERY_BROKER_URL` does not replace it. `SCHEDULER_ENABLED=false` does not replace it either.

With `DEBUG=true`, leave `REDIS_URL` unset for local development. The scheduler stays off and logs a warning. `authapi.W001` still warns when production would use the in-memory cache with `GUNICORN_WORKERS` greater than 1. That case is already an `E004` error once `DEBUG=false`.

```bash
REDIS_URL=redis://redis:6379/0
```

| Variable | Default | Purpose |
| --- | --- | --- |
| `HOSTING_RATE_LIMIT_ENABLED` | `true` | Turn the limits off. Leave them on in production |
| `HOSTING_RATE_LIMIT_DEPLOY` | `30` per 60s | Preview, create deployment, finalize, rollback |
| `HOSTING_RATE_LIMIT_UPLOAD` | `20` per 60s | Artifact upload |
| `HOSTING_RATE_LIMIT_DESTRUCTIVE` | `10` per 60s | App delete |
| `HOSTING_RATE_LIMIT_ACCESS_REQUEST` | `10` per 300s | Waitlist request |

Limits key on the authenticated user, then on the client IP. See [Security hardening](security-hardening.md) for `TRUSTED_PROXY_IPS`.

## CORS and HTTPS

| Variable | Default | Purpose |
| --- | --- | --- |
| `CORS_ALLOW_ALL_ORIGINS` | `true` | Allow browser calls from any origin |
| `CORS_ALLOW_CREDENTIALS` | `false` | Must stay `false` while all origins are allowed. That combination refuses to start |
| `CORS_ALLOWED_ORIGINS` | local dev origins, plus extras you append | Used when `CORS_ALLOW_ALL_ORIGINS=false` |
| `CORS_ALLOW_PRIVATE_NETWORK` | `true` | Private Network Access preflight header |
| `SECURE_SSL_REDIRECT` | on when `DEBUG=false` | Redirect HTTP to HTTPS |
| `SECURE_HSTS_SECONDS` | `31536000` when `DEBUG=false`, else `0` | HSTS max-age |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS` | on when `DEBUG=false` | Include subdomains in HSTS |
| `SECURE_HSTS_PRELOAD` | `false` | HSTS preload flag |
| `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE` | on when `DEBUG=false` | Secure flag. Secure cookies are named `__Host-sessionid` and `__Host-csrftoken`. Domain stays unset. `CSRF_COOKIE_HTTPONLY` is on |
| `TRUSTED_PROXY_IPS` | empty | Proxy IPs or CIDRs allowed to set `X-Forwarded-For` |

API auth is the Bearer JWT, not a cookie. Permissive CORS is the default for that reason. Token delivery after login is the identity OAuth redirect allowlist, not CORS.

## Gunicorn

The image entrypoint runs migrations, `check --deploy`, then Gunicorn and the scheduler. See [Scheduled jobs](maintenance-jobs.md).

| Variable | Default | Purpose |
| --- | --- | --- |
| `GUNICORN_WORKERS` | `2` | Worker processes |
| `GUNICORN_THREADS` | `2` | Threads per worker |
| `GUNICORN_TIMEOUT` | `120` | Seconds before Gunicorn kills a silent worker. Sized for large uploads |

## Scheduled jobs

The same container runs `retry_webhooks` every minute and `purge_expired_data` every hour at minute 17. Full behavior, the staff API, and the OpenTelemetry series are in [Scheduled jobs](maintenance-jobs.md).

| Variable | Default | Purpose |
| --- | --- | --- |
| `SCHEDULER_ENABLED` | `true` | `false` keeps the Celery worker out of this container |
| `CELERY_BROKER_URL` | `REDIS_URL` | Broker for the jobs. The cache still needs `REDIS_URL` |
| `CELERY_WORKER_CONCURRENCY` | `2` | Threads in the worker |

## Shellui Actions

Webhooks do not need Redis. These variables tune delivery. The catalog and the admin API are in [Webhooks](actions.md).

| Variable | Default | Purpose |
| --- | --- | --- |
| `ACTIONS_OUTBOX_MAX_ATTEMPTS` | `8` | Attempts before a delivery is dead |
| `ACTIONS_WEBHOOK_TIMEOUT_SECONDS` | `5` | Timeout of one webhook POST |
| `ACTIONS_WEBHOOK_RETRY_LEASE_SECONDS` | `120` | How long one retry run holds a row |
| `ACTIONS_WEBHOOK_DISPATCH_WORKERS` | `4` | Threads used for post-commit delivery |
| `ACTIONS_WEBHOOK_SYNC_DELIVERY` | `false` | Deliver inside the request. Leave `false` outside tests |
| `ACTIONS_WEBHOOK_ALLOW_PRIVATE` | same as `DEBUG` | Allow webhook URLs that resolve to private or loopback addresses |

## Email notifications

Set `EMAIL_SERVICE_API_KEY` to forward hosting events to email-service. An empty key sends nothing. Webhook and email bodies omit sign-in links, tokens, and secret-shaped fields. See [Email notifications](email.md).

| Variable | Default | Purpose |
| --- | --- | --- |
| `EMAIL_SERVICE_URL` | `https://email.shellui.com` | Origin only. hosting-service appends `/api/v1/events`. Set it in every region, for example `https://email.eu.shellui.com` |
| `EMAIL_SERVICE_API_KEY` | empty | Service key (`esk_`). Empty disables forwarding |
| `EMAIL_SERVICE_ALLOW_PRIVATE` | `false` | Allow a URL that resolves to a private or loopback address |

## Event log

| Variable | Default | Purpose |
| --- | --- | --- |
| `EVENT_LOG_RETENTION_DAYS` | `7` | Days to keep event-log rows and finished webhook and email deliveries |

`manage.py purge_expired_data` deletes older rows. The container runs it every hour at minute 17. See [Event log](event-log.md) and [Scheduled jobs](maintenance-jobs.md).

## Shellui MCP

Optional tuning for `POST /mcp`. No variables are required for MCP to stay on. See [Shellui MCP](mcp.md).

| Variable | Default | Purpose |
| --- | --- | --- |
| `MCP_RATE_LIMIT_AGENT` | `120` | MCP tool calls per minute per agent |
| `HOSTING_MCP_RESOURCE` | empty | RFC 8707 resource identifier (`aud`). Defaults to `{request origin}/mcp` |
| `HOSTING_PUBLIC_URL` | empty | Public HTTPS origin when the MCP resource URL cannot be inferred from the request |

## Apex landing

| Variable | Default | Purpose |
| --- | --- | --- |
| `ROOT_REDIRECT_URL` | empty | Absolute URL. When set, apex `GET /` returns 301. App subdomains are unchanged |
| `SHELLUI_WEBSITE_URL` | `https://shellui.com` | Link on the landing page |
| `SHELLUI_DOCS_URL` | `https://docs.shellui.com` | Link on the landing page |
| `SHELLUI_PLAYGROUND_URL` | `https://playground.shellui.com` | Link on the landing page |
| `SHELLUI_GITHUB_URL` | `https://github.com/shellui` | Link on the landing page |
| `SHELLUI_AI_URL` | `https://shellui.ai` | Link on the landing page |
| `HOSTING_REGION` | empty | Region label on the landing page, for example `EU`. Empty hides the region line |

Leave `ROOT_REDIRECT_URL` empty when this process should show the hosting landing page. The landing page and `llms.txt` build their hosted URLs from `HOSTING_APP_DOMAIN` and `HOSTING_APP_SCHEME`, so each region shows its own domain. `GET /llms.txt` on the apex returns a short text description of the site.

## Django admin sign-in with Shellui

| Variable | Default |
| --- | --- |
| `ADMIN_SSO_CLIENT_ID` | empty |
| `ADMIN_SSO_CLIENT_SECRET` | empty |
| `ADMIN_SSO_ISSUER` | `https://id.shellui.com` |
| `ADMIN_SSO_JWKS` | empty |
| `ADMIN_SSO_REDIRECT_URI` | empty |
| `ADMIN_SSO_TOKEN_BASE_URL` | empty |
| `ADMIN_SSO_ONLY` | `false` |

With `ADMIN_SSO_CLIENT_ID` and `ADMIN_SSO_CLIENT_SECRET` set, `/admin/` shows **Connect with Shellui** first. Staff sign in on identity with their email, password and authenticator code, and the service checks the RS256 `id_token` (issuer, audience, nonce, `amr` with `otp`, and `is_staff` or `is_superuser`). Users are matched by identity subject. Staff flags follow identity on every sign-in. The username and password form stays below the button for accounts made with `createsuperuser`. Without a client ID only that form is shown.

Register the service on identity as an `OIDC_CLIENTS` entry with `"shellui_staff_admin": true` and the redirect URI `https://<service host>/admin/sso/callback/`. `ADMIN_SSO_ISSUER` is the identity origin, `https://id.shellui.com` by default. `ADMIN_SSO_JWKS` pins its JWKS on one line. Empty fetches `{issuer}/.well-known/jwks.json`. Set `ADMIN_SSO_REDIRECT_URI` in production to the registered callback URL, so it does not depend on the `Host` header or proxy settings. An identity superuser is a superuser here too. `ADMIN_SSO_TOKEN_BASE_URL` is the identity base URL for the code exchange only (`http://identity:8000` on a host where the public identity URL cannot be reached from the service). The authorize redirect and the `iss` check keep using `ADMIN_SSO_ISSUER`. Pin `ADMIN_SSO_JWKS` too in that case, since an empty value fetches the keys from the public issuer URL.

With `ADMIN_SSO_ONLY=true` and a client ID, `/admin/` is **Connect with Shellui** and nothing else. The password form is not shown, a posted password is refused, and a staff session that did not come from the Shellui sign-in is signed out, so a local `createsuperuser` account cannot open the admin. Only an account that is staff on identity gets in. The admin session lasts 1 hour. Without a client ID, or with the flag off, the local form is shown. Removing the client ID is the break-glass path when identity is down.

Run `migrate`. It adds `shellui_admin_sso_adminssolink` and `shellui_admin_sso_adminssosession`. See `docs/admin-sso.md` in [shellui-django](https://github.com/shellui/django-commons).

## OpenTelemetry

Traces, metrics, and the `trace_id` / `span_id` log fields stay off until you set an endpoint. Gunicorn, the Celery worker (beat runs in that process), and `manage.py` commands each set this up. Do not wrap the process with `opentelemetry-instrument`.

The default `service.name` is `hosting-service`. `service.version` is the package version. Outbound `requests` calls send a W3C `traceparent` header, and Celery tasks stay on the same trace.

| Variable | Default | Purpose |
| --- | --- | --- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | empty | Turns export on. Empty leaves telemetry off |
| `OTEL_EXPORTER_OTLP_HEADERS` | empty | Exporter headers, including collector auth. URL-encode values |
| `OTEL_SERVICE_NAME` | `hosting-service` | Overrides `service.name` |
| `OTEL_RESOURCE_ATTRIBUTES` | empty | Overrides resource keys that are present. Example: `deployment.environment=production,cloud.region=eu` |

`OTEL_EXPORTER_OTLP_PROTOCOL` stays `http/protobuf` (the default). `OTEL_SDK_DISABLED=true` leaves telemetry off even when an endpoint is set.

`SENTRY_ENVIRONMENT` is copied to `deployment.environment` when that key is missing from `OTEL_RESOURCE_ATTRIBUTES`. `HOSTING_REGION` is copied to `cloud.region` on the same rule. A single-token region is also `shellui.region` on the span.

Logs keep `[req=…]` from `X-Request-ID` and add `trace_id` and `span_id` (`0` when export is off). Spans may include `shellui.company_id`, `shellui.user_id`, `shellui.agent_id`, and `shellui.deploy_token_id`. Emails, tokens, and other free text are dropped.

These gauges use a `company_id` attribute:

- `shellui.hosting.apps`
- `shellui.hosting.apps.expired`
- `shellui.hosting.deployments`
- `shellui.hosting.active.deployments`
- `shellui.hosting.artifact.bytes`
- `shellui.hosting.deployments.24h`
- `shellui.hosting.deployments.7d`
- `shellui.hosting.deployments.30d`
- `shellui.hosting.access.pending`
- `shellui.hosting.access.approved`
- `shellui.hosting.access.denied`

Scheduled-job instruments are in [Scheduled jobs](maintenance-jobs.md#opentelemetry). `GET /hosting/v1/stats` is still the JSON summary.

## Error reporting

| Variable | Default | Purpose |
| --- | --- | --- |
| `SENTRY_DSN` | empty | Turns on Sentry. No personal data is attached |
| `SENTRY_ENVIRONMENT` | `development` or `production` from `DEBUG` | Sentry environment tag |
| `SENTRY_RELEASE` | the package version | Sentry release tag |
| `SENTRY_TRACES_SAMPLE_RATE` | `0` | Share of requests traced. `0` reports errors only |

## Health check

`GET /health/live` returns `200 ok` before host checks, the HTTPS redirect, sessions and the database. The Docker image runs `/usr/local/bin/python3 -I /usr/local/libexec/shellui-healthcheck.py` (a root-owned copy of `tools/healthcheck.py`, with an interpreter outside `/app`) against `http://127.0.0.1:8000/health/live` as its `HEALTHCHECK`, so Coolify and Docker need no extra config. It does not check Postgres or Redis. In worker mode it always passes. `GET /hosting/v1/health` stays the detailed status endpoint.

## Related

- [Run hosting-service](getting-started.md)
- [Security hardening](security-hardening.md)
- [PUBLISH.md](../PUBLISH.md)
