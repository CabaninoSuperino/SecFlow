# Архитектура SecFlow

Документ описывает текущий backend MVP. Он не предполагает наличие frontend,
готовых интеграций со сканерами или автоматического production deployment.

## Django-приложения

| Приложение | Ответственность |
|---|---|
| `core` | health API, Celery smoke task, demo management command |
| `users` | кастомный User, JWT endpoints, профиль и password change |
| `organizations` | Organization, Membership, tenant access и RBAC |
| `projects` | проекты внутри организации |
| `assets` | нормализация и управление активами проекта |
| `scans` | upload, private file storage, parser и Celery processing |
| `findings` | Finding, fingerprint, ScanOccurrence и remediation workflow |
| `auditlog` | request context и прикладной append-only AuditEvent |
| `notifications` | SLA policy, внутренние Notification и periodic processing |

## Компоненты

```mermaid
flowchart TB
    Client["API client"] --> URL["Django URL routing"]
    URL --> DRF["DRF views and serializers"]
    DRF --> Access["Tenant-scoped querysets"]
    DRF --> Services["Service layer"]
    Services --> RBAC["Membership / RBAC checks"]
    Services --> Tx["Transactions and row locks"]
    Tx --> PG[(PostgreSQL)]
    DRF --> AuditContext["Request context middleware"]
    Services --> Audit["AuditEvent writer"]
    Audit --> PG
    DRF --> Queue["Celery broker"]
    Queue --> Redis[(Redis)]
    Worker["Celery worker"] --> Queue
    Worker --> Services
    Beat["Celery Beat"] --> Queue
    DRF --> Media["Private scan media"]
    Worker --> Media
```

## Домен и tenant isolation

`Organization` является tenant boundary. `Membership` связывает User с одной
организацией и ролью; один пользователь может состоять в нескольких tenants.
HTTP queryset требует активный membership и совпадение вложенных UUID, например
Project должен одновременно принадлежать `organization_id` из URL. Изменяющие
сервисы повторно загружают membership и проверяют роль внутри транзакции.

Основная цепочка владения данными:

`Organization → Project → Asset → Finding`

Scan принадлежит Project, а ScanOccurrence связывает конкретный Scan с Finding и
хранит факт обнаружения. SLA policy, AuditEvent и Notification также привязаны к
Organization.

### Упрощённая ER-диаграмма

```mermaid
erDiagram
    USER ||--o{ MEMBERSHIP : has
    ORGANIZATION ||--o{ MEMBERSHIP : contains
    USER ||--o{ ORGANIZATION : creates
    ORGANIZATION ||--o{ PROJECT : owns
    PROJECT ||--o{ ASSET : contains
    PROJECT ||--o{ SCAN : receives
    PROJECT ||--o{ FINDING : tracks
    ASSET ||--o{ FINDING : affected_by
    SCAN ||--o{ SCAN_OCCURRENCE : produces
    FINDING ||--o{ SCAN_OCCURRENCE : observed_as
    FINDING ||--o{ REMEDIATION_TASK : has
    FINDING ||--o{ FINDING_COMMENT : has
    ORGANIZATION ||--o{ SLA_POLICY : configures
    ORGANIZATION ||--o{ AUDIT_EVENT : records
    ORGANIZATION ||--o{ NOTIFICATION : emits
```

PostgreSQL constraints закрепляют уникальность membership пользователя в tenant,
slug организации, asset identity внутри проекта, scan file hash внутри проекта,
Finding fingerprint и ScanOccurrence. Индексы поддерживают tenant/status/date
выборки. Constraints дополняют, а не заменяют service-layer проверки.

## HTTP/API слой

DRF использует JWT authentication и `IsAuthenticated` по умолчанию. Анонимными
остаются login/register и health endpoints. URL вложенных ресурсов содержит
`organization_id` и `project_id`, что делает tenant context явным. Serializer
принимает только разрешённые клиентские поля; server-owned связи, статусы,
fingerprints и audit metadata защищены от mass assignment.

OpenAPI создаётся drf-spectacular. Schema, Swagger и ReDoc подключаются только
при `DJANGO_ENABLE_API_DOCS=True`.

## Service layer

Бизнес-инварианты находятся в функциях `services.py`, а views отвечают за HTTP.
Сервисы:

- проверяют активный membership и роль;
- используют `transaction.atomic` для связанных изменений;
- применяют `select_for_update` к конкурентно изменяемым строкам;
- преобразуют IntegrityError в доменные ошибки;
- пишут AuditEvent после успешного изменения;
- не доверяют tenant или actor из request payload.

`select_for_update` нужен, например, при проверке последнего OWNER, assignment и
Finding workflow: две параллельные транзакции не должны одновременно подтвердить
один и тот же устаревший инвариант.

## Redis и фоновые задачи

Redis используется как Celery broker, result backend и общий Django cache в
production. Общий cache делает DRF throttling согласованным между Gunicorn
workers. Celery worker обрабатывает Scan вне HTTP request. Celery Beat с
`DatabaseScheduler` запускает проверку SLA и истечения accepted risk; расписание
создаётся идемпотентной командой `ensure_periodic_tasks`.

### Последовательность обработки Scan

```mermaid
sequenceDiagram
    actor Client
    participant API as DRF API
    participant DB as PostgreSQL
    participant Media as Private media
    participant Redis
    participant Worker as Celery worker

    Client->>API: POST multipart JSON
    API->>API: Validate role, size, MIME, extension, SHA-256
    API->>Media: Store randomized file name
    API->>DB: Create Scan and mark QUEUED
    API-->>Client: 202 + Scan ID
    API->>Redis: Enqueue process_scan after commit
    Redis-->>Worker: Deliver task
    Worker->>Media: Read JSON
    Worker->>DB: Resolve or create Asset
    loop Each finding entry
        Worker->>Worker: Parse and build fingerprint
        Worker->>DB: Create/update Finding and ScanOccurrence
    end
    Worker->>DB: Save counters and terminal status
```

Fingerprint строится из project, asset, scanner, external ID либо title,
protocol, port и endpoint. Изменяемые description/recommendation/evidence не
входят в identity. `ScanOccurrence` сохраняет каждое уникальное наблюдение и
позволяет отделить текущий Finding от истории его обнаружений. Повторный запуск
Celery task не создаёт повторную occurrence для уже обработанного Scan.

## Finding workflow

```mermaid
stateDiagram-v2
    [*] --> NEW
    NEW --> CONFIRMED
    NEW --> FALSE_POSITIVE
    NEW --> ACCEPTED_RISK
    CONFIRMED --> ASSIGNED
    CONFIRMED --> FALSE_POSITIVE
    CONFIRMED --> ACCEPTED_RISK
    ASSIGNED --> IN_PROGRESS
    ASSIGNED --> ACCEPTED_RISK
    IN_PROGRESS --> FIXED
    FIXED --> VERIFICATION
    VERIFICATION --> CLOSED
    CLOSED --> REOPENED
    FIXED --> REOPENED
    VERIFICATION --> REOPENED
    REOPENED --> ASSIGNED
    REOPENED --> IN_PROGRESS
```

Клиент передаёт ожидаемую `version`. Сервис блокирует строку Finding и сравнивает
версию; при конфликте возвращается HTTP 409. Это optimistic locking поверх
транзакционного row lock: пользователь получает явный конфликт вместо silent
lost update.

## AuditLog и уведомления

Request middleware формирует request ID и фиксирует actor/IP context. Сервисы
создают AuditEvent с old/new values и metadata; чувствительные ключи редактируются.
Модель запрещает update/delete через обычный ORM API, однако это прикладная, а не
криптографическая неизменяемость и не защита от администратора базы данных.

SLA deadline рассчитывается при переходе в подтверждённое/назначенное состояние.
Periodic task находит приближающиеся и просроченные сроки и создаёт внутренние
Notification с deduplication key. Доставка email, SMS или webhooks не реализована.

## Production deployment

```mermaid
flowchart LR
    User["Local browser / external TLS proxy"] -->|"127.0.0.1:8080 HTTP"| Nginx
    Nginx -->|"API and Admin"| Gunicorn["Gunicorn / Django web"]
    Nginx --> Static["static_files volume"]
    Gunicorn --> PostgreSQL[(PostgreSQL)]
    Gunicorn --> Redis[(Redis)]
    Gunicorn --> ScanMedia["private scan_media"]
    Celery["Celery worker"] --> Redis
    Celery --> PostgreSQL
    Celery --> ScanMedia
    Beat["Celery Beat"] --> Redis
```

Production image работает от non-root пользователя. Nginx публикует только
loopback-порт, проксирует web и раздаёт `collectstatic`; volume `scan_media` к
нему не подключается. Liveness проверяет Django process, readiness — PostgreSQL
и Redis. Миграции, `collectstatic` и periodic task выполняются отдельными
release-командами, а не при старте каждой web replica.
