---
description: Production controls for CORS, rate limits, JWT checks, HTTPS, Postgres, admin, and client IP.
---

# Security hardening

Set the controls on this page before you expose hosting-service beyond a local machine. Defaults below follow `DEBUG=false` unless a row says otherwise. Variable names and defaults are also in [Configuration](configuration.md).

## CORS for browser API calls

Customer shells run on hostnames you do not list in advance, and they call `/hosting/v1/*` with a Bearer JWT. A fixed `CORS_ALLOWED_ORIGINS` list does not cover those previews.

Leave `CORS_ALLOW_ALL_ORIGINS=true` and `CORS_ALLOW_CREDENTIALS=false`. Auth is the Bearer JWT, not a cookie, so the API allows every origin and refuses credentials.

Token delivery after OAuth login is not governed by CORS. The identity-service redirect allowlist is the boundary for where the browser may return. hosting-service can register preview origins on that list. See [Preview sites and public URLs](preview-and-serving.md).

To lock the API to known origins, set `CORS_ALLOW_ALL_ORIGINS=false` and list them in `CORS_ALLOWED_ORIGINS`.

Startup fails when `CORS_ALLOW_ALL_ORIGINS=true` and `CORS_ALLOW_CREDENTIALS=true`. Wildcard origins cannot carry credentials safely.

## Rate limiting

Cache-backed limits apply per authenticated user, then per client IP:

| Scope | Default | Endpoints |
| --- | --- | --- |
| `deploy` | 30 per 60s | `POST /hosting/v1/preview`, create deployment, finalize, rollback |
| `upload` | 20 per 60s | `PUT /hosting/v1/apps/{app_ref}/deployments/{id}/upload` |
| `destructive` | 10 per 60s | `DELETE /hosting/v1/apps/{app_ref}` |
| `access_request` | 10 per 300s | `POST /hosting/v1/access/request` |

Tune them with `HOSTING_RATE_LIMIT_DEPLOY`, `HOSTING_RATE_LIMIT_UPLOAD`, `HOSTING_RATE_LIMIT_DESTRUCTIVE`, and `HOSTING_RATE_LIMIT_ACCESS_REQUEST`. `HOSTING_RATE_LIMIT_ENABLED=false` turns the limits off. Leave them on in production.

The cache is Redis when `REDIS_URL` is set. When `DEBUG=false`, `REDIS_URL` is required: `manage.py check --deploy` reports `authapi.E004` and the container exits if it is missing. Docker defaults to `GUNICORN_WORKERS=2`. Without Redis, each worker would count rate limits on its own, which is why production does not start that way. `authapi.W001` is the same LocMem warning for a multi-worker process that has not reached the hard check.

## Waitlist bypass

Only an explicit truthy `HOSTING_DEBUG_OPEN` skips the company waitlist. `DEBUG=true` does not. Startup fails when `HOSTING_DEBUG_OPEN=true` and `DEBUG=false`. See [Company access](company-access.md).

## JWT verification in production

When `DEBUG=false`:

- `IDENTITY_ISSUER` and `IDENTITY_AUDIENCE` are required, and `iss` / `aud` are checked
- JWKS must be configured: fetch from `IDENTITY_JWKS_URL` or `{IDENTITY_SERVICE_URL}/.well-known/jwks.json`, or pin with `IDENTITY_JWKS_FILE` or `IDENTITY_JWKS` (pinning wins when set). Startup fails when none of those sources are set

Privileged claims are listed in [JWT and claim trust](claim-trust.md).

## HTTPS, HSTS, and cookies

When `DEBUG=false`:

- `SECURE_SSL_REDIRECT=true` redirects HTTP to HTTPS. Turn it off only behind a TLS terminator that already redirects
- `SECURE_HSTS_SECONDS=31536000` (1 year), including subdomains
- `SESSION_COOKIE_SECURE=true` and `CSRF_COOKIE_SECURE=true`

Override any of these in the environment. See [`.env.example`](../.env.example).

When a cookie is marked Secure, its name uses the `__Host-` prefix: `__Host-sessionid` and `__Host-csrftoken`. Browsers reject a `__Host-` cookie that sets a Domain attribute, so a sibling site cannot plant those names. On plain HTTP the names stay `sessionid` and `csrftoken`, because the prefix requires Secure. `CSRF_COOKIE_HTTPONLY` is on in every mode. The service does not set a cookie Domain.

Hosted app responses drop any `Set-Cookie` header that includes a Domain attribute. A host-only cookie stays on that app hostname. Put `HOSTING_APP_DOMAIN` on a different registrable domain from identity-service and Django admin. Serve apps on `shellui.app` and keep identity and admin on `shellui.com`.

Set `HOSTING_COOKIE_PARENT_HOSTS` to the identity and admin hostnames (comma-separated). `manage.py check` fails (`hosting.E001`) when `HOSTING_APP_DOMAIN` shares a cookie parent with one of them, or with the host of `IDENTITY_SERVICE_URL`, `IDENTITY_ISSUER` or `CSRF_TRUSTED_ORIGINS`. `check --deploy` fails (`hosting.E002`) when none of those names a host and `DEBUG=false`.

When `HOSTING_FRAME_ANCESTORS` is set, hosted responses send exactly that `frame-ancestors` policy, and a hosted response cannot replace it. The value is validated strictly: `'self'`, `'none'` alone, or exact `https` origins. `*`, bare schemes and wildcard hosts are refused at startup (`hosting.E003`). Unset sends no `frame-ancestors` header.

Deployment archives are untrusted. Extraction reads gzip only, through a reader with a hard cap on decompressed bytes, in tar stream mode. Every member counts toward the caps, including skipped ones, long-name headers have a size cap, and links and sparse members are never extracted. A truncated or corrupt archive, a repeated path, a file and folder with the same name, or an archive with no servable file marks the deployment failed and returns a 4xx.

## Postgres SSL

When `POSTGRES_DATABASE_URL` is set and `DEBUG=false`, connections use TLS (`ssl_require=true`). Set `POSTGRES_SSL_REQUIRE=false` only for a database without TLS on a private network, such as a Coolify internal database.

## Django admin

Django admin is cross-tenant. It uses local Django users, not the JWT company scope.

- Expose `/admin/` on an internal hostname or a VPN, not on the public apex
- Require MFA for staff at the identity provider that signs them into admin
- Set `DJANGO_ADMIN_ENABLED=false` to remove the admin routes when you do not use them
- Set `ADMIN_SSO_ONLY=true` with `ADMIN_SSO_CLIENT_ID` to refuse password sign-in on `/admin/`: only a Shellui staff account gets in, for 1 hour

## Trusted proxies and client IP

Rate limits use `REMOTE_ADDR` unless the direct peer is listed in `TRUSTED_PROXY_IPS` (comma-separated IPs or CIDR ranges). When the peer is trusted, the service walks `X-Forwarded-For` from the right, skips hops that match the list, and uses the first untrusted address. A client-supplied leftmost value is ignored when your proxy appends the real chain.

Nginx on the same host:

```bash
TRUSTED_PROXY_IPS=127.0.0.1,::1
```

A private load-balancer subnet:

```bash
TRUSTED_PROXY_IPS=10.0.0.0/8
```

For Coolify or Traefik in front of Gunicorn, list the proxy address or ingress subnet. `REMOTE_ADDR` is then the proxy, and the client IP is the rightmost untrusted hop.

With an empty list, `X-Forwarded-For` from the client is ignored and the app uses `REMOTE_ADDR`.

IPv6 rate-limit keys use the /64 prefix. Logs keep the full address.

## Access logs and error reports

Gunicorn writes an access line with the method and the path. The line omits the query string and the Referer header, so `/?setup_token=…` is not copied to stdout.

Hosted request logs store the path only. The query string is not written, so a value such as `code` or `setup_token` is not kept. Each app keeps at most `HOSTING_REQUEST_LOG_MAX_PER_APP` rows (default 5000).

When `SENTRY_DSN` is set, events omit stack locals, request bodies, and cookies. Authorization, Cookie, and Referer headers are removed. Query strings are removed from the request URL before the event is sent.

OpenTelemetry spans follow the same limit. SQL text keeps placeholders, not bound values. Authorization, cookies, and query parameters whose names look like secrets are removed before export. Span attributes carry company, user, agent, and deploy-token ids, not emails.

## Container user

The published image has no `USER` instruction. The entrypoint stays root only long enough to `chown` `/app/data`, then `exec`s itself through `setpriv --no-new-privs` so PID 1 is `appuser` and cannot gain new privileges. Gunicorn and Celery run as that user. A `USER appuser` line would skip the `chown` and break Coolify volumes that are still root-owned. Trivy `DS-0002` stays open because the image user is unset. Docker runs `/usr/local/bin/python3 -I /usr/local/libexec/shellui-healthcheck.py`. Both paths are outside `/app` and owned by root, so `appuser` cannot replace the interpreter or the script. That check passes as root and as a non-root uid.

## Email-service URLs

`EMAIL_SERVICE_URL` is checked the same way as a Shellui Actions webhook URL. A private, loopback, or link-local address is refused unless `EMAIL_SERVICE_ALLOW_PRIVATE=true`. The POST does not follow redirects. The service key is not written to the outbox or to logs.
