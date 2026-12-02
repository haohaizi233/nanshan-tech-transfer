"""Phase P4-R Batch B 测试：策略不可变快照解析、并发发布锁、默认参数对齐与协议透传。"""

from __future__ import annotations

import pytest

from core.errors import BizError


def test_baseline_strategy_matches_agent_constants():
    from modules.recommendation_ops.ops_service import STRATEGY_PARAM_SPECS
    from modules.recommendation_ops.strategy_runtime import BASELINE_STRATEGY_PARAMS

    spec_defaults = {s["key"]: s["default"] for s in STRATEGY_PARAM_SPECS}
    assert spec_defaults["originalTermMultiplier"] == 3
    assert spec_defaults["titleWeight"] == 5
    assert spec_defaults["bodyWeight"] == 3
    assert BASELINE_STRATEGY_PARAMS["originalTermMultiplier"] == 3


def test_strategy_snapshot_reads_published_db_and_is_immutable(monkeypatch):
    from contextlib import contextmanager

    from modules.recommendation_ops import strategy_runtime

    state = {
        "published": {
            "id": 2,
            "version_no": "v2.0.0",
            "params": {"titleWeight": 2, "bodyWeight": 12, "defaultTopK": 3},
        },
        "taxonomy": [
            {"standard_term": "机器人", "synonyms": ["具身智能"], "related_terms": ["机械臂"], "en_abbr": "Robotics"}
        ],
    }

    class _Cur:
        def __init__(self):
            self._one = None
            self._all = []

        def execute(self, sql: str, params=()):
            s = " ".join(sql.split())
            self._one = None
            self._all = []
            if "to_regclass('ai_strategy_version')" in s:
                self._one = {"s_rel": "ai_strategy_version", "t_rel": "ai_taxonomy_term"}
            elif "FROM ai_strategy_version WHERE status = 'published'" in s:
                self._one = state["published"]
            elif "FROM ai_taxonomy_term WHERE enabled = TRUE" in s:
                self._all = state["taxonomy"]
            elif "to_regclass('ai_taxonomy_version')" in s:
                self._one = {"tv_rel": None}

        def fetchone(self):
            return self._one

        def fetchall(self):
            return self._all

    @contextmanager
    def fake_cur():
        yield _Cur()

    monkeypatch.setattr(strategy_runtime, "get_cursor", fake_cur)
    snap1 = strategy_runtime.resolve_active_strategy_snapshot()
    assert snap1["strategyVersion"] == "v2.0.0"
    assert snap1["strategyParams"]["titleWeight"] == 2
    assert snap1["strategyParams"]["bodyWeight"] == 12
    assert snap1["strategyParams"]["defaultTopK"] == 3
    assert "具身智能" in snap1["taxonomyTerms"]["机器人"]
    assert snap1["source"] == "published_db"

    # Mutating DB state after snapshot does not change snap1
    state["published"] = {"id": 3, "version_no": "v3.0.0", "params": {"titleWeight": 15, "bodyWeight": 1}}
    snap2 = strategy_runtime.resolve_active_strategy_snapshot()
    assert snap1["strategyVersion"] == "v2.0.0"
    assert snap2["strategyVersion"] == "v3.0.0"
    assert snap1["snapshotHash"] != snap2["snapshotHash"]


def test_publish_strategy_conflict_on_stale_expected_version(monkeypatch):
    from contextlib import contextmanager

    from modules.recommendation_ops import ops_service

    class _Cur:
        def __init__(self):
            self._one = None

        def execute(self, sql: str, params=()):
            s = " ".join(sql.split())
            self._one = None
            if "FROM ai_strategy_version WHERE id = %s" in s:
                self._one = {"id": 2, "version_no": "v2.0", "status": "draft", "params": {"titleWeight": 5}}
            elif "SELECT version_no FROM ai_strategy_version WHERE status = 'published'" in s:
                self._one = {"version_no": "v1.5"}

        def fetchone(self):
            return self._one

    @contextmanager
    def fake_cur(commit=False):
        yield _Cur()

    monkeypatch.setattr(ops_service, "get_cursor", fake_cur)
    with pytest.raises(BizError) as exc:
        ops_service.publish_strategy(
            {"userId": 1, "userNo": "SUPER1"},
            2,
            reason="publish",
            body={"expectedActiveVersion": "v1.0"},
        )
    assert exc.value.http_status == 409
