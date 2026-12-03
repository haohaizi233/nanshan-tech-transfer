"""Phase P4-R2 Batch C: 词库草稿隔离、版本发布/差异/回滚与策略纯基线回退测试。"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from core import strategy_runtime
from core.errors import BizError
from modules.recommendation_ops import ops_service


def test_c01_c02_c03_draft_taxonomy_never_affects_production_snapshot(monkeypatch):
    state = {
        "draft_terms": [{"standard_term": "机器人", "synonyms": ["未发布草稿词"], "related_terms": [], "en_abbr": ""}],
        "published_tax": {
            "version_no": "tax-v20261203.01",
            "terms_snapshot": [{"standardTerm": "机器人", "synonyms": ["已发布词"], "relatedTerms": []}],
        },
        "published_strategy": {
            "id": 1,
            "version_no": "v1.0.0",
            "params": {"titleWeight": 6, "bodyWeight": 3, "defaultTopK": 4},
        },
    }

    class _Cur:
        def __init__(self):
            self._one = None

        def execute(self, sql, params=()):
            s = " ".join(sql.split())
            self._one = None
            if "ai_taxonomy_term" in s:
                raise AssertionError("生产快照解析禁止直接读取未发布草稿表 ai_taxonomy_term")
            if "to_regclass('ai_strategy_version')" in s:
                self._one = {"s_rel": "ai_strategy_version", "tv_rel": "ai_taxonomy_version"}
            elif "FROM ai_strategy_version WHERE status = 'published'" in s:
                self._one = state["published_strategy"]
            elif "FROM ai_taxonomy_version WHERE status = 'published'" in s:
                self._one = state["published_tax"]

        def fetchone(self):
            return self._one

    @contextmanager
    def fake_cur():
        yield _Cur()

    monkeypatch.setattr("db.get_cursor", fake_cur)
    snap1 = strategy_runtime.resolve_active_strategy_snapshot()
    assert snap1["taxonomyVersion"] == "tax-v20261203.01"
    assert snap1["taxonomyTerms"] == {"机器人": ["已发布词"]}

    # C01: Mutating draft terms does NOT change production snapshot or hash
    state["draft_terms"].append({"standard_term": "量子", "synonyms": ["量子计算"]})
    snap2 = strategy_runtime.resolve_active_strategy_snapshot()
    assert snap2["snapshotHash"] == snap1["snapshotHash"]
    assert "量子" not in snap2["taxonomyTerms"]

    # C02: Publishing a new taxonomy version updates subsequent snapshots, while snap1 stays immutable
    state["published_tax"] = {
        "version_no": "tax-v20261203.02",
        "terms_snapshot": [
            {"standardTerm": "机器人", "synonyms": ["已发布词"]},
            {"standardTerm": "量子", "synonyms": ["量子计算"]},
        ],
    }
    snap3 = strategy_runtime.resolve_active_strategy_snapshot()
    assert snap3["taxonomyVersion"] == "tax-v20261203.02"
    assert "量子" in snap3["taxonomyTerms"]
    assert "量子" not in snap1["taxonomyTerms"]


def test_c04_db_error_returns_pure_baseline_never_mixed(monkeypatch):
    class _BrokenCur:
        def execute(self, sql, params=()):
            s = " ".join(sql.split())
            if "to_regclass" in s:
                return
            if "FROM ai_strategy_version" in s:
                return
            raise RuntimeError("transient db disconnect")

        def fetchone(self):
            return {
                "s_rel": "ai_strategy_version",
                "tv_rel": "ai_taxonomy_version",
                "id": 9,
                "version_no": "v9",
                "params": {"titleWeight": 19},
            }

    @contextmanager
    def fake_cur():
        yield _BrokenCur()

    monkeypatch.setattr("db.get_cursor", fake_cur)
    snap = strategy_runtime.resolve_active_strategy_snapshot()
    assert snap["source"] == "baseline_fallback"
    assert snap["strategyVersion"] == "baseline-v1"
    assert snap["taxonomyVersion"] == "baseline-v1"
    assert snap["strategyParams"]["titleWeight"] == 5
    assert snap["taxonomyTerms"] == {}


def test_c05_c06_taxonomy_publish_conflict_diff_and_rollback(monkeypatch):
    state = {
        "terms": [
            {
                "id": 1,
                "standard_term": "人工智能",
                "category": "新一代信息技术",
                "relation_type": "synonym",
                "synonyms": ["AI"],
                "related_terms": [],
                "en_abbr": "AI",
                "en_name": "Artificial Intelligence",
            }
        ],
        "versions": [
            {
                "id": 10,
                "version_no": "tax-v1",
                "status": "published",
                "terms_snapshot": [{"standardTerm": "机器人", "synonyms": ["具身智能"]}],
                "content_hash": "oldhash",
                "change_reason": "init",
                "published_by": 1,
                "published_at": datetime.now(UTC),
                "created_at": datetime.now(UTC),
            }
        ],
    }

    class _TaxCur:
        def __init__(self):
            self._one = None
            self._all = []

        def execute(self, sql, params=()):
            s = " ".join(sql.split())
            self._one = None
            self._all = []
            if "pg_advisory_xact_lock" in s:
                return
            if "to_regclass('ai_taxonomy_version')" in s:
                self._one = {"rel": "ai_taxonomy_version"}
            elif "FROM ai_taxonomy_term" in s:
                self._all = state["terms"]
            elif "SELECT version_no FROM ai_taxonomy_version WHERE status = 'published'" in s:
                pub = next((v for v in state["versions"] if v["status"] == "published"), None)
                self._one = {"version_no": pub["version_no"]} if pub else None
            elif "SELECT version_no, terms_snapshot FROM ai_taxonomy_version WHERE status='published'" in s:
                pub = next((v for v in state["versions"] if v["status"] == "published"), None)
                self._one = pub
            elif "UPDATE ai_taxonomy_version SET status = 'retired'" in s:
                for v in state["versions"]:
                    if v["status"] == "published":
                        v["status"] = "retired"
            elif "INSERT INTO ai_taxonomy_version" in s:
                ver_no, snap_json, c_hash, reason, _, _ = params
                new_v = {
                    "id": 11,
                    "version_no": ver_no,
                    "status": "published",
                    "terms_snapshot": snap_json.adapted,
                    "content_hash": c_hash,
                    "change_reason": reason,
                    "published_by": 1,
                    "published_at": datetime.now(UTC),
                    "created_at": datetime.now(UTC),
                }
                state["versions"].append(new_v)
                self._one = new_v
            elif (
                "SELECT id, version_no, status, terms_snapshot, content_hash FROM ai_taxonomy_version WHERE id = %s"
                in s
            ):
                vid = int(params[0])
                self._one = next((v for v in state["versions"] if v["id"] == vid), None)
            elif "UPDATE ai_taxonomy_version SET status = 'published'" in s:
                vid = int(params[1])
                for v in state["versions"]:
                    if v["id"] == vid:
                        v["status"] = "published"

        def fetchone(self):
            return self._one

        def fetchall(self):
            return self._all

    @contextmanager
    def fake_cur(commit=False):
        yield _TaxCur()

    monkeypatch.setattr(ops_service, "get_cursor", fake_cur)
    monkeypatch.setattr(ops_service, "audit_record", lambda *a, **kw: None)

    diff = ops_service.diff_taxonomy_draft_vs_published()
    assert diff["hasChanges"] is True
    assert "人工智能" in diff["added"]
    assert "机器人" in diff["removed"]

    with patch("modules.recommendation_ops.ops_service.require_admin_step_up", return_value={"id": "g1"}):
        with pytest.raises(BizError) as e_conf:
            ops_service.publish_taxonomy_version({"userId": 1}, "pub", expected_active_version="tax-v0")
        assert e_conf.value.http_status == 409

        pub_res = ops_service.publish_taxonomy_version({"userId": 1}, "pub", expected_active_version="tax-v1")
        assert pub_res["contentHash"]
        assert pub_res["termCount"] == 1

        rb_res = ops_service.rollback_taxonomy_version({"userId": 1}, 10, "rollback")
        assert rb_res["versionNo"] == "tax-v1"
        assert next(v for v in state["versions"] if v["id"] == 10)["status"] == "published"
