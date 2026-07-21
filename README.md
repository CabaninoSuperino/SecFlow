# SecFlow

Backend-проект на Python 3.13, Django 5.2, Django REST Framework,
PostgreSQL, Redis и Celery.

## Запуск через Docker Compose

Docker Compose автоматически читает переменные из локального файла `.env`, если
он существует. В качестве шаблона используйте `.env.example`; настоящий `.env`
не должен попадать в Git.

Собрать образы и запустить сервисы:

```powershell
docker compose build
docker compose up -d
docker compose ps
```

Применить миграции и проверить Django:

```powershell
docker compose exec web python manage.py migrate
docker compose exec web python manage.py ensure_periodic_tasks
docker compose exec web python manage.py check
```

Запустить тесты:

```powershell
docker compose exec web pytest
```

Просмотреть логи:

```powershell
docker compose logs -f web
docker compose logs -f celery
```

Остановить сервисы:

```powershell
docker compose down
```

Остановить сервисы и удалить именованные volumes вместе с данными PostgreSQL и
Redis:

```powershell
docker compose down -v
```

> `docker compose down -v` безвозвратно удаляет локальные данные PostgreSQL.

## Локальный запуск (Windows PowerShell)

Активировать существующее виртуальное окружение:

```powershell
.\.venv\Scripts\Activate.ps1
```

Установить зависимости:

```powershell
python -m pip install -r requirements/local.txt
```

Перед локальным запуском задайте переменные PostgreSQL из `.env.example` и
убедитесь, что PostgreSQL доступен. При запуске вне Docker замените
`POSTGRES_HOST=db` на `POSTGRES_HOST=localhost`. SQLite как fallback не
используется.

Применить существующие миграции:

```powershell
python manage.py migrate
```

Запустить тесты:

```powershell
pytest
```

Запустить сервер разработки:

```powershell
python manage.py runserver
```

После запуска документация API доступна по адресам:

- OpenAPI schema: `http://127.0.0.1:8000/api/schema/`
- Swagger UI: `http://127.0.0.1:8000/api/docs/`
- ReDoc: `http://127.0.0.1:8000/api/redoc/`

## Multi-tenant access control

Доступ к организациям и их участникам определяется активным `Membership`, а не
флагом `is_staff`. Изменять состав и роли участников может только активный
`OWNER`. Последнего активного владельца нельзя удалить или понизить.

API организаций доступен под `/api/organizations/`. Queryset каждого endpoint
ограничен организациями текущего пользователя; недоступные организации и
Membership из другого tenant возвращают `404`.

Проекты доступны по `/api/organizations/{organization_id}/projects/`, а активы —
по вложенному пути `.../projects/{project_id}/assets/`. Операции `DELETE`
деактивируют Project или Asset и не удаляют строки физически. Идентификаторы
активов нормализуются без DNS-запросов и других сетевых проверок.

Текущая Django Admin использует стандартные Django permissions. При будущей
доработке операций записи в Admin необходимо вызывать сервисный слой
`organizations.services`, `projects.services` или `assets.services`, чтобы
сохранять RBAC-инварианты и нормализацию данных.

Настройки читаются из переменных окружения. Допустимые локальные значения
перечислены в `.env.example`; файл `.env` не должен попадать в Git.

## Импорт результатов сканирования

JSON-отчёты загружаются как `multipart/form-data` во вложенный endpoint проекта
и разбираются только Celery worker. Лимит задаётся переменной
`SCAN_MAX_UPLOAD_SIZE` и по умолчанию равен 5 МиБ. Исходные файлы хранятся под
`MEDIA_ROOT` со случайными серверными именами и не публикуются через API.

Регистрация моделей в Django Admin предназначена для операционного просмотра.
Счётчики Scan, SHA256, fingerprint Finding, данные ScanOccurrence и временные
метки обработки нельзя менять вручную: используйте сервисный слой импорта, чтобы
не нарушить дедупликацию, идемпотентность и RBAC-инварианты.

## Finding workflow и аудит

Статус, назначение ответственного, deadline и remediation-задачи изменяются
только через сервисы `findings.services`. Каждый запрос на изменение Finding
должен передавать текущий `version`; устаревшая версия возвращает `409 Conflict`.
Комментарии после создания не редактируются и не удаляются через API.

`AuditEvent` является append-only журналом: модель, manager и Django Admin
запрещают обычные update/delete, а API предоставляет только список событий в
доступной пользователю Organization. Событие создаётся в одной транзакции с
бизнес-изменением. Пароли, токены, содержимое исходных Scan-файлов и полный
`evidence` в аудит не записываются.

Django Admin для Finding, RemediationTask и FindingComment предназначен для
операционного просмотра. Изменение workflow-полей или статусов напрямую через
Admin обходит state machine, optimistic locking и аудит; такие изменения должны
выполняться только через сервисный слой или workflow API.

## SLA и внутренние уведомления

Активные SLA-политики задают срок исправления по уровню критичности Finding.
При переходе в `CONFIRMED` или `ASSIGNED` система вычисляет `due_at`, если срок не
был задан вручную. Celery Beat раз в час запускает проверку приближающихся и
просроченных SLA, а также сроков принятого риска. Команда
`ensure_periodic_tasks` безопасна для повторного запуска и должна выполняться
после миграций.

SLA API расположен по адресу
`/api/organizations/{organization_id}/sla-policies/`, а уведомления текущего
пользователя — по адресу `/api/notifications/`. Уведомления создаются только
сервером; API разрешает их просматривать и отмечать прочитанными.
