# syntax=docker/dockerfile:1
# 南山科转通独立 AI Agent 镜像（非 root 运行，LLM 用量 Outbox 落在持久化卷）
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    AI_LLM_USAGE_SPOOL=/var/lib/nanshan-agent/llm-usage.sqlite3

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 nanshan \
    && useradd --system --uid 10001 --gid nanshan --home-dir /app --shell /usr/sbin/nologin nanshan \
    && mkdir -p /app /var/lib/nanshan-agent \
    && chown -R nanshan:nanshan /app /var/lib/nanshan-agent

WORKDIR /app

COPY requirements.lock.txt ./
RUN pip install -r requirements.lock.txt

COPY --chown=nanshan:nanshan . .

USER nanshan
EXPOSE 8001

HEALTHCHECK --interval=15s --timeout=5s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8001/health/live || exit 1

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
