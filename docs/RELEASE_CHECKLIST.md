# Release checklist

Checklist не выполняет deployment автоматически. Отмечайте пункт только после
проверки конкретного release candidate и не помещайте секреты в вывод CI.

## Repository

- [ ] Рабочее дерево чистое: `git status --short`.
- [ ] Проверен `git diff --check`.
- [ ] `.env`, `.env.production`, private keys, dumps, media и coverage outputs не отслеживаются.
- [ ] В diff и tracked files нет JWT, passwords или production credentials.
- [ ] Относительные ссылки README существуют; Mermaid blocks закрыты.
- [ ] Demo JSON проходит текущий parser.
- [ ] CI последнего commit завершился успешно.
- [ ] Решение о лицензии принято владельцем либо отсутствие лицензии явно сохранено.

## Backend quality

- [ ] `python manage.py check` не сообщает проблем.
- [ ] `python manage.py makemigrations --check --dry-run` не находит migration drift.
- [ ] Полный `pytest` проходит.
- [ ] Coverage не ниже порога `.coveragerc` и просмотрены существенные пропуски.
- [ ] `python -m ruff check .` проходит.
- [ ] OpenAPI schema генерируется и валидируется.
- [ ] Bandit проверен; каждое предупреждение объяснено или исправлено.
- [ ] `python -m pip check` не находит несовместимых зависимостей.

## Containers

- [ ] Development Docker image собирается.
- [ ] Production image из `Dockerfile.prod` собирается без secrets в layers.
- [ ] `compose.prod.yaml` проходит `docker compose ... config`.
- [ ] Production container работает от non-root user.
- [ ] `nginx -t` проходит.
- [ ] Nginx не монтирует и не раздаёт `scan_media`.
- [ ] Web не публикует порт напрямую.
- [ ] Liveness и readiness возвращают ожидаемый результат.

## Production security

- [ ] `python manage.py check --deploy` выполнен с release environment.
- [ ] `DEBUG=False`; используются уникальные `SECRET_KEY` и database password.
- [ ] `ALLOWED_HOSTS` и CSRF origins содержат только реальные утверждённые hosts.
- [ ] Внешний TLS proxy настроен и проверен до включения SSL redirect.
- [ ] `SESSION_COOKIE_SECURE` и `CSRF_COOKIE_SECURE` включены для HTTPS.
- [ ] HSTS seconds выбраны осознанно; includeSubDomains/preload включаются только после проверки всех subdomains.
- [ ] Proxy SSL header включён только за доверенным proxy, который перезаписывает header.
- [ ] API docs включены только если это требуется для release.
- [ ] Redis cache является общим для web replicas и не публикуется наружу.

## Data and release operations

- [ ] Создан и проверен свежий backup PostgreSQL.
- [ ] Создан backup private `scan_media`.
- [ ] Restore procedure протестирована в изолированной среде.
- [ ] Просмотрены все новые migrations и план rollback/recovery.
- [ ] `migrate` выполняется один раз отдельной release-командой.
- [ ] `collectstatic --noinput` выполнен.
- [ ] `ensure_periodic_tasks` выполнен.
- [ ] Demo seed запускается только при явно одобренной demo-публикации.
- [ ] `/api/health/live/` и `/api/health/ready/` проверены через Nginx.
- [ ] После проверок создан аннотированный или обычный version tag по принятой политике.
- [ ] `docker compose down -v` не используется в release-процедуре.
