# Minimal browser frontend

SecFlow includes a small English browser interface built with Django templates,
ordinary CSS, and vanilla JavaScript. It is intended for local API
demonstrations without manually copying UUIDs into Swagger. It adds no separate
frontend build pipeline or SPA framework.

## Pages

- `/app/login/` renders the JWT login form.
- `/app/` renders the dashboard shell with Organization and Project selectors.
- `/api/*` is the existing DRF API and remains the source of data, permissions,
  validation, and workflow rules.

The HTML views are public, but dashboard JavaScript requires JWT credentials
and redirects unauthenticated tabs to the login page. The frontend does not use
Django session authentication.

## JWT storage

Access and refresh JWTs are stored only in the current browser tab's
`sessionStorage`. The access token is sent in the `Authorization: Bearer`
header for same-origin API requests.

After HTTP 401, the client makes one request to `/api/auth/token/refresh/`,
stores the new access token and rotated refresh token when present, and retries
the original request once. A failed refresh clears storage and returns the tab
to the login page.

Logout calls `/api/auth/logout/` with the refresh token and clears
`sessionStorage` regardless of the response. Tokens are not placed in URLs,
the DOM, cookies, console output, or project files.

`sessionStorage` reduces demo-token persistence compared with `localStorage`,
but JavaScript can still access it. This is a local portfolio-demo trade-off,
not a final public-product authentication architecture. A public deployment
requires a threat model, CSP, XSS review, and a deliberate browser
authentication strategy.

## Safe rendering

- API values are assigned through `textContent`.
- The frontend does not use `innerHTML`, `eval`, external CDNs, or third-party
  JavaScript libraries.
- It does not construct public media URLs or expose `source_file`.
- Backend permissions, tenant isolation, optimistic locking, and workflow
  validation remain the source of truth.
- HTTP 400, 401, 403, 404, and 409 responses are converted into user-facing
  messages.

## Available functions

- Organization and Project selectors without manual UUID entry;
- dashboard summary cards;
- Asset creation and inventory tables;
- JSON Scan upload and status polling;
- Finding filters and Finding Detail;
- transitions, assignment, deadlines, comments, and remediation tasks;
- Notification read actions;
- AuditEvent and read-only SLA policy views;
- responsive layout without external images or fonts.

## Finding Detail synchronization

The detail API returns `available_transitions`, calculated by the backend state
machine from the Finding status, active membership, role, and assignment. The
JavaScript maps enum values to English display labels but does not contain its
own allowed-transition table.

After every mutation, the Finding, comments, and remediation tasks are loaded
again. HTTP 409 does not retry the action: the panel reloads the latest state
and displays a conflict message. Closing the panel and opening another Finding
resets action forms and conditional fields.

## Deliberate limitations

The UI has no SPA router, offline mode, pagination, formal accessibility audit,
i18n framework, or production-grade browser test suite. It is a focused
interface for demonstrating the existing SecFlow backend.
