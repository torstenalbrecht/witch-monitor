FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY pyproject.toml ./
COPY witch_monitor ./witch_monitor
COPY sql ./sql
COPY config ./config
RUN pip install --no-cache-dir . \
 && useradd -r -u 10001 witch_monitor && mkdir -p /app/output && chown witch_monitor /app/output

USER witch_monitor
CMD ["python", "-m", "witch_monitor.run", "loop"]
