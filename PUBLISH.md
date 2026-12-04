# Publish and deploy

How to build, publish, and run the `shellui/hosting-service` Docker image on [Docker Hub](https://hub.docker.com/u/shellui) (repository created on first push).

Publishing is **manual** - there is no CI workflow for Docker Hub yet.

## Image overview

| Item        | Value                                                               |
| ----------- | ------------------------------------------------------------------- |
| Registry    | Docker Hub                                                          |
| Repository  | `shellui/hosting-service`                                           |
| Listen port | `8000`                                                              |
| Data volume | `/app/data` (SQLite `db.sqlite3` + filesystem artifacts under `media/`) |

The image contains application code and collected static files. Secrets and runtime configuration are supplied via environment variables at container start (see `.env.example`).

## Pre-release checklist

Complete these steps **before** building and pushing a release tag. Prefer the automated script (same checks run on PRs to `main`):

```bash
./tools/pre-release-check.sh
```

| Step | What it verifies |
|------|------------------|
| Version alignment | `pyproject.toml` version matches a dated `CHANGELOG.md` entry (`## [x.y.z] - YYYY-MM-DD`) and `uv.lock` |
| Build secrets | `.env` / `*.sqlite3` not tracked; `.gitignore` / `.dockerignore` exclude `.env`; built image has no `/app/.env` |
| Image smoke test | Throwaway Redis on a Docker network, then the image serves `/hosting/v1/health` with `status=ok` (`REDIS_URL` is required when `DEBUG` is false) |

Options: `--skip-docker`, `--image TAG`, `--port PORT`.

GitHub Actions: [`.github/workflows/pre-release.yml`](.github/workflows/pre-release.yml) on PRs to `main` and **workflow_dispatch**.

Manual equivalents (if you are not using the script):

### 1. Version alignment

Ensure these match the release version (e.g. `0.8.2`):

- `version` in `pyproject.toml` (OpenAPI / API metadata via `config.settings.VERSION`)
- `CHANGELOG.md` entry with date
- Git tag `v0.8.2` (optional but recommended; not enforced by the script)
- CI green on the release commit (`.github/workflows/ci.yml` + pre-release workflow)

### 2. No secrets in the build context

```bash
# .env must not be tracked or copied into the image
test ! -f .env || grep -qE '^\.env$' .gitignore

docker build -t shellui/hosting-service:release-check .
docker run --rm --entrypoint sh shellui/hosting-service:release-check \
  -c 'test ! -f /app/.env && echo "OK: .env not in image"'
```

`.dockerignore` excludes `.env`, `*.sqlite3`, `.git`, and local tooling artifacts. Only `.env.example` is included (placeholders only).

### 3. Smoke test the image

Covered by `./tools/pre-release-check.sh`.

## Publish to Docker Hub

Publishing a GitHub release runs `.github/workflows/publish.yml`. It builds `linux/amd64` and `linux/arm64` and pushes `shellui/hosting-service` tagged with the version, `major.minor` and `latest` (no `latest` for a prerelease). It needs the `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` repository secrets. The token needs read and write access to the repository and read access to public repositories. Run it again for an existing tag with **Run workflow**. The manual steps below stay as a fallback.

### Prerequisites

1. Docker Hub account with push access to the `shellui` organization (or your namespace).
2. Docker CLI logged in:

```bash
docker login
```

3. Clean git tree at the commit you intend to release.

### Tagging

For semver release `0.8.2`, typical Docker Hub tags:

| Tag      | Purpose                                  |
| -------- | ---------------------------------------- |
| `0.8.2`  | Exact release (pin in production)        |
| `0.8`    | Latest patch in the 0.8 line             |
| `latest` | Newest published release (use with care) |

### Option A - single platform (fastest, not recommended, see option B)

From the repository root:

```bash
VERSION=0.8.2
IMAGE=shellui/hosting-service

docker build -t "${IMAGE}:${VERSION}" .
docker push "${IMAGE}:${VERSION}"

# Optional extra tags
docker tag "${IMAGE}:${VERSION}" "${IMAGE}:0.8"
docker tag "${IMAGE}:${VERSION}" "${IMAGE}:latest"
docker push "${IMAGE}:0.8"
docker push "${IMAGE}:latest"
```

### Option B - multi-arch (recommended for production)

If you build on Apple Silicon, a plain `docker build` may produce `linux/arm64` only. Most cloud VMs expect `linux/amd64`. Publish both with buildx:

```bash
VERSION=0.8.2
IMAGE=shellui/hosting-service

docker buildx create --use --name multi 2>/dev/null || docker buildx use multi

docker buildx build \
  --platform linux/amd64,linux/arm64 \
  -t "${IMAGE}:${VERSION}" \
  -t "${IMAGE}:0.8" \
  -t "${IMAGE}:latest" \
  --push .
```

### Git tag (recommended)

```bash
VERSION=0.8.2
git tag -a "v${VERSION}" -m "Release ${VERSION}"
git push origin "v${VERSION}"
```

## Deploy

Pull and run the published image. Generate `SECRET_KEY` first with the command in [Configuration](docs/configuration.md).

```bash
docker volume create hosting-service-data

docker run -d \
  --name hosting-service \
  -p 8002:8000 \
  -v hosting-service-data:/app/data \
  -e SECRET_KEY='your_secret_key_here' \
  -e ALLOWED_HOSTS='hosting.example.com,*.shellui.app' \
  -e CSRF_TRUSTED_ORIGINS='https://hosting.example.com' \
  -e HOSTING_APP_DOMAIN='shellui.app' \
  -e IDENTITY_JWKS='{"keys":[...]}' \
  -e REDIS_URL='redis://redis:6379/0' \
  shellui/hosting-service:0.8.2
```

The entrypoint stays root only to chown `/app/data`, then execs itself through `setpriv --no-new-privs` so PID 1 is `appuser` and cannot gain new privileges. Migrations, **Gunicorn** (`config.wsgi:application`), and the in-container scheduler run as that user. The image has no `USER` instruction, so a Coolify volume that is still root-owned can be chowned on boot. Trivy `DS-0002` stays open because the image user is unset. The image healthcheck is `/usr/local/bin/python3 -I /usr/local/libexec/shellui-healthcheck.py`. The interpreter and the script are outside `/app` and owned by root. It passes as root and as a non-root uid. `REDIS_URL` is required when `DEBUG` is false. Env vars `GUNICORN_WORKERS` (default `2`), `GUNICORN_THREADS` (default `2`), and `GUNICORN_TIMEOUT` (default `120`) are passed through.

### Post-deploy production config check

Quick copy-paste commands and exit-code notes: [Run hosting-service](docs/getting-started.md).

After deploying a release, run the smoke script against the live HTTPS **platform** URL (API host - not every customer app subdomain):

```bash
./tools/prod-config-check.sh https://hosting.example.com
./tools/prod-config-check.sh https://hosting.example.com --slug vpzzsxvzsmp7
```

The script prints explicit `PASS:` / `FAIL:` / `WARN:` / `INFO:` lines and exits non-zero if any hard check fails. It verifies HTTPS reachability, that protected `/hosting/v1/*` routes return 401/403 (not 500) without a Bearer token, public `/hosting/v1/health` and `/llms.txt`, that `/` is not an open superuser signup form, permissive CORS for preview origins, optional app-host smoke with `--slug` or `--app-host`, and security headers (HSTS warn-only).

Optional environment:

| Variable             | Default                                      |
| -------------------- | -------------------------------------------- |
| `HOSTING_APP_DOMAIN` | `shellui.app` (used with `--slug`)           |
| `CORS_PROBE_ORIGIN`  | `https://example-preview-slug.shellui.app`   |

Full JWT deploy/CLI flows cannot be verified without identity-service tokens - the script prints guidance for `IDENTITY_JWKS` / `IDENTITY_SERVICE_URL` and waitlist approval.

**Coolify / internal Postgres:** if boot fails with SSL errors against an internal Docker Postgres, set `POSTGRES_SSL_REQUIRE=false` (same as identity-service). Hosting parses `POSTGRES_DATABASE_URL` with `ssl_require=false` by default; this env var matches identity when you need an explicit toggle in orchestration.

### Required runtime env vars (production)

`python manage.py generate_env --host hosting.example.com` prints this list with a fresh `SECRET_KEY`. See [docs/configuration.md](docs/configuration.md#generate-the-env).

| Variable | Notes |
|----------|--------|
| `SECRET_KEY` | Django sessions/CSRF. Generate one; `manage.py check --deploy` errors (`authapi.E005`) when `DEBUG=false` and the key is empty, a known placeholder, or shorter than 50 characters |
| `IDENTITY_JWKS_FILE`, `IDENTITY_JWKS`, `IDENTITY_JWKS_URL`, or `IDENTITY_SERVICE_URL` | JWKS for JWT verification in production (fetch from URL or `{IDENTITY_SERVICE_URL}/.well-known/jwks.json`; optional pin wins when set) |
| `IDENTITY_ISSUER` / `IDENTITY_AUDIENCE` | Required when `DEBUG=false` |
| `HOSTING_APP_DOMAIN` | e.g. `shellui.app` (required when `DEBUG=false`). Use a different registrable domain from identity and admin (`shellui.com`) |
| `ALLOWED_HOSTS` | Comma-separated hostnames |
| `HOSTING_BACKEND` | `filesystem` or S3 settings |
| `HOSTING_DEBUG_OPEN` | Must be **unset** or `false` in production (startup fails if enabled with `DEBUG=false`) |

Create the first Django superuser with `python manage.py createsuperuser` inside the container (or before first traffic). Do not rely on the public `/` bootstrap form in production - it is disabled when `DEBUG=false` unless you set a one-time `SETUP_TOKEN`.

### Optional runtime env vars

| Variable | Notes |
|----------|--------|
| `CORS_ALLOW_ALL_ORIGINS` | Default `true` (Bearer JWT is the API auth boundary). Set `false` + `CORS_ALLOWED_ORIGINS` for lock-down. |
| `CORS_ALLOW_CREDENTIALS` | Default `false`; must stay `false` when allow-all is on |
| `DJANGO_ADMIN_ENABLED` | Set `false` to disable `/admin/` when unused |
| `POSTGRES_SSL_REQUIRE` | Default `true` when `DEBUG=false`; set `false` for internal Postgres without TLS |
| `IDENTITY_SERVICE_URL` | Enables OAuth redirect sync for preview origins on identity-service |
| `EMAIL_SERVICE_URL` | email-service origin. Default `https://email.shellui.com` |
| `EMAIL_SERVICE_API_KEY` | Service key for event forwarding. Unset disables it |
| `ROOT_REDIRECT_URL` | Optional 301 for apex `/` |
| `SETUP_TOKEN` | One-time token for web superuser bootstrap when `DEBUG=false` (`/?setup_token=<token>`) |
| `POSTGRES_DATABASE_URL` | Use Postgres instead of SQLite |
| `REDIS_URL` | Required when `DEBUG=false`. Shared cache and scheduled-job broker. Example: `redis://redis:6379/0`. Missing it fails `check --deploy` (`authapi.E004`) and the container exits 1. Optional when `DEBUG=true` |
| `SCHEDULER_ENABLED` | Default `true`. `false` keeps the Celery worker out of this container. `REDIS_URL` is still required in production |
| `CELERY_BROKER_URL` | Optional. Defaults to `REDIS_URL`. Does not replace `REDIS_URL` |
| `HOSTING_RATE_LIMIT_*` | Tune deploy/upload/delete rate limits - see `docs/security-hardening.md` |
| `SENTRY_DSN` / `SENTRY_ENVIRONMENT` | Error reporting |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OpenTelemetry collector. Empty leaves traces and metrics off |
| `OTEL_EXPORTER_OTLP_HEADERS` | Collector auth headers. URL-encode values |
| `OTEL_SERVICE_NAME` | Overrides the default `hosting-service` |
| `OTEL_RESOURCE_ATTRIBUTES` | Example: `deployment.environment=production,cloud.region=eu` |
| `AWS_*` | django-storages when `HOSTING_BACKEND=s3` |

Do not list every preview slug in CORS env - OAuth redirect sync on identity handles login bounce origins.

### Redis (required in production)

When `DEBUG=false`, hosting-service needs Redis for rate limits and for the in-container scheduler (`retry_webhooks`, `purge_expired_data`).

1. Add a **Redis** service in Coolify (or run Redis on the VPS).
2. On every hosting-service container (web and worker), set **`REDIS_URL`**, for example:
   - Same Coolify project, internal hostname: `redis://redis:6379/0`
   - Managed Redis with a password: `redis://:password@host:6379/0`
3. Redeploy. The entrypoint exits 1 if `REDIS_URL` is unset, and `manage.py check --deploy` reports `authapi.E004`. `SCHEDULER_ENABLED=false` does not remove that requirement. `CELERY_BROKER_URL` does not replace `REDIS_URL`.

Local development (`DEBUG=true`) can leave `REDIS_URL` unset. The scheduler stays off and logs a warning. Docker Compose in this repo starts Redis and sets `REDIS_URL` for you.

`authapi.W001` still warns when a multi-worker process is on the in-memory cache. In production that situation is the `E004` error above.

## Security notes

See [`docs/security-hardening.md`](docs/security-hardening.md) and [`docs/claim-trust.md`](docs/claim-trust.md) for CORS, rate limits, HSTS, admin isolation, and JWT claim trust.

| Topic | Status |
|-------|--------|
| `.env` in image | Excluded via `.dockerignore` |
| Runtime `SECRET_KEY` / JWKS | Must be provided; never baked into the image |
| `DEBUG` | Defaults to `false` in Dockerfile |
| SQLite / artifact files | Excluded from image; use volume or S3 + Postgres |

Do not commit `.env` or real AWS keys to git. Do not pass secrets as Docker build args unless you accept they may appear in image history.

## Rollback

Pull and run a previous tag or digest:

```bash
docker pull shellui/hosting-service:0.8.1
```

Data in `hosting-service-data` (or Postgres / S3) is independent of the image tag; test migrations when downgrading.
