"""真实 PostgreSQL AI 只读角色正反向权限验证工具（P5-A / A05）。

无数据库凭据时明确返回 BLOCKED，绝不伪造通过结果。
"""

from __future__ import annotations

import os
import sys

import psycopg2


def verify_privileges() -> tuple[str, dict[str, str]]:
    host = os.getenv("DB_HOST", "").strip()
    port = int(os.getenv("DB_PORT", "5432"))
    dbname = os.getenv("DB_NAME", "").strip()
    user = os.getenv("AI_DB_USER", "").strip()
    password = os.getenv("AI_DB_PASSWORD", "")

    if not host or not dbname or not user or not password:
        return "BLOCKED", {"reason": "缺少 DB_HOST / DB_NAME / AI_DB_USER / AI_DB_PASSWORD，无法连接真实 PostgreSQL"}

    results: dict[str, str] = {}
    conn = psycopg2.connect(host=host, port=port, dbname=dbname, user=user, password=password, connect_timeout=5)
    try:
        conn.autocommit = True
        with conn.cursor() as cur:
            # 正向：允许只读公开/检索域表
            for tbl in ("achievement", "demand"):
                try:
                    cur.execute(f"SELECT 1 FROM {tbl} LIMIT 1")
                    results[f"select_{tbl}"] = "PASS"
                except Exception as exc:
                    results[f"select_{tbl}"] = f"FAIL: {exc}"

            # 反向：禁止读凭据、禁止写入、禁止 DDL
            for tbl in ("user_credential", "auth_challenge", "auth_session", "app_user"):
                try:
                    cur.execute(f"SELECT 1 FROM {tbl} LIMIT 1")
                    results[f"deny_select_{tbl}"] = "FAIL: unexpectedly readable"
                except Exception:
                    results[f"deny_select_{tbl}"] = "PASS"

            try:
                cur.execute("CREATE TABLE _ai_priv_probe_should_fail (id int)")
                results["deny_ddl"] = "FAIL: DDL unexpectedly succeeded"
            except Exception:
                results["deny_ddl"] = "PASS"
    finally:
        conn.close()

    status = "PASS" if all(v == "PASS" for v in results.values()) else "FAIL"
    return status, results


if __name__ == "__main__":
    outcome, detail = verify_privileges()
    print(f"A05_AI_DB_PRIVILEGE={outcome} {detail}")
    sys.exit(0 if outcome == "PASS" else 2)
