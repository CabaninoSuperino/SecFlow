FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements/local.txt requirements/local.txt
RUN python -m pip install --no-cache-dir -r requirements/local.txt

RUN addgroup --system django \
    && adduser --system --ingroup django django \
    && mkdir -p /app/media \
    && chown django:django /app /app/media

COPY --chown=django:django . .

USER django

EXPOSE 8000

CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
