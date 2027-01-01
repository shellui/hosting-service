# Change Log

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/)
and this project adheres to [Semantic Versioning](https://semver.org/).

<!---
## [x.y.z] - yyyy-mm-dd

### ✨ Feature - for new features
### 🛠 Improvements - for general improvements
### 🚨 Changed - for changes in existing functionality
### ⚠️ Deprecated - for soon-to-be removed features
### 📚 Documentation - for documentation update
### 🗑 Removed - for removed features
### 🐛 Bug Fixes - for any bug fixes
### 🔒 Security - in case of vulnerabilities
### 🏗 Chore - for tidying code

See for sample https://raw.githubusercontent.com/favoloso/conventional-changelog-emoji/master/CHANGELOG.md
-->

## [0.14.6] - 2027-01-01

### 🔒 Security

- Django 6.1.4 fixes CVE-2026-132092 (critical SQL injection in range and in lookups), CVE-2026-124827 (high), CVE-2026-132809, CVE-2026-125673, CVE-2026-127929, CVE-2026-119642, and CVE-2026-115868. `shellui-django` 0.10.4 still pins Django 6.1.3, so this service overrides that pin until the library catches up.

## [0.14.5] - 2026-12-06

### ✨ Feature

- With `ADMIN_SSO_CLIENT_ID` set, `ADMIN_SSO_ONLY=true` makes `/admin/` Connect with Shellui and nothing else. The username and password form is not shown, a posted password is refused, and a staff session that the Shellui sign-in did not create is signed out. The admin session lasts 1 hour. Unset, nothing changes. Without a client ID the local form is back, which is the break-glass path.
- `ADMIN_SSO_TOKEN_BASE_URL` sends the sign-in code exchange to an internal identity URL, for a service on the same host as identity whose public identity URL cannot be reached from it. Needs `shellui-django` 0.10.4. No new migration.

## [0.14.4] - 2026-12-04

### 🔒 Security

- An agent with `mcp_access` of `ask` cannot upload a deployment artifact or call other direct REST writes. An approved `ask` write through `POST /mcp` still runs, including Shellui Actions rules, and only after that approval is consumed. An agent with `mcp_access` of `full` can still upload.
- Hosted request logs store the path only. The query string is not kept. The per-app cap is unchanged.
- The image entrypoint stays root only to chown `/app/data`, then execs itself through `setpriv --no-new-privs` so PID 1 is `appuser` and cannot gain new privileges. Gunicorn and Celery run as that user. There is no `USER` instruction, so existing Coolify volumes that are still root-owned keep working. Trivy `DS-0002` stays open because the image user is unset. Docker runs `/usr/local/bin/python3 -I /usr/local/libexec/shellui-healthcheck.py`. Both paths are outside `/app` and owned by root, so `appuser` cannot replace the interpreter or the script. That check passes as root and as a non-root uid.
- `shellui-django` 0.10.3 records each Shellui admin sign-in in `shellui_admin_sso_adminssosession` (migration `0002_adminssosession`). Run `migrate`. Identity back-channel logout deletes those sessions. A `staff_revoked` logout also sets `is_active`, `is_staff`, and `is_superuser` to false. The next Shellui sign-in does not turn the row back on. A local operator sets `is_active` to true, and the person signs in again. MCP response masking also redacts `passwd`, `otp`, `totp`, `pwd`, `passcode`, `pincode`, `session`, `cookie`, `pin`, and `cvv`.

## [0.14.3] - 2026-12-02

### 🛠 Improvements

- `shellui-django` 0.10.2: the admin **Connect with Shellui** button shows the official Shellui S mark to the left of the label, in the light and dark Django admin themes. No migration.

## [0.14.2] - 2026-12-01

### 🛠 Improvements

- `shellui-django` 0.10.1: the Django admin sign-in checks `azp` against the client ID whenever the `id_token` carries it, also with a single string `aud`. No migration.

## [0.14.1] - 2026-11-30

### 🐛 Bug Fixes

- Celery Beat used the default PersistentScheduler, which writes a shelve/dbm file under `/tmp`. On Python 3.14 that file is `dbm.sqlite3`, and Beat can crash with `locking protocol` while the worker stays up, so the container stayed healthy after scheduled jobs had stopped. Beat now uses the in-memory scheduler (`celery.beat.Scheduler`) and runs as its own supervised process. If Beat exits, the entrypoint stops the other processes and the container exits, so Coolify restarts it. A restart starts a fresh schedule from the job definitions: last-run times are not kept, so a job whose tick fell during downtime waits until the next interval instead of running twice. If a child ignores SIGTERM, the entrypoint SIGKILLs it after 30 seconds so `docker stop` does not hang. In worker mode the entrypoint writes a marker file so the image healthcheck can pass without an HTTP server (modelled on identity-service 0.13.4). Local compose sets `stop_grace_period: 45s` on the service containers so `docker compose stop` outlasts the 30-second entrypoint grace.

## [0.14.0] - 2026-11-30

### ✨ Feature

- Django admin offers **Connect with Shellui**: staff sign in with their Shellui identity account, password and authenticator code, and the username and password form stays below for `createsuperuser` accounts. Off until `ADMIN_SSO_CLIENT_ID` and `ADMIN_SSO_CLIENT_SECRET` are set, see [Configuration](docs/configuration.md). New table `shellui_admin_sso_adminssolink` (additive migration). Needs `shellui-django` 0.10.0.

## [0.13.0] - 2026-11-28

### 🚨 Changed

- Request fields that name a destination are marked `x-mcp-destination` in the OpenAPI schema and the MCP tool schemas: custom domain `hostname` and the action rule `url`. The gateway reads the marker to show those values first and in full on the approval prompt. No request or response changes. Needs `shellui-django` 0.9.0.
- The contract test fails when a new write-tool argument named like a destination (`*url`, `*uri`, `*host`, `*email`, `*domain`, `*origin`, `redirect*`, `callback*`) is neither marked `x-mcp-destination` nor on a short allow-list, and the tools now declare `destinations_declared` so the approval prompt does not warn about them. No request or response changes.

- `HOSTING_FRAME_ANCESTORS` is unset by default, and unset sends no `frame-ancestors` header, as before. When set, hosted responses send exactly that policy (`'none'` also sends `X-Frame-Options: DENY`) and a hosted response cannot replace it.
- An archive that is not gzip, or that has no servable file, is now refused.
- `shellui-django` 0.9.0 with Django 6.1.3, Django REST framework 3.18.3 and drf-spectacular 0.30.0. The shellui-django pins are exact, so these move together.
- gunicorn 27.0.1. A request whose `Transfer-Encoding` does not end with `chunked` (for example `identity` alone) now gets HTTP 400. No gunicorn setting changed.
- Django 6.1 requires PostgreSQL 15 or newer, and drops 14. Check the database of any deployment before upgrading. CI runs PostgreSQL 18.
- drf-spectacular 0.30 describes blank URL and slug fields as `oneOf` (the field's format or an empty string) in the OpenAPI schema. Generated clients and the published schema see that change. The API itself does not change.

### 🔒 Security

- Agent access tokens authenticate `POST /mcp` and the direct artifact upload Shellui MCP returns for a filesystem backend. Other REST routes refuse them. The principal uses `owner_user_id` when the token has one, and is never a company owner or staff. A missing `mcp_access` claim is read-only. A bearer token with `token_type` `refresh` is refused.
- The direct artifact upload runs the same checks as `POST /mcp` for an agent: audience, rate limit, delegated live authority, revocation (fail closed when Identity cannot be reached) and service scope. A revoked agent can no longer upload.
- Archive extraction reads the artifact as a gzip stream only (no bz2, xz or zstd) through a reader that stops at a hard limit on decompressed bytes, and opens the tar in stream mode. Every member counts toward the member and byte caps, extracted or skipped. PAX and GNU long-name headers are capped at 64 KiB each, with a total budget. Sparse members are refused. `HOSTING_MAX_EXTRACT_MEMBERS` (default 10000) caps members.
- A truncated or corrupt archive, a missing tar end marker, a repeated path, a file and a folder with the same name (`a` and `a/b`), an archive with no servable file, and any storage error during extraction all raise an extract error. The partial files are removed and the deployment is marked failed, not left in `uploading`. The response is a 4xx, not a 500.
- `HOSTING_FRAME_ANCESTORS` is validated source by source and fails the startup check (`hosting.E003`) when it is not strict. Allowed: `'self'`, `'none'` on its own, and exact `https` origins. Refused: `*`, bare schemes, wildcard hosts such as `https://*.shellui.app`, commas, `http` origins, paths, and `'none'` mixed with other sources. Per-deployment frame settings come in a later change.
- `manage.py check` fails (`hosting.E001`) when `HOSTING_APP_DOMAIN` shares a cookie parent with a host in `HOSTING_COOKIE_PARENT_HOSTS`, `IDENTITY_SERVICE_URL`, `IDENTITY_ISSUER` or `CSRF_TRUSTED_ORIGINS`. `check --deploy` fails (`hosting.E002`) when none of those names a host and `DEBUG=false`.
- Django 6.1.3 includes the Django security releases of October and November 2026, among them a fix for memory use when parsing large multipart uploads.

### 🏗 Chore

- Node.js 26, the current LTS, for the image build stage and CI.
- GitHub Actions: actions/checkout v7, actions/setup-node v7, astral-sh/setup-uv v10.4.0, docker/build-push-action v7, docker/login-action v4, docker/metadata-action v6, docker/setup-buildx-action v4, docker/setup-qemu-action v4, peter-evans/dockerhub-description v5.0.0.
- Python dependencies: python-dotenv 1.2.4, psycopg 3.3.9, sentry-sdk 2.77.0, cryptography 50.0.2, requests 2.34.2, redis 8.2.0, celery 5.7.0.
- npm dependencies: @tailwindcss/cli 4.3.5, tailwindcss 4.3.5.
- CI runs `manage.py makemigrations --check --dry-run`, so a model change without a migration fails the build.
- CI pins Python 3.14.10 and uv 0.13.10, and the Dockerfile copies the same uv, so CI and the image run the same interpreter and the same tool.
- The models now match the migration history: `AppCustomDomain` and `HostedAppRequestLog` name their indexes as the database already has them, and `HostedAppRequestLog.id` is declared as migration 0008 declares it. No database change and no new migration.

## [0.12.3] - 2026-11-25

### 🛠 Improvements

- Hosted-app unavailable and expired pages use the same Shellui header, card, and dark-mode layout as Identity. Favicons and CSS are inlined so app subdomains no longer request platform `/static/` paths.

## [0.12.2] - 2026-11-25

### 🐛 Bug Fixes

- Include `apps_expired`, `deployments_24h`, `deployments_7d`, and `deployments_30d` in `GET /hosting/v1/stats` so the Shellui admin dashboard card reads JSON statistics without the removed `/hosting/v1/metrics` route.

## [0.12.1] - 2026-11-24

### 🐛 Bug Fixes

- The Celery worker no longer registers the hosting and scheduled-job gauges. Its thread pool shares one database connection, so the metric reader thread failed with `another command is already in progress`. Gunicorn still publishes the gauges.

## [0.12.0] - 2026-11-24

### ✨ Feature

- OpenTelemetry traces, metrics, and log correlation. Export stays off until `OTEL_EXPORTER_OTLP_ENDPOINT` is set. `service.name` defaults to `hosting-service`, and `service.version` is the package version.
- Gunicorn, the Celery worker and embedded beat, and `manage.py` commands set up telemetry. Outbound `requests` calls send W3C `traceparent`. Celery tasks stay on the same trace.
- Log lines keep `X-Request-ID` and add `trace_id` and `span_id`.
- Hosting and scheduled-job Prometheus series are now OpenTelemetry instruments with the same meaning. Hosting gauges still use a `company_id` attribute. Names are in [Configuration](docs/configuration.md#opentelemetry) and [Scheduled jobs](docs/maintenance-jobs.md#opentelemetry).

### 🗑 Removed

- **Breaking:** `GET /hosting/v1/metrics` and `GET /hosting/v1/metrics/all` are removed. Read the same numbers from the OpenTelemetry collector. `GET /hosting/v1/stats` is unchanged.
- hosting-service no longer reads the `pat_agm` claim. Tokens that still carry it work for every other check. That claim was never stored, so this release has no migration.

### 📚 Documentation

- Configuration, the API reference, scheduled jobs, and the Docker image docs describe the `OTEL_*` variables and the removed routes.

## [0.11.0] - 2026-11-18

### ✨ Feature

- MCP endpoint for agents at `POST /mcp`, with OAuth metadata and OpenAPI descriptions.
- Company-owner REST and MCP tools for custom domains, app environment variables, and bounded request logs.
- Artifact upload URL tools for agent deployments.
- Domain and environment-variable events for auditing.
- Static hosting returns an explicit empty runtime log contract.

### 🛠 Improvements

- MCP tool names match the ai-service gateway (`hosting_<verb>_<noun>`). OpenAPI operation ids stay the same.
- Custom domain responses keep `verified` and `serving` false until the platform confirms DNS. Environment variable values are never returned.
- Each MCP tool has a pinned input schema.
- `tools/list` publishes flat arguments, enums, and read or destructive hints.
- `tools/list` keeps registry `_meta` for the ai-service gateway.
- A direct `POST /mcp` returns this service's full catalog. The ai-service gateway defaults to a short discovery list.

### 🚨 Changed

- Production JWKS can be fetched from `IDENTITY_JWKS_URL` or `{IDENTITY_SERVICE_URL}/.well-known/jwks.json`. Pinned `IDENTITY_JWKS_FILE` or `IDENTITY_JWKS` still wins when set.
- `POST /mcp` signs calls to identity-service with this service's RS256 key. Set `HOSTING_SERVICE_SIGNING_KEY` or `HOSTING_SERVICE_SIGNING_KEY_FILE`, and set `HOSTING_SERVICE_ISSUER` to this service's public origin. Without that key, MCP refuses every agent.
- Destructive MCP tools need an Identity approval before they run, including when `mcp_access` is `full`. That covers deletes, deployment finalize and rollback, custom domain changes, environment variable writes, deploy-token revoke, Shellui Actions secret rotation, sample webhook sends, and requeued deliveries. Creating or updating a Shellui Actions rule stays non-destructive.
- Dependabot version updates now open against `develop`.

### 🐛 Bug Fixes

- `tools/call` sends JSON bodies as `application/json`, so write tools no longer fail with an unsupported media type.
- A consumed destructive approval now runs the write.
- Rate limits key agents by `agent_id`, so agents no longer share one bucket.
- Approval consume succeeds only when identity-service returns `consumed: true`.
- When identity-service approval state cannot be read, hosting does not invent a pending approval or create a duplicate.
- Direct artifact upload URLs stay visible to safe-read agents. Presigned S3 URLs stay masked.
- MCP revocation lists are verified with the pinned JWKS or `IDENTITY_JWKS_URL`.
- Tool results encode datetime values, and list responses stay JSON arrays.
- Approval create sends an empty JSON body. Arguments stay in the signed assertion.
- ReDoc and Swagger UI render without waiting on the Shellui SDK.
- `POST /mcp` caches the OpenAPI schema under a lock, so concurrent calls no longer return HTTP 500.

### 🔒 Security

- Delegated agent authority is checked with identity-service before a tool runs. Failed or incomplete authority is denied. An identity-service outage on that check returns unavailable, not a silent allow.
- After a trusted revocation poll, only a single matching agent row can deny that token. Mismatch, absence, or duplicate rows fail closed.
- Hosting logs for failed identity-service calls omit raw upstream response text.
- Hosting no longer overrides service JWT signing to HS256.
- `POST /mcp` refuses staff principals. Agents cannot create deploy tokens or read plaintext token values.

### 🗑 Removed

- Hosting no longer posts tool-call logs to identity-service. The ai-service gateway records each `tools/call`. Token checks, revocation, and approvals stay.

### 📚 Documentation

- New handbook pages cover Shellui MCP and the local dev stack. Configuration docs cover production JWKS fetch.
- The publish workflow updates the Docker Hub overview from `docker/README.md`.

### 🏗 Chore

- Use `shellui-django[mcp]==0.5.1` instead of a vendored copy. The public key is at `/.well-known/jwks.json`.
- The Dockerfile `dev` target installs dependencies for the Shellui dev stack. Compose publishes this service on port 8003.
- The docs build fetches identity, storage, and email docs so links outside hosting still resolve.

### ⬆️ Upgrade notes

- Apply migrations through `0008_custom_domains_env_request_logs`.
- To serve `POST /mcp`, set `HOSTING_SERVICE_SIGNING_KEY` or `HOSTING_SERVICE_SIGNING_KEY_FILE`, and set `HOSTING_SERVICE_ISSUER` to this service's public origin. Set the same issuer on identity-service.
- `IDENTITY_JWKS` is optional in production when `IDENTITY_JWKS_URL` or `IDENTITY_SERVICE_URL` is set. A pin still wins when it is set.
- The Docker Hub overview step needs repository secrets `DOCKERHUB_DESCRIPTION_USERNAME` and `DOCKERHUB_DESCRIPTION_TOKEN`. Use a Docker Hub access token with Read, Write, and Delete, from a user with Admin on `shellui/hosting-service`. Image publish still uses `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN`. The overview step is skipped when the description secrets are unset.

## [0.10.1] - 2026-11-01

### 🐛 Bug Fixes

- Access log: every response carries `X-Request-ID`, access lines never include request headers, and a logging error no longer prints request headers or tokens to stderr.

## [0.10.0] - 2026-11-01

### ✨ Feature

- Company deletion: identity-service flags a deleted company and a Celery job purges its apps, deployments and artifacts (S3 or disk) every 60 seconds.

## [0.9.1] - 2026-11-01

### 🐛 Bug Fixes

- **Artifact upload:** archives over 12 MB are streamed instead of failing with HTTP 400, and an archive over `HOSTING_MAX_UPLOAD_BYTES` gets a 413 with its size and the limit.

## [0.9.0] - 2026-10-29

### ✨ Feature

- **Deploy tokens:** company `shellui_dt_` tokens so CI can create and update 7-day previews. Shown once, stored hashed, revocable, with optional expiry and `last_used_at`. A token can only prepare, upload and finalize preview deploys of its company.

### 📚 Documentation

- **Deploy with the CLI:** new page with preview deploys and a GitHub Actions example.

## [0.8.2] - 2026-10-27

### 🐛 Bug Fixes

- **API docs:** ReDoc and Swagger UI load from the service's own static files, so `/api/docs/redoc/` renders again.

## [0.8.1] - 2026-10-24

### 🛠 Improvements

- **Landing:** The homepage and `llms.txt` show this region's domain, and `HOSTING_REGION` adds a region line.

## [0.8.0] - 2026-10-24

### ✨ Feature

- **Health check:** The image has a Docker `HEALTHCHECK` on `/health/live`, with no database or Redis check.
- **Docker Hub:** A published GitHub release pushes a multi-arch image to `shellui/hosting-service`.
- **generate_env:** `manage.py generate_env` prints the production env with a fresh `SECRET_KEY`.

### 🛠 Improvements

- **Errors:** Error pages use the Shellui design, and API errors always return JSON.

### 🔒 Security

- `SECRET_KEY` shorter than 50 characters or a placeholder is refused when `DEBUG=false`.
- JWKS verification rejects a token whose `kid` is not in the key set.
- Secure session and CSRF cookies use the `__Host-` prefix, and hosted app responses drop parent-domain cookies.
- Startup warns when `HOSTING_APP_DOMAIN` shares a parent domain with a service URL.
- `manage.py check --deploy` reports a weak `SECRET_KEY` as `authapi.E005`.

### 🏗 Chore

- `.env.example` is generated from `config/env_registry.py` and lists only the required settings.

### 📚 Documentation

- Configuration docs cover a region `HOSTING_APP_DOMAIN` such as `eu.shellui.app` and a per-region `EMAIL_SERVICE_URL`.

## [0.7.1] - 2026-10-24

### 🐛 Bug Fixes

- **Region apex:** `HOSTING_APP_DOMAIN` with three labels, such as `eu.shellui.app`, shows the landing page instead of the 404 for an app called `eu`.

### 🔒 Security

- Bump `djangorestframework` to 3.18.2 and `certifi` to 2026.10.19 for published advisories.

## [0.7.0] - 2026-10-13

### 🐛 Bug Fixes

- **Hosted app navigation:** Hosted apps send `Cross-Origin-Opener-Policy: unsafe-none` so a link from another site opens in Firefox.
- **OAuth redirect sync:** A deploy registers the site origin when `IDENTITY_SERVICE_URL` is unset, JWKS is pinned, and `IDENTITY_JWKS_URL` is `{origin}/.well-known/jwks.json`. Finalize registers the origin again. Preview and finalize return `oauth_redirect_registered`, `oauth_redirect_origin`, and `oauth_redirect_warning`. `manage.py sync_oauth_redirects --access-token` backfills apps already deployed for that token's company.

## [0.6.1] - 2026-10-07

### 🐛 Bug Fixes

- Scheduled `retry_webhooks` locks only the outbox row, so email deliveries with no action rule succeed on Postgres.

## [0.6.0] - 2026-10-07

### ✨ Feature

- The image runs `retry_webhooks` every minute and `purge_expired_data` hourly at minute 17, with a Redis lock so one run proceeds across replicas.
- Staff read job health at `GET /api/v1/scheduled-jobs`. Scheduler series stay on `GET /hosting/v1/metrics/all`.
- With `EMAIL_SERVICE_API_KEY` set, hosting events are posted to email-service, and every event is stored for `GET /api/v1/actions/event-log`.

### 🚨 Changed

- Production (`DEBUG` false) requires `REDIS_URL`. The container exits if it is missing.

### 📚 Documentation

- The handbook covers setup, apps, preview URLs, company access, scheduled jobs, email, and the API.

### 🐛 Bug Fixes

- A `company_id` query that matches the token is accepted on Shellui Actions admin routes. Django admin deletes remove stored artifacts, and a failed extract stays `failed`.

### 🔒 Security

- Private email-service URLs need `EMAIL_SERVICE_ALLOW_PRIVATE`. Webhook and email bodies omit tokens, sign-in links, and secret-shaped fields.
- Access logs omit query strings and Referer. Sentry drops those, authorization headers, and stack locals.

### ⬆️ Upgrade notes

- Apply migrations through `0004_scheduled_job_runs`, set `REDIS_URL`, and drop any external cron for these two jobs (or set `SCHEDULER_ENABLED=false`).

## [0.5.0] - 2026-09-29

### ✨ Feature

- **Shellui Actions webhooks:** Deliver `hosting.*` events through a DB-backed outbox with signed envelopes and SSRF-safe HTTP. Manage rules via the company admin API at `/api/v1/actions/*` (aligned with identity-service). Failed deliveries retry with backoff via `python manage.py retry_webhooks`.
- **n8n integration:** `whsec_` signing secrets, UTF-8 JSON bodies, `X-Shellui-Event` and `X-Shellui-Delivery-Attempt` headers, `Retry-After` on 429/503, and retryable 404s. Rotate with `POST …/rotate-secret`; the secret is only returned on create and rotate (`has_secret` and `secret_hint` otherwise).
- **Redis cache:** Optional `REDIS_URL` shares rate-limit counters across workers (LocMem stays the default). Deploy check `authapi.W001` warns when production runs LocMem with `GUNICORN_WORKERS` > 1.

### 📚 Documentation

- **Shellui Actions:** [docs/actions.md](docs/actions.md) covers webhook rules, the event catalog, and the retry cron.
- **n8n:** [docs/n8n.md](docs/n8n.md) and a [signature verification example](docs/examples/verify-shellui-webhook.mjs).
- **Redis:** `REDIS_URL` documented in `.env.example`, [README.md](README.md), [PUBLISH.md](PUBLISH.md), [docker-compose.yml](docker-compose.yml), and [docs/security-hardening.md](docs/security-hardening.md).
- **Agent notes:** Root `AGENTS.md` with Shellui writing and design guidelines for coding agents.

### 🐛 Bug Fixes

- **Pre-release smoke test:** Supplies `IDENTITY_ISSUER` / `IDENTITY_AUDIENCE`, disables the SSL redirect for local curls, and dumps container logs if health never goes ready.
- **HTTPS webhooks on Python 3.14:** `webhook_transport.py` uses identity-service pinned TLS connect (`PinnedHTTPSConnection`, IPv6 Host/SNI parsing).
- **Admin send-test:** Sends fresh UUID and timestamp sample values; the events catalog preview stays static.

### 🔒 Security

- **Webhook SSRF (matches identity v0.6.0):** Rejects non-global resolved addresses, including CGNAT `100.64.0.0/10`, plus NAT64, 6to4, and IPv4-compatible IPv6 literals. Changing a webhook URL clears `allow_private_urls` until a superuser re-enables it.
- **Client IP behind proxies:** With `TRUSTED_PROXY_IPS` set, rate limits key on the rightmost untrusted `X-Forwarded-For` hop, not the client-controlled leftmost one. Hops are normalized, IPv4-mapped proxies match CIDRs, and IPv6 buckets by /64.

### ⬆️ Upgrade notes

- **Migrations:** Run them after upgrading (`apps.actions` adds the webhook outbox tables).
- **Webhook retries:** Schedule `python manage.py retry_webhooks` every minute (`* * * * *`).
- **Multiple workers:** Set `REDIS_URL` (e.g. `redis://redis:6379/0`) when `GUNICORN_WORKERS` > 1.
- **Reverse proxy:** Set `TRUSTED_PROXY_IPS` to your proxy CIDRs so rate limits see the real client IP ([docs/security-hardening.md](docs/security-hardening.md)).

## [0.4.1] - 2026-09-22

### 🛠 Improvements

- **Homepage:** Overall refresh of branding, layout, and styling.

## [0.4.0] - 2026-09-18

### 📚 Documentation

- **Prod config check:** `./tools/prod-config-check.sh` runs post-deploy HTTPS smoke tests (mirrors identity-service); documented in README and PUBLISH.md.
- **Security guides:** [docs/security-hardening.md](docs/security-hardening.md) (CORS, rate limits, transport, admin isolation, Postgres SSL) and [docs/claim-trust.md](docs/claim-trust.md) (JWT privileged claims, JWKS pinning).
- **Access approval:** README, `.env.example`, and PUBLISH.md cover staff-only approval and the explicit `HOSTING_DEBUG_OPEN` opt-in.

### 🐛 Bug Fixes

- **Pre-release smoke test:** Supplies `IDENTITY_ISSUER` / `IDENTITY_AUDIENCE`, disables the SSL redirect for local curls, and dumps container logs if health never goes ready.

### 🔒 Security

- **First-run bootstrap:** With an empty user table and `DEBUG=false`, the `/` superuser form is hidden and POST returns 403 without a valid `SETUP_TOKEN` (query param, hidden field, or `X-Setup-Token` header). Prefer `python manage.py createsuperuser` in production.
- **Staff-only access approval (H-11):** Only staff can move `POST /hosting/v1/access` requests to `approved` or `denied`; company owners can no longer self-approve.
- **Fail-closed debug bypass (M-28):** Only an explicit truthy `HOSTING_DEBUG_OPEN` skips the waitlist; `DEBUG=true` no longer enables it.
- **Production hardening (M-01, M-07, M-23, H-12, #12):**
  - CORS allow-all requires `CORS_ALLOW_CREDENTIALS=false` (startup fails otherwise).
  - HSTS and secure cookies when `DEBUG=false`.
  - Postgres `ssl_require` by default (`POSTGRES_SSL_REQUIRE=false` to opt out).
  - `IDENTITY_ISSUER`, `IDENTITY_AUDIENCE`, and pinned JWKS required in production.
  - Optional `DJANGO_ADMIN_ENABLED=false`.
- **Rate limits (M-02, #12):** Cache-backed limits on preview/deploy, upload, finalize, rollback, delete, and access requests.
- **Tar extraction (M-25, M-26, M-27):** Caps on file count, total uncompressed size, and per-file size, with atomic rollback. Member paths are normalized and `..` components rejected; static serving rejects literal and URL-encoded path traversal.

## [0.3.0] - 2026-09-12

### ✨ Feature

- **Apex landing page:** `shellui.app` gets a shellui.ai-style page with a light/dark toggle and links to the website, docs, playground, GitHub, and shellui.ai. Leave `ROOT_REDIRECT_URL` empty to show it.

### 🛠 Improvements

- **Faster app serving (#4):** One storage round-trip per file, no `index.html` checks for static assets, a short slug-to-app cache (`HOSTING_SERVE_CACHE_TTL_SECONDS`, default 45s, cleared on deploy), and `immutable` Cache-Control for content-hashed assets.
- **Landing copy:** Shellui wordmark, deploy-ready copy with a `shellui login` / `shellui deploy` example, and a `/llms.txt` overview for agents.

### 📚 Documentation

- **Root redirect:** `ROOT_REDIRECT_URL` is optional; unset it on the hosting apex to show the landing page.

## [0.2.1] - 2026-09-07

### ✨ Feature

- **Prometheus metrics:** `GET /hosting/v1/metrics` and `/hosting/v1/metrics/all` for apps, deployments, artifacts, and access. Requires a staff or company-owner JWT or PAT (same model as storage-service and identity-service).

### 🛠 Improvements

- **Swagger from Admin:** Swagger UI auto-applies the Shellui session token when opened from Admin (same preauthorize flow as identity-service and storage-service).

### 📚 Documentation

- **README and PUBLISH.md:** Refreshed for metrics, Swagger preauthorize, and Docker Hub publish/deploy examples.

## [0.2.0] - 2026-09-04

### ✨ Feature

- **Custom 404:** Friendly HTML page for missing, expired, or unpublished app subdomains.
- **OAuth redirect sync:** Create, redeploy, and delete forward the caller's JWT to identity-service (`IDENTITY_SERVICE_URL`) to add or remove the site origin on the OAuth redirect allowlist. Hosted shells log in without manual allowlist edits.

### 🚨 Changed

- **Permissive API CORS:** Defaults to `CORS_ALLOW_ALL_ORIGINS=true` with `CORS_ALLOW_CREDENTIALS=false` (Bearer JWT auth). Preview origins no longer need per-slug `CORS_ALLOWED_ORIGINS` entries.

### 🐛 Bug Fixes

- **App subdomains serve every path:** `{slug}.shellui.app` serves the hosted site for all paths, including `/admin`. Admin, API, and docs stay on the apex, so React Router refreshes no longer land on Django admin.

### 🔒 Security

- **Dependency bumps:** Clear `pip-audit` findings with Django `6.0.8`, cryptography `50.0.0`, djangorestframework `3.17.2`, requests `2.33.0`, and PyJWT `2.13.0`.

### 🏗 Chore

- **CI:** GitHub Actions runs Django tests, `uv lock --check`, `pip-audit`, gitleaks, lychee link checks, and a Docker build on PRs and `main`/`develop`.
- **Pre-release checks:** `./tools/pre-release-check.sh` and `.github/workflows/pre-release.yml` run on PRs to `main`.

## [0.1.0] - 2026-09-03

### ✨ Feature

- **Initial service:** Django project with JWT auth, company access waitlist, app and deployment management, and stats API under `/hosting/v1/*`, bootstrapped from storage-service patterns.
- **Preview deploys:** `POST /hosting/v1/preview` creates a new slug per deploy, with optional slug redeploy and a 7-day TTL.
- **Subdomain serving:** Public static sites at `https://{site_slug}.shellui.app/` (local dev: `/etc/hosts` + `HOSTING_APP_DOMAIN=shellui.local`).
- **Finalize and browse:** Deployment finalize extracts `artifact.tar.gz`; API responses include `urls.url`.
- **App deletion:** `DELETE /hosting/v1/apps/{ref}` removes the app, its deployments, and stored artifacts.
- **Apex redirect:** Optional `ROOT_REDIRECT_URL` for a 301 from apex `/` (e.g. to https://shellui.com). Unset keeps the landing page; app subdomains are unaffected.
- **Waitlist bypass:** `approve_hosting_access` management command for local and production.

### 🗑 Removed

- **Compatibility ranges:** Dropped app compatibility ranges and `GET /hosting/v1/apps/{app}/resolve`; preview hosting always serves the current deployment.
