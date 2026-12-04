"""PostgreSQL 慢查询与 EXPLAIN (ANALYZE, BUFFERS) 审计工具（P5-B / B06）。"""

from __future__ import annotations

import json
import os
import sys

import psycopg2


def run_pg_perf_audit() -> tuple[str, dict[str, object]]:
    host = os.getenv("DB_HOST", "").strip()
    port = int(os.getenv("DB_PORT", "5432"))
    dbname = os.getenv("DB_NAME", "").strip()
    user = os.getenv("DB_USER", "").strip()
    password = os.getenv("DB_PASSWORD", "")

    if not host or not dbname or not user or not password:
        return "BLOCKED", {"reason": "缺少 DB_HOST / DB_NAME / DB_USER / DB_PASSWORD，无法连接 PostgreSQL 执行 EXPLAIN"}

    queries = {
        "published_achievements_page": (
            "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "
            "SELECT id, title, updated_at FROM achievement "
            "WHERE status = 'published' AND deleted_at IS NULL ORDER BY updated_at DESC, id DESC LIMIT 20"
        ),
        "published_demands_page": (
            "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "
            "SELECT id, title, updated_at FROM demand "
            "WHERE status = 'published' AND deleted_at IS NULL ORDER BY updated_at DESC, id DESC LIMIT 20"
        ),
    }
    plans: dict[str, object] = {}
    conn = psycopg2.connect(host=host, port=port, dbname=dbname, user=user, password=password, connect_timeout=5)
    try:
        with conn.cursor() as cur:
            for name, sql in queries.items():
                cur.execute(sql)
                plans[name] = cur.fetchone()[0][0]["Execution Time"]
    finally:
        conn.close()
    return "PASS", plans


if __name__ == "__main__":
    status, data = run_pg_perf_audit()
    print(f"PG_PERF_AUDIT={status} {json.dumps(data, ensure_ascii=False)}")
    sys.exit(0 if status == "PASS" else 2)
