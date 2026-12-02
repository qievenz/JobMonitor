FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    CONFIG_PATH=/app/config.yaml \
    DB_PATH=/data/monitor.db

WORKDIR /app

RUN groupadd --gid 1000 monitor \
    && useradd --uid 1000 --gid 1000 --shell /usr/sbin/nologin --create-home monitor \
    && mkdir -p /data \
    && chown -R monitor:monitor /app /data

COPY requirements.txt pyproject.toml README.md ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
RUN pip install --no-cache-dir --no-deps .

COPY config.yaml ./config.yaml

USER monitor

VOLUME ["/data"]

ENTRYPOINT ["workana-monitor"]
