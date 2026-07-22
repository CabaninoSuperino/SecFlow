# Демонстрация SecFlow

Сценарий предназначен только для локального development Compose. Он использует
собственный JSON-формат SecFlow и placeholder/demo data. Не загружайте настоящие
scan-отчёты, персональные данные или production credentials.

## 1. Запуск Docker

Скопируйте `.env.example` в локальный `.env` и замените placeholders. Demo-пароль
обязательно задаётся переменной `DEMO_PASSWORD`; он не хранится в документации.

```powershell
docker compose build
docker compose up -d
docker compose ps
```

## 2. Миграции

```powershell
docker compose exec web python manage.py migrate
```

## 3. Периодические задачи

```powershell
docker compose exec web python manage.py ensure_periodic_tasks
```

## 4. Demo data

```powershell
docker compose exec web python manage.py seed_demo_data
docker compose exec web python manage.py seed_demo_data
```

Повторный вызов идемпотентен. Команда создаёт организацию, проект, пять ролей,
активы, Finding в разных состояниях, SLA policies и внутренние Notifications.
Для входа можно использовать `demo-owner`; пароль берётся из `DEMO_PASSWORD`.

## 5. Swagger

Откройте <http://localhost:8000/api/docs/>. Swagger доступен только при
`DJANGO_ENABLE_API_DOCS=True`.

## 6. Получение JWT

Выполните `POST /api/auth/token/`:

```json
{
  "username": "demo-owner",
  "password": "<value-from-DEMO_PASSWORD>"
}
```

Скопируйте только access token в окно Swagger Authorize. Не публикуйте и не
сохраняйте access/refresh JWT в файлах или истории команд.

## 7. Organization

Вызовите `GET /api/organizations/`. Найдите объект со slug `secflow-demo` и
сохраните его `id` как `{organization_id}`.

Для просмотра ролей используйте:

`GET /api/organizations/{organization_id}/members/`

## 8. Project и Asset

Получите проект:

`GET /api/organizations/{organization_id}/projects/`

Сохраните `id` проекта `secflow-demo-project` как `{project_id}`. Затем вызовите:

`GET /api/organizations/{organization_id}/projects/{project_id}/assets/`

## 9. Загрузка JSON Scan

Через multipart/form-data отправьте поле `file` с
[`examples/secflow-demo-scan.json`](../examples/secflow-demo-scan.json):

`POST /api/organizations/{organization_id}/projects/{project_id}/scans/`

Ответ `202 Accepted` содержит `{scan_id}`. Один и тот же файл нельзя повторно
загрузить в тот же проект: SHA-256 защищает от дублирующего Scan.

## 10. Ожидание Celery processing

Периодически вызывайте:

`GET /api/organizations/{organization_id}/projects/{project_id}/scans/{scan_id}/`

Терминальные статусы: `COMPLETED`, `PARTIALLY_COMPLETED`, `FAILED`. Для валидного
примера ожидается `COMPLETED`, а counters показывают обработанные findings.

Базовые шаги 6–10 автоматизированы в `scripts/demo.ps1`:

```powershell
$env:DEMO_PASSWORD = Read-Host "Demo password"
powershell -ExecutionPolicy Bypass -File scripts/demo.ps1 `
  -BaseUrl http://localhost:8000 `
  -Username demo-owner `
  -Password $env:DEMO_PASSWORD
```

## 11. Finding

Получите список:

`GET /api/organizations/{organization_id}/projects/{project_id}/findings/`

Пример создаёт Finding разных severity. Выберите новый Finding, сохраните его
`id` как `{finding_id}`, а поле `version` используйте во всех изменяющих запросах.

## 12. Assignment

Если Finding имеет статус `NEW`, сначала подтвердите его:

`POST /api/organizations/{organization_id}/projects/{project_id}/findings/{finding_id}/transition/`

```json
{
  "status": "CONFIRMED",
  "version": 1,
  "comment": "Confirmed during the local demo."
}
```

Возьмите актуальную версию из ответа. Найдите `user_id` роли `DEVELOPER` через
members endpoint и назначьте Finding:

`POST /api/organizations/{organization_id}/projects/{project_id}/findings/{finding_id}/assign/`

```json
{
  "assigned_to_id": 123,
  "version": 2
}
```

Числа показаны как placeholders: используйте фактические `user_id` и `version`.

## 13. Workflow transition

Назначенный developer может перевести свой Finding из `ASSIGNED` в
`IN_PROGRESS`, а затем в `FIXED`; analyst/manager выполняет verification и close.

`POST /api/organizations/{organization_id}/projects/{project_id}/findings/{finding_id}/transition/`

```json
{
  "status": "IN_PROGRESS",
  "version": 3
}
```

Недопустимый переход возвращает validation error, устаревшая версия — HTTP 409.

## 14. RemediationTask

Для Finding в `CONFIRMED`, `REOPENED` или `ASSIGNED` OWNER/SECURITY_MANAGER может
создать задачу:

`POST /api/organizations/{organization_id}/projects/{project_id}/findings/{finding_id}/remediation-tasks/`

```json
{
  "assigned_to_id": 123,
  "title": "Apply the demo remediation",
  "description": "Local demonstration task.",
  "version": 3
}
```

Доступны также `.../{task_id}/start/`, `.../{task_id}/complete/` и
`.../{task_id}/cancel/`; каждый action принимает актуальную Finding `version`.

## 15. Комментарий

`POST /api/organizations/{organization_id}/projects/{project_id}/findings/{finding_id}/comments/`

```json
{
  "body": "Demo remediation evidence reviewed."
}
```

Комментарии нельзя редактировать или удалять через API.

## 16. AuditEvent

Просмотрите tenant audit trail:

`GET /api/organizations/{organization_id}/audit-events/`

События отражают assignment, transitions, remediation и comments. Это
прикладной append-only журнал, но не криптографически неизменяемое хранилище.

## 17. SLA и Notification

SLA policies:

`GET /api/organizations/{organization_id}/sla-policies/`

Внутренние уведомления текущего пользователя:

`GET /api/notifications/`

Для ручного запуска расчёта можно вызвать Celery task из worker/Beat, однако
seed уже создаёт демонстрационные Notifications. Demo-скрипты намеренно не
изменяют SLA, workflow или AuditLog автоматически.
