# Minimal demo UI

SecFlow включает небольшой browser UI на Django templates, обычном CSS и vanilla
JavaScript. Он предназначен для локальной проверки API без ручного копирования
UUID в Swagger и не добавляет отдельный frontend build pipeline.

## Страницы

- `/app/login/` — форма JWT login;
- `/app/` — dashboard shell с Organization/Project context;
- `/api/*` — существующий DRF API, который остаётся источником данных и правил.

HTML views доступны анонимно. Dashboard JavaScript проверяет наличие JWT и
перенаправляет на login, если токенов нет. Django session authentication не
используется.

## JWT storage

Access и refresh JWT хранятся только в `sessionStorage` текущей browser tab.
Access добавляется в `Authorization: Bearer` header same-origin запросов. При
HTTP 401 клиент один раз вызывает `/api/auth/token/refresh/`, сохраняет новый
access и rotated refresh, если он присутствует, и один раз повторяет запрос.
Неудачный refresh очищает storage и возвращает пользователя на login.

Logout вызывает `/api/auth/logout/` с refresh token, после чего очищает
`sessionStorage` независимо от результата запроса. Токены не помещаются в URL,
DOM, cookies, console или файлы.

`sessionStorage` уменьшает время сохранения demo-токена по сравнению с
`localStorage`, но JavaScript всё равно имеет к нему доступ. Это решение подходит
для локального portfolio demo, а не является окончательной production frontend
архитектурой. Для публичного продукта нужно отдельно определить threat model,
CSP, защиту от XSS и стратегию browser authentication/token handling.

## Безопасность отображения

- API значения записываются через `textContent`;
- `innerHTML`, `eval`, внешние CDN и сторонние библиотеки не используются;
- frontend не формирует public media URL и не показывает `source_file`;
- backend permissions, tenant isolation, optimistic locking и workflow остаются
  единственным источником истины;
- HTTP 400/401/403/404/409 преобразуются в понятные сообщения, а конфликт версии
  вызывает повторную загрузку Finding.

## Возможности

- Organization и Project selectors без ручного ввода UUID;
- summary, Assets CRUD-create, Scan upload/polling и Finding filters;
- Finding detail, transition, assignment, deadline, comments и remediation tasks;
- Notifications read actions, AuditEvent и read-only SLA policies;
- адаптивная компоновка без внешних изображений и шрифтов.

## Finding workflow

Detail API возвращает `available_transitions`, вычисленный существующей backend
state machine с учётом текущего статуса, роли и назначения Finding. JavaScript
только переводит полученные enum-коды в понятные подписи и не содержит своей
таблицы допустимых переходов. После каждой mutation detail, комментарии и
remediation tasks загружаются заново; при HTTP 409 действие не повторяется, а
окно обновляется до актуальной версии.

Для ручной проверки откройте Finding, выполните доступный переход и убедитесь,
что статус, version и список следующих действий изменились без перезагрузки
страницы. При закрытии окна и открытии другого Finding поля действия должны быть
пустыми. Для проверки optimistic locking измените тот же Finding во второй
вкладке, затем отправьте подготовленное действие из первой.

UI намеренно минимален: нет полноценного router, offline режима, accessibility
аудита, i18n, pagination и production-grade browser test suite.
