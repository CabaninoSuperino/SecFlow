# SecFlow: portfolio notes

## Краткое описание

SecFlow — multi-tenant Django REST API для приёма собственного JSON-формата
security scan, дедупликации findings и управления remediation workflow. Проект
демонстрирует транзакционные бизнес-инварианты, RBAC, Celery pipeline, аудит,
SLA/notifications, тестирование и production-oriented Docker архитектуру.

## Вариант для резюме

Спроектирован и реализован backend MVP SecFlow на Django/DRF: multi-tenant RBAC,
асинхронный Celery import, fingerprint-дедупликация, optimistic locking Finding
workflow, AuditLog, SLA/notifications, PostgreSQL/Redis и production simulation
через Gunicorn, Nginx и Docker Compose. Поведение проверено более чем 190 pytest
тестами, coverage выше 80%, Ruff, Bandit, OpenAPI validation и CI.

## Вариант для freelance-профиля

Backend-система для консолидации результатов security scans и организации
процесса исправления: tenant isolation, роли, активы, findings, назначение задач,
SLA и журнал действий. В поставку входят документированный REST API, фоновые
задачи Celery, воспроизводимое demo-окружение, автоматические тесты и
production-oriented container configuration без привязки к облачному провайдеру.

## Технические достижения

- явная tenant boundary через Organization и активный Membership;
- защита последнего OWNER от конкурентного удаления/понижения;
- service layer с domain exceptions, transactions и row locking;
- безопасный multipart upload, private media и SHA-256 deduplication Scan;
- устойчивый Celery pipeline с retry только для инфраструктурных ошибок;
- Finding fingerprint и ScanOccurrence для истории повторных обнаружений;
- optimistic locking через Finding version и HTTP 409;
- role-aware workflow, assignment, remediation tasks и immutable comments;
- request-aware AuditEvent с redaction чувствительных данных;
- SLA policies, идемпотентные Notifications и DatabaseScheduler;
- production fail-fast settings, Redis cache, structured logs и health probes;
- тестируемые Docker/Compose/Nginx/GHCR конфигурации.

## Основные архитектурные решения

1. Tenant context задан URL и повторно подтверждается membership в queryset и
   service layer.
2. Views/serializers отвечают за HTTP, services — за изменяющие инварианты.
3. PostgreSQL constraints являются последним уровнем защиты от race conditions.
4. Upload request быстро возвращает `202`, а CPU/IO processing выполняет Celery.
5. Исходные scan reports остаются private media, наружу выходит только
   сериализованная доменная модель.
6. Production release-команды отделены от startup web replicas.

## Типичные вопросы на собеседовании

### Зачем multi-tenancy?

Одна установка обслуживает несколько организаций, но их проекты, assets,
findings и аудит логически изолированы. Membership позволяет одному User иметь
разные роли в разных tenants без копирования аккаунтов.

### Зачем service layer?

Сложные правила используются из API, Celery и management commands. Вынесение их
из views предотвращает расхождение поведения, упрощает транзакции и делает
инварианты напрямую тестируемыми.

### Зачем `select_for_update`?

Он блокирует текущие строки до конца транзакции. Это необходимо там, где решение
зависит от актуального состояния: подсчёт owners, версия Finding, assignment или
переход workflow.

### Как защищён последний OWNER?

Организация и memberships owners блокируются в транзакции. Перед удалением или
понижением считается число активных owners; операция запрещается, если owner
последний. Блокировка не даёт двум конкурентным запросам одновременно пройти
одну и ту же проверку.

### Как работает fingerprint?

SHA-256 строится из нормализованной стабильной identity: project, asset, scanner,
external ID либо title, protocol, port и endpoint. Description, recommendation и
evidence могут обновляться без создания нового Finding.

### Зачем ScanOccurrence?

Finding представляет агрегированную текущую проблему, а ScanOccurrence — факт её
обнаружения конкретным Scan. Это позволяет хранить times detected и raw snapshot,
не дублируя Finding при каждом импорте.

### Почему Celery?

Размер и длительность разбора отчёта не должны удерживать HTTP connection.
Очередь даёт независимое масштабирование worker, контролируемые retries и
наблюдаемый terminal status Scan.

### Как обеспечена идемпотентность?

Scan file hash уникален внутри Project, Finding fingerprint уникален для domain
identity, а ScanOccurrence уникальна для пары Scan/Finding. Повторно завершённый
Scan не обрабатывается; Notification использует deduplication key; seed и
periodic setup используют get-or-create-подобную логику.

### Как работает optimistic locking?

Клиент читает `version` Finding и отправляет её с изменением. Сервис блокирует
строку и сравнивает ожидаемую версию. Если другой запрос уже увеличил version,
операция отклоняется с conflict и клиент должен перечитать ресурс.

### Как устроен AuditLog?

Сервисы записывают actor, action, object, old/new values, metadata, IP и request
ID. Чувствительные поля редактируются, ORM update/delete запрещены. Это полезная
прикладная защита и трассировка, но не криптографическая неизменяемость.

### Чем readiness отличается от liveness?

Liveness отвечает, способен ли Django process обслужить запрос. Readiness также
проверяет PostgreSQL и Redis и сообщает, можно ли направлять процессу рабочий
трафик. Сбой зависимости не должен заставлять оркестратор бесконечно перезапускать
сам по себе живой process.

### Почему private media не раздаётся Nginx?

Scan JSON может содержать технические evidence и сведения об инфраструктуре.
Nginx не монтирует media volume и возвращает 404 на `/media/`; доступ происходит
только через авторизованную доменную логику. В текущем API исходный файл вообще
не возвращается клиенту.

## Границы заявлений

Portfolio описывает архитектуру, реализацию и подтверждённые проверки проекта.
Он не утверждает сертификацию, поддержку форматов коммерческих scanner products
или то, что каждая строка была написана без вспомогательных инструментов.
