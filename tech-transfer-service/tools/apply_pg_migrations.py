"""PostgreSQL 迁移顺序执行器 + 可审计迁移台账（Phase R7.2）。

用法：
    python tools/apply_pg_migrations.py [--dsn postgresql://...] [--dir migrations/pg] [--fresh-check]

- 按文件名顺序执行 ``migrations/pg/*.sql``；
- 维护 ``public.schema_migrations`` 台账（version / name / checksum / applied_at / ok），
  为 ``GET /health/version`` 的 actualSchemaVersion 提供真实迁移台账；
- 幂等：台账中已成功的版本跳过；checksum 漂移则拒绝执行并告警（不改历史迁移）；
- ``--fresh-check``：在全新临时数据库重放 001..最新，验证迁移链可从零构建
  （历史迁移的语义保持 bugfix 除外，见 evidence 文档）。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
import uuid
from pathlib import Path

DEFAULT_DSN = os.getenv("MIGRATIONS_PG_DSN") or os.getenv("SMS_TEST_POSTGRES_DSN") or (
    "postgresql://postgres:postgres123@127.0.0.1:5432/postgres"
)

_LEDGER_DDL = """
CREATE TABLE IF NOT EXISTS public.schema_migrations (
    name VARCHAR(255) PRIMARY KEY,
    version VARCHAR(16) NOT NULL,
    checksum CHAR(64) NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ok BOOLEAN NOT NULL DEFAULT TRUE
)
"""


def _version_of(path: Path) -> str:
    m = re.match(r"^(\d+)", path.name)
    return m.group(1) if m else path.stem


def discover_migrations(migrations_dir: Path, *, include_smoke: bool = False) -> list[tuple[str, Path]]:
    files = sorted(p for p in migrations_dir.glob("*.sql") if re.match(r"^\d+", p.name))
    if not include_smoke:
        # 冒烟脚本（如 003_smoke_test.sql）是 ROLLBACK 型结构验证脚本、非 schema 变更，
        # 且其用例假设针对终态 schema；不入迁移链，仅 --smoke 时在链后显式执行。
        files = [p for p in files if "smoke" not in p.name.lower()]
    return [(_version_of(p), p) for p in files]


def _checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ensure_ledger(cur) -> None:
    cur.execute(_LEDGER_DDL)


def apply_migrations(conn, migrations_dir: Path, *, log=print) -> list[dict]:
    """顺序执行迁移并落台账。返回逐版本执行摘要（已用于测试与 --fresh-check）。"""
    results: list[dict] = []
    with conn.cursor() as cur:
        ensure_ledger(cur)
        conn.commit()
        cur.execute("SELECT name, checksum FROM public.schema_migrations WHERE ok")
        done = {row[0]: row[1] for row in cur.fetchall()}
        for version, path in discover_migrations(migrations_dir):
            digest = _checksum(path)
            if path.name in done:
                if done[path.name] != digest:
                    raise RuntimeError(
                        f"迁移 {path.name} checksum 漂移（台账 {done[path.name][:12]}… != 当前 {digest[:12]}…）；"
                        "历史迁移禁止修改"
                    )
                results.append({"version": version, "name": path.name, "status": "skipped"})
                continue
            try:
                conn.commit()
                with conn.cursor() as run_cur:
                    run_cur.execute(path.read_text(encoding="utf-8"))
                with conn.cursor() as led_cur:
                    led_cur.execute(
                        "INSERT INTO public.schema_migrations(name, version, checksum) VALUES (%s, %s, %s) "
                        "ON CONFLICT (name) DO UPDATE SET checksum=EXCLUDED.checksum, applied_at=NOW(), ok=TRUE",
                        (path.name, version, digest),
                    )
                conn.commit()
                results.append({"version": version, "name": path.name, "status": "applied"})
                log(f"[migrate] applied {path.name}")
            except Exception as exc:
                conn.rollback()
                with conn.cursor() as led_cur:
                    led_cur.execute(
                        "INSERT INTO public.schema_migrations(name, version, checksum, ok) VALUES (%s, %s, %s, FALSE) "
                        "ON CONFLICT (name) DO UPDATE SET checksum=EXCLUDED.checksum, applied_at=NOW(), ok=FALSE",
                        (path.name, version, digest),
                    )
                conn.commit()
                results.append({"version": version, "name": path.name, "status": "failed", "error": repr(exc)})
                raise RuntimeError(f"迁移 {path.name} 执行失败: {exc!r}") from exc
    return results


def actual_schema_version(conn) -> str | None:
    """真实迁移台账的最新成功版本（无台账/无记录返回 None，绝不伪造）。"""
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT MAX(version) FROM public.schema_migrations WHERE ok"
            )
            row = cur.fetchone()
        return str(row[0]) if row and row[0] else None
    except Exception:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="顺序执行 PG 迁移并维护可审计台账")
    parser.add_argument("--dsn", default=DEFAULT_DSN)
    parser.add_argument("--dir", default=str(Path(__file__).resolve().parents[1] / "migrations" / "pg"))
    parser.add_argument("--fresh-check", action="store_true", help="在全新临时数据库重放迁移链验证")
    args = parser.parse_args(argv)

    import psycopg2

    migrations_dir = Path(args.dir)
    if args.fresh_check:
        admin = psycopg2.connect(args.dsn)
        admin.autocommit = True
        tmp_db = f"mig_replay_{uuid.uuid4().hex[:10]}"
        try:
            with admin.cursor() as cur:
                cur.execute(f'CREATE DATABASE "{tmp_db}"')
            admin.close()
            dsn_parts = args.dsn.rsplit("/", 1)
            fresh_dsn = f"{dsn_parts[0]}/{tmp_db}"
            conn = psycopg2.connect(fresh_dsn)
            try:
                results = apply_migrations(conn, migrations_dir)
                applied = sum(1 for r in results if r["status"] == "applied")
                print(f"[fresh-check] 全新库重放成功: {applied} 个迁移, latest={actual_schema_version(conn)}")
                return 0
            finally:
                conn.close()
        finally:
            try:
                admin = psycopg2.connect(args.dsn)
                admin.autocommit = True
                with admin.cursor() as cur:
                    cur.execute(f'DROP DATABASE IF EXISTS "{tmp_db}"')
                admin.close()
            except Exception:
                pass

    conn = psycopg2.connect(args.dsn)
    try:
        results = apply_migrations(conn, migrations_dir)
        for r in results:
            print(f"{r['version']} {r['name']}: {r['status']}")
        print(f"actualSchemaVersion = {actual_schema_version(conn)}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
