FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=5000 \
    SQLITE_PATH=/tmp/edutrack.db \
    RESET_DB_ON_START=false

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/instance \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 5000

CMD ["sh", "-c", "rm -f ${SQLITE_PATH:-/tmp/edutrack.db} ${SQLITE_PATH:-/tmp/edutrack.db}-wal ${SQLITE_PATH:-/tmp/edutrack.db}-shm && python -c 'import db; db.init_all_dbs()' && exec gunicorn app:app --bind 0.0.0.0:${PORT:-5000} --worker-class gthread --workers 1 --threads 16 --timeout 120 --keep-alive 5 --access-logfile - --error-logfile -"]

