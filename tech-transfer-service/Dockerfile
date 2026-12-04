# syntax=docker/dockerfile:1
# 南山科转通业务后端 / Worker 通用镜像（非 root 运行）
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 nanshan \
    && useradd --system --uid 10001 --gid nanshan --home-dir /app --shell /usr/sbin/nologin nanshan \
    && mkdir -p /app /var/lib/nanshan/media /var/log/nanshan \
    && chown -R nanshan:nanshan /app /var/lib/nanshan /var/log/nanshan

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY --chown=nanshan:nanshan . .

USER nanshan
EXPOSE 8787

HEALTHCHECK --interval=15s --timeout=5s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8787/health/live || exit 1

CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8787"]
