# SecFlow

Backend-проект на Python 3.13, Django 5.2 и Django REST Framework.

## Локальный запуск (Windows PowerShell)

Активировать существующее виртуальное окружение:

```powershell
.\.venv\Scripts\Activate.ps1
```

Установить зависимости:

```powershell
python -m pip install -r requirements/local.txt
```

Создать и применить миграции:

```powershell
python manage.py makemigrations users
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

Настройки читаются из переменных окружения. Допустимые локальные значения
перечислены в `.env.example`; файл `.env` не должен попадать в Git.
