# SecFlow

> Место для badges после публикации репозитория: CI, coverage и container image.
> Здесь намеренно нет ссылок с выдуманными GitHub owner/repository.

SecFlow — backend MVP для централизованной загрузки результатов проверок
безопасности и управления жизненным циклом уязвимостей. Проект решает проблему
разрозненных scan-отчётов: связывает наблюдения с tenant, проектом и активом,
дедуплицирует Finding и сохраняет историю повторных обнаружений.

SecFlow предназначен для демонстрации архитектуры multi-tenant security workflow,
RBAC, асинхронного импорта и эксплуатационной подготовки Django API. Это не
сертифицированный продукт и не заявляет соответствие отраслевым стандартам.

## Основные возможности

- организации и memberships с tenant-scoped доступом;
- проекты, активы, Scan, Finding и ScanOccurrence;
- асинхронный импорт собственного JSON-формата через Celery;
- fingerprint-дедупликация и безопасная повторная обработка задач;
- контролируемый Finding workflow с optimistic locking;
- assignment, RemediationTask и неизменяемые комментарии;
- SLA-политики, Celery Beat и внутренние уведомления;
- прикладной AuditLog с request ID и redaction чувствительных полей;
- JWT rotation и blacklist refresh-токенов;
- OpenAPI, Swagger UI, health endpoints и production simulation.

## Технологический стек

- Python 3.13, Django 5.2, Django REST Framework;
- PostgreSQL 17;
- Redis 7, Celery, django-celery-beat;
- SimpleJWT, django-filter, drf-spectacular;
- pytest, coverage, Ruff и Bandit;
- Docker Compose, Gunicorn, Nginx и GitHub Actions.

## Архитектура

```mermaid
flowchart LR
    Client["API client / Swagger"] --> API["DRF API"]
    API --> Services["Service layer\nRBAC + transactions"]
    Services --> DB[(PostgreSQL)]
    API --> Redis[(Redis)]
    API --> Queue["Celery queue"]
    Queue --> Worker["Celery worker"]
    Worker --> Services
    Beat["Celery Beat"] --> Queue
    API --> Media["Private scan media"]
    Worker --> Media
```

Подробные компоненты, сущности, последовательности и production deployment
описаны в [архитектурной документации](docs/ARCHITECTURE.md).

## Multi-tenancy

`Organization` — граница tenant. Пользователь получает доступ через активный
`Membership`; Project и все вложенные Asset, Scan, Finding, SLA policy и
AuditEvent выбираются только внутри организации из URL и активного membership.
Сервисный слой повторно проверяет роль при изменениях, а не полагается только на
фильтрацию queryset.

### Краткая матрица RBAC

| Роль | Просмотр tenant-данных | Project и Asset | Scan upload | Finding workflow | Memberships / SLA |
|---|---:|---|---:|---|---|
| OWNER | Да | Управление | Да | Полное управление | Управление |
| SECURITY_MANAGER | Да | Управление | Да | Полное управление | SLA; без управления owners |
| ANALYST | Да | Создание/изменение Asset | Да | Аналитические переходы и комментарии | Нет |
| DEVELOPER | Да | Только чтение | Нет | Назначенные remediation-переходы и комментарии | Нет |
| VIEWER | Да | Только чтение | Нет | Только чтение | Нет |

Точные разрешения и допустимые переходы зафиксированы в service layer и тестах.
Последнего активного `OWNER` нельзя удалить или понизить в роли.

## Scan import pipeline

```mermaid
flowchart LR
    Upload["POST multipart JSON"] --> Validate["Size, extension, MIME, SHA-256"]
    Validate --> Store["Private media + Scan QUEUED"]
    Store --> Celery["Celery process_scan"]
    Celery --> Parse["Parse asset and findings"]
    Parse --> Fingerprint["Build fingerprint"]
    Fingerprint --> Upsert["Create / update / ignore Finding"]
    Upsert --> Occurrence["Create ScanOccurrence"]
    Occurrence --> Result["COMPLETED / PARTIALLY_COMPLETED / FAILED"]
```

Поддерживается только собственный JSON-формат SecFlow. Готовые парсеры реальных
отчётов Nessus, OpenVAS или Burp в MVP отсутствуют. Валидный пример находится в
[`examples/secflow-demo-scan.json`](examples/secflow-demo-scan.json).

## Finding workflow

Основной путь: `NEW → CONFIRMED → ASSIGNED → IN_PROGRESS → FIXED → VERIFICATION
→ CLOSED`. Также поддерживаются `FALSE_POSITIVE`, `ACCEPTED_RISK` и повторное
открытие. Изменяющие запросы передают текущую `version`; устаревшая версия
возвращает conflict вместо перезаписи параллельного изменения.

## Безопасность

- tenant isolation применяется в HTTP и service layers;
- транзакции, `select_for_update` и PostgreSQL constraints защищают инварианты;
- исходные Scan JSON хранятся как private media и не раздаются Nginx;
- access JWT короткоживущие, refresh JWT ротируются и помещаются в blacklist;
- production запрещает `DEBUG`, небезопасный secret, wildcard hosts и LocMem cache;
- логирование и AuditLog редактируют чувствительные поля;
- liveness отделён от readiness PostgreSQL/Redis.

AuditLog защищён прикладными запретами update/delete, но не является
криптографически неизменяемым журналом. Порядок сообщения об уязвимостях описан в
[`SECURITY.md`](SECURITY.md).

## Быстрый запуск через Docker

Создайте локальный `.env` из `.env.example`, замените placeholder-пароли и затем:

```powershell
docker compose build
docker compose up -d
docker compose exec web python manage.py migrate
docker compose exec web python manage.py ensure_periodic_tasks
```

Проверка состояния:

```powershell
docker compose ps
docker compose exec web python manage.py check
```

Остановка без удаления данных:

```powershell
docker compose down
```

> `docker compose down -v` удаляет локальные PostgreSQL, Redis и media volumes.

## Demo data

Задайте `DEMO_PASSWORD` в локальном `.env`, затем выполните команду дважды —
результат должен остаться идемпотентным:

```powershell
docker compose exec web python manage.py seed_demo_data
docker compose exec web python manage.py seed_demo_data
```

Создаются роли `demo-owner`, `demo-security-manager`, `demo-analyst`,
`demo-developer` и `demo-viewer`. Пароль не хранится в документации и берётся
только из `DEMO_PASSWORD`. Полный ручной сценарий приведён в
[`docs/DEMO.md`](docs/DEMO.md).

Для автоматизированного read/upload flow на Windows:

```powershell
$env:DEMO_PASSWORD = Read-Host "Demo password"
powershell -ExecutionPolicy Bypass -File scripts/demo.ps1 `
  -Username demo-owner -Password $env:DEMO_PASSWORD
```

Скрипт не выводит JWT и не сохраняет его на диск.

## Swagger и API schema

В development при `DJANGO_ENABLE_API_DOCS=True` доступны:

- Swagger UI: <http://localhost:8000/api/docs/>;
- OpenAPI schema: <http://localhost:8000/api/schema/>;
- ReDoc: <http://localhost:8000/api/redoc/>.

В production документация по умолчанию отключена.

## Minimal demo UI

После запуска development Compose откройте <http://localhost:8000/app/login/>.
Интерфейс построен на Django templates, обычном CSS и vanilla JavaScript; он
использует существующий JWT API и не заменяет backend RBAC/service layer.

Access и refresh JWT хранятся только в `sessionStorage` текущей вкладки. Это
осознанный компромисс для локальной portfolio-демонстрации, а не окончательная
архитектура production frontend. Подробности и ограничения описаны в
[`docs/FRONTEND.md`](docs/FRONTEND.md).

## Тесты и coverage

До portfolio-этапа проект содержал 190 тестов с coverage около 88,5%. Полная
проверка:

```powershell
docker compose exec web pytest
docker compose exec web python -m ruff check .
docker compose exec web python manage.py makemigrations --check --dry-run
docker compose exec web python manage.py spectacular --file /tmp/secflow-schema.yml --validate
```

Порог coverage зафиксирован на 80%. CI также проверяет Django, migration drift,
whitespace и OpenAPI.

## Production simulation

Production Compose предназначен для локальной проверки архитектуры, а не для
автоматического deployment:

```powershell
docker compose -f compose.prod.yaml --env-file .env.production.example config
docker compose -f compose.prod.yaml --env-file .env.production.example build
docker compose -f compose.prod.yaml --env-file .env.production.example up -d
```

Nginx публикуется только на `127.0.0.1:8080`; web запускается через Gunicorn и не
публикует порт напрямую. Настоящий HTTPS должен завершаться на доверенном внешнем
reverse proxy. См. [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) и
[`docs/RELEASE_CHECKLIST.md`](docs/RELEASE_CHECKLIST.md).

## Документация

- [Архитектура](docs/ARCHITECTURE.md)
- [Демонстрационный сценарий](docs/DEMO.md)
- [Minimal demo UI](docs/FRONTEND.md)
- [Production deployment guide](docs/DEPLOYMENT.md)
- [Portfolio notes](docs/PORTFOLIO.md)
- [Release checklist](docs/RELEASE_CHECKLIST.md)
- [Security policy](SECURITY.md)

## Ограничения MVP

- нет frontend, OAuth, password recovery и email verification;
- импортируется только собственный SecFlow JSON;
- нет реальных scanner integrations, webhooks, API keys и платежей;
- уведомления внутренние, без email/SMS delivery;
- AuditLog не является криптографически неизменяемым;
- DRF throttling дополняет, но не заменяет perimeter rate limiting;
- production Compose не включает TLS и не выполняет deployment;
- проект не заявляет сертификацию или соответствие SOC 2, ISO 27001, PCI DSS.

Лицензия намеренно не выбрана: решение должен принять владелец проекта перед
публичной публикацией.
