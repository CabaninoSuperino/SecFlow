# SecFlow production deployment guide

This document describes a provider-neutral Docker Compose deployment workflow.
It does not perform deployment and intentionally contains no real domains,
credentials, or secrets.

## Host requirements

- a supported Linux host with Docker Engine and the Docker Compose plugin;
- enough persistent disk space for PostgreSQL and uploaded scan JSON files;
- an external TLS-terminating load balancer or reverse proxy for public use;
- a backup destination outside the Docker host;
- restricted access to the host and to `.env.production`.

The bundled Nginx listener binds only to `127.0.0.1:8080` and uses plain HTTP.
Public HTTPS must terminate outside this Compose stack.

## Production environment

Create a local, untracked environment file:

```bash
cp .env.production.example .env.production
chmod 600 .env.production
```

Replace every placeholder. Generate a Django secret without printing any other
configuration:

```bash
python -c 'from secrets import token_urlsafe; print(token_urlsafe(64))'
```

Set explicit `DJANGO_ALLOWED_HOSTS` and HTTPS URLs in
`DJANGO_CSRF_TRUSTED_ORIGINS`. Wildcard hosts are rejected. For a real HTTPS
deployment, enable secure cookies and SSL redirect only after the external
proxy is configured correctly. Enable `DJANGO_USE_PROXY_SSL_HEADER=True` only
when the immediate trusted proxy controls `X-Forwarded-Proto`.

Use an independent Redis database for `REDIS_CACHE_URL`; the example uses DB 2,
while Celery broker and result data use DB 0 and DB 1. Never commit
`.env.production`.

## Validate and build

```bash
docker compose -f compose.prod.yaml --env-file .env.production config
docker compose -f compose.prod.yaml --env-file .env.production build --pull
```

The production image runs as a non-root user and starts Gunicorn. It does not
run migrations or collect static files automatically.

## Release commands

Run schema changes once, outside all web replicas:

```bash
docker compose -f compose.prod.yaml --env-file .env.production run --rm web python manage.py migrate
docker compose -f compose.prod.yaml --env-file .env.production run --rm web python manage.py collectstatic --noinput
docker compose -f compose.prod.yaml --env-file .env.production run --rm web python manage.py ensure_periodic_tasks
```

For an explicitly approved public portfolio demo only:

```bash
docker compose -f compose.prod.yaml --env-file .env.production run --rm web python manage.py seed_demo_data --force
```

Start or update services after the one-off release commands:

```bash
docker compose -f compose.prod.yaml --env-file .env.production up -d
docker compose -f compose.prod.yaml --env-file .env.production ps
```

Do not put `migrate` into the web container startup command: concurrent replicas
must not race while applying schema changes.

## Health and API documentation

- `/api/health/live/` checks only the Django process;
- `/api/health/ready/` checks PostgreSQL and Redis;
- `/api/health/` remains a backward-compatible readiness endpoint.

API schema, Swagger UI and ReDoc exist only when
`DJANGO_ENABLE_API_DOCS=True`. Keep documentation disabled unless it is intended
to be public.

## Static and private media

Run `collectstatic` after each image update that changes static assets. Nginx
serves only the `static_files` volume under `/static/`. Uploaded scan JSON files
stay in the shared `scan_media` volume used by web and Celery. Nginx neither
mounts nor serves this volume; `/media/` returns 404.

## Logs

```bash
docker compose -f compose.prod.yaml --env-file .env.production logs -f nginx web
docker compose -f compose.prod.yaml --env-file .env.production logs -f celery celery-beat
```

Application logs go to stdout with timestamp, level, logger, request ID and
message. Gunicorn access logs use stdout and error logs use stderr. Sensitive
fields are redacted by the Django logging filter. Do not put tokens or secrets
in URLs because reverse-proxy access logs include request paths.

## Updating a version

```bash
git pull --ff-only
docker compose -f compose.prod.yaml --env-file .env.production build --pull
docker compose -f compose.prod.yaml --env-file .env.production run --rm web python manage.py migrate
docker compose -f compose.prod.yaml --env-file .env.production run --rm web python manage.py collectstatic --noinput
docker compose -f compose.prod.yaml --env-file .env.production run --rm web python manage.py ensure_periodic_tasks
docker compose -f compose.prod.yaml --env-file .env.production up -d --remove-orphans
```

Review release notes and database compatibility before updating PostgreSQL,
Redis, Django, or Celery image versions.

## Backups

PostgreSQL logical backup:

```bash
docker compose -f compose.prod.yaml --env-file .env.production exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > secflow.sql
```

Restore only into an intentionally selected empty or recovery database:

```bash
cat secflow.sql | docker compose -f compose.prod.yaml --env-file .env.production exec -T db sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB"'
```

Back up private scan media:

```bash
docker compose -f compose.prod.yaml --env-file .env.production run --rm -T web tar -C /app/media -czf - . > scan_media.tar.gz
```

Test database and media restores regularly. Store backups encrypted outside the
Docker host and apply a retention policy.

## Secret rotation

Rotate database credentials, Django `SECRET_KEY`, `DEMO_PASSWORD` and any
infrastructure credentials through the host secret-management process. A
`SECRET_KEY` rotation invalidates signed Django data and JWT signatures; plan a
user reauthentication window. Restart affected services after rotation without
printing secret values to logs.

## Stop services

```bash
docker compose -f compose.prod.yaml --env-file .env.production down
```

Never use `down -v` during a normal release or shutdown. It deletes named
volumes, including persistent PostgreSQL data and scan media. Persistent storage
and independently tested backups are mandatory for both.
