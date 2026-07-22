# SecFlow

SecFlow — backend MVP для загрузки результатов сканирования безопасности,
ведения findings, remediation workflow, SLA и внутреннего аудита в
multi-tenant организациях.

## Архитектура и возможности

Основные уровни приложения:

- REST API на Django REST Framework с JWT-аутентификацией;
- сервисный слой с RBAC и транзакционными бизнес-инвариантами;
- PostgreSQL для основных данных и append-only AuditLog;
- Redis как брокер Celery и backend результатов;
- Celery worker для импорта scan-отчётов;
- Celery Beat с DatabaseScheduler для периодической проверки SLA;
- OpenAPI, Swagger UI и ReDoc через drf-spectacular.

Текущий функционал включает Organization и Membership, Project, Asset, импорт
Scan, Finding и ScanOccurrence, finding workflow, RemediationTask,
FindingComment, SLA-политики и внутренние Notification.

## Стек

- Python 3.13;
- Django 5.2 и Django REST Framework;
- SimpleJWT;
- PostgreSQL 17;
- Redis 7;
- Celery и django-celery-beat;
- pytest, coverage и Ruff;
- Docker Compose и GitHub Actions.

## Docker Compose

Локальный `.env` может быть создан на основе `.env.example`. Не добавляйте
`.env`, production credentials или JWT в Git.

```powershell
docker compose build
docker compose up -d
docker compose ps
```

Подготовка базы после первого запуска:

```powershell
docker compose exec web python manage.py migrate
docker compose exec web python manage.py ensure_periodic_tasks
docker compose exec web python manage.py createsuperuser
```

Создание воспроизводимых демонстрационных данных:

```powershell
docker compose exec web python manage.py seed_demo_data
```

Команда идемпотентна. При `DEBUG=False` требуется осознанный флаг `--force`.
Логический reset отключает demo-пользователей, memberships и связанные активные
объекты, но сохраняет audited-историю:

```powershell
docker compose exec web python manage.py seed_demo_data --reset-demo
```

Зарезервированные demo usernames:

- `demo-owner`;
- `demo-security-manager`;
- `demo-analyst`;
- `demo-developer`;
- `demo-viewer`.

Development-only пароль по умолчанию — `SecFlow-Demo-2026!`. Он не является
секретом и должен быть заменён локально через `SECFLOW_DEMO_PASSWORD`. Не
используйте этот пароль или demo-команду для production-данных.

Остановить сервисы:

```powershell
docker compose down
```

> `docker compose down -v` безвозвратно удаляет локальные PostgreSQL, Redis и
> media volumes. Используйте эту команду только при намеренном полном сбросе.

## Локальный запуск без Docker

Используется уже созданное виртуальное окружение:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements/local.txt
python manage.py migrate
python manage.py ensure_periodic_tasks
python manage.py runserver
```

Для запуска вне Docker задайте PostgreSQL и Redis переменные из `.env.example`,
заменив container hostnames `db` и `redis` на доступные локальные адреса.

## Authentication API

- `POST /api/auth/register/` — регистрация без автоматического создания
  Organization;
- `POST /api/auth/token/` — access и refresh JWT;
- `POST /api/auth/token/refresh/` — rotation refresh-токена;
- `POST /api/auth/logout/` — blacklist переданного refresh-токена;
- `GET/PATCH /api/auth/me/` — профиль текущего пользователя;
- `POST /api/auth/change-password/` — смена пароля;
- `GET /api/health/` — анонимная проверка Django, PostgreSQL и Redis.

Refresh-токены ротируются, а использованный refresh добавляется в blacklist.
Access JWT не хранятся в базе. Смена пароля не отзывает уже выпущенные access и
refresh JWT автоматически: клиент должен отдельно вызвать logout для известного
refresh-токена. Access JWT остаётся действительным до короткого срока истечения.

Register, token и change-password имеют отдельные настраиваемые DRF throttle
scopes. Development использует локальный cache процесса. Такой throttling не
является полноценной распределённой production-защитой; для нескольких web
processes нужен общий cache и дополнительный rate limiting на reverse proxy.

## API документация

После запуска:

- Swagger UI: `http://127.0.0.1:8000/api/docs/`;
- OpenAPI schema: `http://127.0.0.1:8000/api/schema/`;
- ReDoc: `http://127.0.0.1:8000/api/redoc/`.

## Проверки

```powershell
docker compose exec web python manage.py check
docker compose exec web python manage.py makemigrations --check --dry-run
docker compose exec web pytest
docker compose exec web python -m ruff check .
docker compose exec web python manage.py spectacular --file /tmp/secflow-schema.yml --validate
```

Pytest автоматически формирует terminal coverage report и проверяет минимальный
порог из `.coveragerc`. Бизнес-сервисы и RBAC/permissions входят в coverage.

GitHub Actions workflow `.github/workflows/ci.yml` запускается на push и
pull_request, поднимает PostgreSQL и Redis, проверяет env, Django, миграции,
тесты, coverage, Ruff, whitespace и OpenAPI. Celery worker в CI не запускается,
поскольку текущие тесты вызывают задачи синхронно.

Production hardening, отдельные release-команды, backup/restore и настройки
Gunicorn/Nginx описаны в `docs/DEPLOYMENT.md`. Production Compose не выполняет
deployment автоматически и не запускает миграции при старте web-контейнера.

## Ограничения MVP

- frontend отсутствует;
- нет OAuth/social login, email confirmation и password recovery;
- нет email/webhook уведомлений и внешних интеграций;
- локальный throttle cache не заменяет production perimeter rate limiting;
- JWT access token нельзя отозвать до истечения без отдельной deny-list
  архитектуры;
- demo reset логический: append-only AuditEvent и FK `PROTECT` намеренно не
  позволяют физически удалить audited-историю.
