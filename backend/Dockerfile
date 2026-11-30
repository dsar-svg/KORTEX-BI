FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY pyproject.toml requirements.txt ./
COPY app ./app
RUN pip install --no-cache-dir . && useradd --system --uid 10001 kortex
COPY alembic.ini create_superadmin.py ./
COPY alembic ./alembic

USER kortex
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
