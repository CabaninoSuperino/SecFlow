# SecFlow

SecFlow is a multi-tenant vulnerability management platform built with Django
REST Framework, PostgreSQL, Redis, and Celery. It imports scanner reports
asynchronously, deduplicates findings, manages remediation workflows, enforces
SLA deadlines, and preserves a complete audit trail.

SecFlow is not a vulnerability scanner. It is a portfolio-ready backend and
minimal browser interface for consolidating scanner output and coordinating the
work required to validate, assign, remediate, verify, and close findings.

## Key features

- strict organization-level tenant isolation through active memberships;
- role-based access control for `OWNER`, `SECURITY_MANAGER`, `ANALYST`,
  `DEVELOPER`, and `VIEWER`;
- projects and normalized asset inventory;
- asynchronous JSON report processing with Celery;
- SHA-256 report deduplication per project;
- fingerprint-based Finding deduplication with `ScanOccurrence` history;
- controlled Finding workflow with version-based optimistic locking;
- remediation tasks and append-only Finding comments through the public API;
- SLA policies, Celery Beat checks, and in-application notifications;
- application audit events with request IDs and sensitive-field redaction;
- JWT rotation, refresh-token blacklisting, and API throttling;
- Redis-backed production cache and private scan media;
- liveness, readiness, OpenAPI, Swagger UI, and ReDoc endpoints;
- a minimal English browser UI built with Django templates, CSS, and vanilla
  JavaScript;
- development and production Docker Compose configurations.

## Screenshots

Screenshots are not committed yet, so this README intentionally contains no
broken image links. Recommended publication assets are:

- `docs/images/dashboard.png`
- `docs/images/findings.png`
- `docs/images/finding-detail.png`

## Architecture

```mermaid
flowchart LR
    Browser["Browser UI"] --> API["Django REST Framework"]
    Client["API client / Swagger"] --> API
    API --> Services["Service layer\nRBAC + transactions"]
    Services --> DB[(PostgreSQL)]
    API --> Cache[(Redis cache)]
    API --> Queue["Celery broker"]
    Queue --> Worker["Celery worker"]
    Beat["Celery Beat"] --> Queue
    Worker --> Services
    API --> Media["Private scan media"]
    Worker --> Media
    Nginx["Nginx (production)"] --> API
    Nginx --> Static["Collected static files"]
```

`Organization` is the tenant boundary. Access to projects and their assets,
scans, findings, tasks, SLA policies, notifications, and audit events is always
resolved through an active membership. Mutating service functions repeat the
permission checks and use transactions rather than relying only on HTTP
queryset filtering.

See [Architecture](docs/ARCHITECTURE.md) for the component, data, and sequence
diagrams.

## Technology

- Python 3.13
- Django 5.2 and Django REST Framework
- PostgreSQL 17
- Redis 7
- Celery and django-celery-beat
- SimpleJWT, django-filter, and drf-spectacular
- pytest, coverage, Ruff, and Bandit
- Docker Compose
- Gunicorn and Nginx for the production stack
- GitHub Actions and GitHub Container Registry

## Quick local start

Clone the repository and enter its directory:

```powershell
$RepositoryUrl = Read-Host "GitHub repository URL"
git clone $RepositoryUrl SecFlow
Set-Location SecFlow
```

Create the untracked local environment file:

```powershell
Copy-Item .env.example .env
```

On a POSIX shell, use `cp .env.example .env` instead. Edit `.env` before
starting the containers. At minimum, replace the local
`DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, and `DEMO_PASSWORD` placeholders.
Do not commit `.env`.

Build and start the development stack:

```powershell
docker compose build
docker compose up -d
```

The development Compose file does not run migrations, static collection, or
periodic-task setup automatically. Run the required one-off commands:

```powershell
docker compose exec web python manage.py migrate
docker compose exec web python manage.py ensure_periodic_tasks
docker compose exec web python manage.py seed_demo_data
```

Verify service and dependency health:

```powershell
docker compose ps
docker compose exec web python manage.py check
```

Stop the local stack without deleting its data:

```powershell
docker compose down
```

Do not use `docker compose down -v` as a normal stop command. It deletes the
local PostgreSQL, Redis, and private-media volumes.

## Demo data and login

`seed_demo_data` creates a deterministic demo organization, project, five
membership roles, assets, findings in different states, one remediation task,
SLA policies, and notifications. The command is idempotent and can be run
again to restore the deterministic demo users:

```powershell
docker compose exec web python manage.py seed_demo_data
```

Demo browser credentials:

- username: `demo-owner`
- password: the `DEMO_PASSWORD` value from the local `.env`

Never put the password in source code, documentation, command output, or Git.
Use a unique value and do not reuse the local demo password in any other
environment.

Open <http://localhost:8000/app/login/> to sign in. The dashboard is available
at <http://localhost:8000/app/>.

The repository also includes API demo helpers. Load the same local
`DEMO_PASSWORD` into the calling shell without echoing it, then run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/demo.ps1 `
  -Username demo-owner
```

For Bash, run `./scripts/demo.sh`. Both scripts read `DEMO_PASSWORD` from the
environment, keep JWTs in memory, and do not print them. See the full
[demo walkthrough](docs/DEMO.md).

## Scan reports

The current importer accepts the SecFlow demonstration JSON format. A complete
valid example is available at
[`examples/secflow-demo-scan.json`](examples/secflow-demo-scan.json). Its
top-level structure is:

```json
{
  "scanner": "scanner-name",
  "asset": {
    "name": "Asset name",
    "asset_type": "IP_ADDRESS",
    "identifier": "192.0.2.10",
    "criticality": "HIGH",
    "internet_exposed": true
  },
  "findings": [
    {
      "external_id": "SCANNER-001",
      "title": "Example finding",
      "severity": "HIGH",
      "protocol": "tcp",
      "port": 443,
      "endpoint": "https://192.0.2.10"
    }
  ]
}
```

Deduplication happens at two different levels:

1. The uploaded file is hashed with SHA-256. Uploading the exact same report
   again to the same project is rejected as a duplicate Scan.
2. A changed report receives a new Scan, but each imported Finding is matched
   by a normalized fingerprint derived from project, asset, scanner identity,
   external ID or title, protocol, port, and endpoint.

A fingerprint match updates the existing Finding, increments its detection
history, and creates a new `ScanOccurrence` instead of creating another copy.
A rediscovered `CLOSED` Finding is moved to `REOPENED` by the current scan
processing logic.

## Finding workflow

The primary remediation path is:

```text
NEW
  → CONFIRMED
  → ASSIGNED
  → IN_PROGRESS
  → FIXED
  → VERIFICATION
  → CLOSED
```

Alternative states:

- `FALSE_POSITIVE` records that the scanner result is not a valid issue and
  requires a resolution reason.
- `ACCEPTED_RISK` records a time-bounded risk acceptance with a reason and
  future expiration date.
- `REOPENED` returns a previously closed, fixed, or verification-stage Finding
  to active remediation.

Mutating requests include the current Finding `version`. A stale version
returns HTTP `409 Conflict` instead of overwriting another update. The backend
calculates available transitions from the current state, active membership,
role, assignment, and assignee; the browser UI does not maintain a second
workflow table.

## Roles and permissions

| Role | Tenant data | Projects | Assets | Scan upload | Finding workflow | Memberships / SLA |
|---|---|---|---|---|---|---|
| `OWNER` | Read | Manage | Manage | Yes | Full management | Manage |
| `SECURITY_MANAGER` | Read | Manage | Manage | Yes | Full management | SLA management; no membership administration |
| `ANALYST` | Read | Read | Create and update | Yes | Analytical transitions and comments | No |
| `DEVELOPER` | Read | Read | Read | No | Assigned transitions, tasks, and comments | No |
| `VIEWER` | Read | Read | Read | No | Read only | No |

The last active `OWNER` cannot be removed or demoted. Service-layer checks and
tests are the source of truth for exact permissions.

## Browser and API URLs

The development server exposes the following real routes:

| Purpose | URL |
|---|---|
| Browser login | <http://localhost:8000/app/login/> |
| Browser dashboard | <http://localhost:8000/app/> |
| JWT token endpoint | <http://localhost:8000/api/auth/token/> |
| Swagger UI | <http://localhost:8000/api/docs/> |
| OpenAPI schema | <http://localhost:8000/api/schema/> |
| ReDoc | <http://localhost:8000/api/redoc/> |
| Django admin | <http://localhost:8000/admin/> |
| Backward-compatible readiness | <http://localhost:8000/api/health/> |
| Liveness | <http://localhost:8000/api/health/live/> |
| Readiness | <http://localhost:8000/api/health/ready/> |

There is no standalone API root view at `/api/`. Tenant API resources begin
under `/api/organizations/`, and notifications begin under
`/api/notifications/`. API documentation routes are enabled only when
`DJANGO_ENABLE_API_DOCS=True`; they are disabled by default in production.
The Django admin requires a staff account.

## Minimal browser frontend

The browser frontend uses Django templates, ordinary CSS, and vanilla
JavaScript. It is not a separate SPA framework application. It consumes the
same backend API and permissions as other clients.

Access and refresh JWTs are stored only in the current tab's `sessionStorage`.
The client attempts one access-token refresh after HTTP 401 and clears its
session on refresh failure or logout. Finding Detail reloads the Finding,
comments, and remediation tasks after mutations and refreshes stale data after
HTTP 409 without retrying the failed action.

See [Frontend notes](docs/FRONTEND.md) for implementation details and security
trade-offs.

## Tests and quality checks

The full suite currently passes with **219 tests** and **88.65% coverage**.
Coverage reporting and the 80% threshold are configured in the repository, so
the regular pytest command is also the coverage run:

```powershell
docker compose exec web pytest
```

Run the remaining checks with:

```powershell
docker compose exec web python -m ruff check .
docker compose exec web python manage.py check
docker compose exec web python manage.py makemigrations --check --dry-run
docker compose exec web python manage.py spectacular `
  --file /tmp/secflow-schema.yml --validate
docker compose exec web python manage.py collectstatic --noinput
git diff --check
```

CI runs PostgreSQL and Redis services, applies migrations, checks migration
drift, runs pytest with coverage, Ruff, Django checks, whitespace checks, and
OpenAPI validation.

## Production deployment

The production stack in `compose.prod.yaml` contains:

- Nginx bound to `127.0.0.1:8080`;
- Gunicorn web workers;
- PostgreSQL;
- Redis for Celery and the shared Django cache;
- Celery worker and Celery Beat;
- separate static and private scan-media volumes;
- container health checks.

Create an untracked production environment file and replace every placeholder:

```bash
cp .env.production.example .env.production
chmod 600 .env.production
```

Validate and build the configuration:

```bash
docker compose -f compose.prod.yaml --env-file .env.production config
docker compose -f compose.prod.yaml --env-file .env.production build --pull
```

Production containers do not run release operations automatically. Execute
them once before starting or updating services:

```bash
docker compose -f compose.prod.yaml --env-file .env.production run --rm web python manage.py migrate
docker compose -f compose.prod.yaml --env-file .env.production run --rm web python manage.py collectstatic --noinput
docker compose -f compose.prod.yaml --env-file .env.production run --rm web python manage.py ensure_periodic_tasks
docker compose -f compose.prod.yaml --env-file .env.production up -d
```

Before any non-local use:

- generate strong, unique Django, database, and demo secrets;
- set real `DJANGO_ALLOWED_HOSTS` and HTTPS CSRF trusted origins;
- configure a trusted external HTTPS terminator;
- enable secure cookies, SSL redirect, HSTS, and proxy SSL handling only after
  validating the proxy topology;
- keep `.env.production` out of Git and restrict host access;
- configure tested PostgreSQL and private-media backups.

The Compose setup is a provider-neutral production simulation, not a managed
cloud deployment. It does not include Terraform, Kubernetes, TLS termination,
or a hosting workflow. Tagged and manually dispatched GitHub Actions builds
can publish `Dockerfile.prod` images to GHCR, but they do not deploy them.

See the [production deployment guide](docs/DEPLOYMENT.md) and
[release checklist](docs/RELEASE_CHECKLIST.md).

## Security notes

- tenant isolation is enforced in HTTP querysets and service-layer checks;
- PostgreSQL constraints, transactions, and `select_for_update` protect data
  invariants;
- JWT refresh tokens rotate and are blacklisted after rotation;
- API throttles cover registration, token issuance, and password changes;
- application audit events capture security-relevant changes;
- log filters redact sensitive keys and preserve request IDs;
- development and production application containers run as non-root users;
- uploaded reports remain private media and are not served by Nginx;
- production requires a shared Redis cache;
- optimistic locking prevents silent concurrent Finding overwrites.

These controls do not imply formal certification, a completed penetration test,
or absolute security. Review [SECURITY.md](SECURITY.md) before reporting a
vulnerability.

## Current limitations

- SecFlow does not scan networks, hosts, or applications by itself.
- The importer supports the SecFlow demonstration JSON format, not production
  Nessus, OpenVAS, Nuclei, or Burp parsers.
- There is no external CVE, CWE, CVSS, or threat-intelligence enrichment.
- The browser frontend is deliberately minimal and has no SPA router, offline
  mode, pagination, or production-grade browser automation suite.
- Notifications are internal only; there is no email or SMS delivery.
- The audit log is application-level append-only behavior, not a
  cryptographically immutable ledger.
- The project is a portfolio/demo-ready implementation, not a turnkey SaaS
  product. Public operation requires environment-specific deployment work and
  an independent security review.

## Possible future directions

The following items are potential extensions, not implemented features:

- Nuclei report parsing;
- Nessus and OpenVAS imports;
- CVE, CWE, and CVSS enrichment;
- scan-to-scan diff views;
- contextual risk scoring;
- report generation;
- external ticketing, webhook, and messaging integrations.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Demo walkthrough](docs/DEMO.md)
- [Frontend notes](docs/FRONTEND.md)
- [Production deployment](docs/DEPLOYMENT.md)
- [Portfolio notes](docs/PORTFOLIO.md)
- [Release checklist](docs/RELEASE_CHECKLIST.md)
- [Security policy](SECURITY.md)
