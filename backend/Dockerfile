# syntax=docker/dockerfile:1
# One image for the API, the worker and migrations; ECS picks the command:
#   app:        (default)  python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
#   worker:     python -m app.worker
#   migrations: python -m app.core.migrations      (one-off task before each deploy)
# The code runs from /app (not pip-installed): app/core/migrations.py finds alembic.ini next to
# the app package.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml ./
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']))" > /tmp/requirements.txt \
    && pip install -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

RUN useradd --system --uid 10001 --no-create-home tessera
USER 10001

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
