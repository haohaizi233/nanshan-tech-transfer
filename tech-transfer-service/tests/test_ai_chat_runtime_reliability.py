"""Phase P3-R R1/R2：Chat Worker 运行时可靠性与 AI 对话错误分类回归。

对应缺陷（见 docs/engineering/phase-p3-r/00-runtime-incident-analysis.md）：
- CF-4/R1.1：watchdog.sh / start_services.sh 未管理 run_ai_chat_worker.py / run_ai_worker.py
- CF-5/R1.6：chat_runs.health_status() 心跳新鲜度硬编码 15 秒，与 AI_CHAT_REAP_SECONDS 失配
- R1.6：Worker 主循环中单个 Future / 房务（reap/heartbeat）异常会终止整个 Worker
- CF-2/R2.7：Agent error 事件的结构化原因（agentReason）被丢弃，全部降级为通用「结果未知」
"""

import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


class _FakeCursor:
    def __init__(self, row=None):
        self.calls = []
        self._row = row or {"workers": 1, "ready": 1}

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def fetchone(self):
        return self._row


class _FakeContext:
    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self._cursor

    def __exit__(self, *_args):
        return False


# ── R1.6：Worker 健康误判 ──────────────────────────────────────────


def test_health_status_heartbeat_freshness_follows_reap_configuration():
    """心跳新鲜度阈值必须由 AI_CHAT_REAP_SECONDS/LEASE 推导，不允许硬编码 15 秒。"""
    from modules.ai import chat_runs

    cursor = _FakeCursor()
    with (
        patch.object(chat_runs, "get_cursor", return_value=_FakeContext(cursor)),
        patch.object(chat_runs.settings, "AI_CHAT_REAP_SECONDS", 30),
        patch.object(chat_runs.settings, "AI_CHAT_LEASE_SECONDS", 60),
    ):
        status = chat_runs.health_status()
    assert status["database"] is True and status["worker"] is True and status["agent"] is True
    sql, params = cursor.calls[0]
    assert "15 seconds" not in sql, "心跳新鲜度不得继续硬编码 15 秒"
    fresh_seconds = params[0]
    # 心跳写入周期 30s，健康过期阈值必须显著更长（≥2 个周期）
    assert fresh_seconds >= 30 * 2


def test_health_status_default_threshold_is_three_reap_periods():
    from modules.ai import chat_runs

    cursor = _FakeCursor()
    with patch.object(chat_runs, "get_cursor", return_value=_FakeContext(cursor)):
        chat_runs.health_status()
    _sql, params = cursor.calls[0]
    assert params[0] == max(chat_runs.settings.AI_CHAT_REAP_SECONDS * 3, 15)


# ── R1.6：Worker 主循环异常隔离 ────────────────────────────────────


def test_worker_survives_housekeeping_failures_and_keeps_heartbeat():
    """reap_runs 数据库抖动不得终止 Worker；心跳与领取继续进行。"""
    from tools import run_ai_chat_worker as worker

    heartbeat = MagicMock()

    def flaky_reap():
        raise RuntimeError("db blip")

    with (
        patch("sys.argv", ["worker", "--once"]),
        patch.object(worker.chat_runs, "configuration_ready", return_value=True),
        patch.object(worker.chat_runs, "reap_runs", side_effect=flaky_reap),
        patch.object(worker.chat_runs, "heartbeat_worker", heartbeat),
        patch.object(worker.chat_runs, "claim_one", return_value=None),
        patch.object(worker, "probe_agent", return_value=True),
        patch.object(worker, "get_cursor", return_value=MagicMock()),
        patch.object(worker, "close_pool"),
        patch.object(worker.signal, "signal"),
    ):
        assert worker.main() == 0
    heartbeat.assert_called_once()


def test_worker_future_crash_is_reported_not_fatal():
    """单个执行 Future 抛异常不得杀死主循环，且 --once 汇报失败。"""
    from tools import run_ai_chat_worker as worker

    with (
        patch("sys.argv", ["worker", "--once"]),
        patch.object(worker.chat_runs, "configuration_ready", return_value=True),
        patch.object(worker.chat_runs, "reap_runs"),
        patch.object(worker.chat_runs, "heartbeat_worker"),
        patch.object(worker.chat_runs, "claim_one", return_value={"execution_id": "exec"}),
        patch.object(worker, "probe_agent", return_value=True),
        patch.object(worker, "get_cursor", return_value=MagicMock()),
        patch.object(worker, "execute_run", side_effect=RuntimeError("boom")),
        patch.object(worker, "close_pool"),
        patch.object(worker.signal, "signal"),
    ):
        assert worker.main() == 1


def test_worker_heartbeat_failure_does_not_block_claiming():
    from tools import run_ai_chat_worker as worker

    with (
        patch("sys.argv", ["worker", "--once"]),
        patch.object(worker.chat_runs, "configuration_ready", return_value=True),
        patch.object(worker.chat_runs, "reap_runs"),
        patch.object(worker.chat_runs, "heartbeat_worker", side_effect=RuntimeError("db down")),
        patch.object(worker.chat_runs, "claim_one", return_value=None) as claim,
        patch.object(worker, "probe_agent", return_value=False),
        patch.object(worker, "get_cursor", return_value=MagicMock()),
        patch.object(worker, "close_pool"),
        patch.object(worker.signal, "signal"),
    ):
        assert worker.main() == 0
    claim.assert_called_once()


# ── R1.1/R1.5：部署脚本统一服务清单 ────────────────────────────────


@pytest.mark.parametrize("script", ["watchdog.sh", "start_services.sh"])
def test_deploy_scripts_manage_chat_and_evaluation_workers(script):
    text = (REPO_ROOT / script).read_text(encoding="utf-8")
    assert "run_ai_chat_worker" in text, f"{script} 必须管理 AI Chat Worker"
    assert "run_ai_worker" in text, f"{script} 必须管理 AI Evaluation Worker（独立于 Chat Worker）"


def test_deploy_service_registry_declares_unified_service_list():
    text = (REPO_ROOT / "watchdog.sh").read_text(encoding="utf-8")
    for name in ("tech-transfer-api", "ai-agent", "ai-chat-worker", "ai-evaluation-worker"):
        assert name in text, f"统一服务清单缺少 {name}"


# ── R2.7：内部流错误原因透传 ───────────────────────────────────────


def _stream_bytes(*events):
    return b"".join(
        (json.dumps({"type": kind, "executionId": "exec", **values}) + "\n").encode() for kind, values in events
    )


def test_consume_stream_preserves_agent_error_reason():
    from modules.ai.chat_runner import StreamError, consume_stream

    raw = _stream_bytes(("error", {"reason": "database_unavailable", "message": "数据库暂时繁忙，请稍后重试。"}))
    with pytest.raises(StreamError) as captured:
        consume_stream(io.BytesIO(raw), "exec", 100, lambda *args: None, clock=lambda: 1)
    assert captured.value.reason == "database_unavailable"


def test_consume_stream_unknown_error_reason_falls_back_to_execution_error():
    from modules.ai.chat_runner import StreamError, consume_stream

    raw = _stream_bytes(("error", {"reason": "execution_failed"}))
    with pytest.raises(StreamError) as captured:
        consume_stream(io.BytesIO(raw), "exec", 100, lambda *args: None, clock=lambda: 1)
    assert captured.value.reason in ("execution_failed", "execution_error")


def _sample_run():
    return {
        "id": 9,
        "user_id": 7,
        "turn_id": "turn-1",
        "execution_id": "exec",
        "user_message": "hello",
        "context_snapshot": {},
        "generation": 0,
        "execution_deadline": datetime.now(UTC) + timedelta(seconds=30),
    }


def test_execute_run_maps_agent_reason_to_structured_failure():
    from modules.ai.chat_runner import StreamError, execute_run

    with (
        patch(
            "modules.ai.chat_runner.post_agent",
            side_effect=StreamError("agent error", reason="database_unavailable"),
        ),
        patch("modules.ai.chat_runner.chat_runs.finish_run", return_value=True) as finish,
    ):
        assert execute_run(_sample_run()) == "failed"
    kwargs = finish.call_args.kwargs
    assert kwargs["error_reason"] == "knowledge_unavailable"
    assert "知识检索" in kwargs["error"]
    assert "结果未知" not in kwargs["error"]


def test_execute_run_maps_stream_deadline_to_timeout():
    from modules.ai.chat_runner import StreamError, execute_run

    with (
        patch("modules.ai.chat_runner.post_agent", side_effect=StreamError("execution deadline", reason="timeout")),
        patch("modules.ai.chat_runner.chat_runs.finish_run", return_value=True) as finish,
    ):
        assert execute_run(_sample_run()) == "failed"
    kwargs = finish.call_args.kwargs
    assert kwargs["error_reason"] == "timeout"
    assert "超时" in kwargs["error"]


def test_execute_run_maps_network_failure_to_agent_unavailable():
    import urllib.error

    from modules.ai.chat_runner import execute_run

    with (
        patch("modules.ai.chat_runner.post_agent", side_effect=urllib.error.URLError("refused")),
        patch("modules.ai.chat_runner.chat_runs.finish_run", return_value=True) as finish,
    ):
        assert execute_run(_sample_run()) == "failed"
    assert finish.call_args.kwargs["error_reason"] == "agent_unavailable"


def test_execute_run_unexpected_exception_keeps_legacy_generic_message():
    from modules.ai.chat_runner import execute_run

    with (
        patch("modules.ai.chat_runner.post_agent", side_effect=ValueError("boom")),
        patch("modules.ai.chat_runner.chat_runs.finish_run", return_value=True) as finish,
    ):
        assert execute_run(_sample_run()) == "failed"
    kwargs = finish.call_args.kwargs
    assert kwargs["error_reason"] == "execution_error"
    assert kwargs["error"] == "本轮执行已中断，结果未知，请重新发起提问"


# ── R2.5/R2.8：失败终态结构化错误码 ────────────────────────────────


@pytest.mark.parametrize(
    "reason,code,status",
    [
        ("knowledge_unavailable", "TT_AI_50302", 503),
        ("llm_unavailable", "TT_AI_50201", 502),
        ("timeout", "TT_AI_50401", 504),
        ("expired", "TT_AI_50402", 504),
        ("protocol_error", "TT_AI_50001", 502),
        ("agent_unavailable", "TT_AI_50301", 503),
        ("execution_error", "TT_AI_50301", 503),
        ("unknown_reason", "TT_AI_50301", 503),
    ],
)
def test_failure_reason_catalog_maps_structured_codes(reason, code, status):
    from modules.ai import chat_runs

    mapped_code, mapped_status = chat_runs.error_outcome(reason)[:2]
    assert (mapped_code, mapped_status) == (code, status)


def test_finish_run_persists_structured_code_for_failure():
    """_fail_locked 必须按原因写入结构化 error_code，而不是固定 TT_AI_50301。"""
    from modules.ai import chat_runs

    cursor = MagicMock()
    cursor.fetchone.side_effect = [{"id": 1}, {"id": 2}, {"id": 9}]
    run = dict(_sample_run())
    with (
        patch.object(chat_runs, "_lock_session", return_value=0),
        patch.object(chat_runs, "get_cursor", return_value=_FakeContext(cursor)),
    ):
        assert (
            chat_runs._fail_locked(cursor, run, "知识检索服务暂时不可用，请稍后重试。", "knowledge_unavailable") is None
        )
    updates = [call.args for call in cursor.execute.call_args_list if "UPDATE ai_chat_turn" in call.args[0]]
    assert updates, "必须写出终态 UPDATE"
    assert "TT_AI_50302" in updates[0][1]


# ── R2：Lease/CAS 不变量护栏（禁止绕过 Lease/CAS） ─────────────────


def test_claim_and_completion_keep_lease_and_cas_invariants():
    """领取必须走 SKIP LOCKED + Execution Slot 租约；终态写入必须走 _OWNER_PREDICATE CAS。"""
    from modules.ai import chat_runs

    source = Path(chat_runs.__file__).read_text(encoding="utf-8")
    # 1) 领取排队任务时会话行必须 SKIP LOCKED（多 Worker 不得互相踩踏）
    assert "FOR UPDATE OF s SKIP LOCKED" in source, "claim 必须对会话行 SKIP LOCKED 加锁"
    # 2) Execution Slot 租约领取必须 SKIP LOCKED
    assert "FOR UPDATE SKIP LOCKED" in source, "Execution Slot 租约领取必须 SKIP LOCKED"
    # 3) _OWNER_PREDICATE 必须同时限定 user_id/generation/execution_id/running 态
    for fragment in ("user_id = %s", "generation = %s", "execution_id = %s", "status = 'running'"):
        assert fragment in chat_runs._OWNER_PREDICATE, f"_OWNER_PREDICATE 缺少 {fragment}"
    # 4) 终态路径（成功/失败/账号变化）必须复用 _OWNER_PREDICATE，不得裸 UPDATE
    assert source.count("_OWNER_PREDICATE") >= 3, "finish/fail 等终态路径必须复用 _OWNER_PREDICATE"


def test_finish_run_success_applies_owner_predicate_and_releases_slot():
    """成功终态：UPDATE 必须拼接 _OWNER_PREDICATE，且释放 Execution Slot。"""
    from modules.ai import chat_runs

    cursor = MagicMock()
    # fetchone 序列：_owned_run 行 → slot 存活 → 用户存活 → 消息id×2 → 终态 RETURNING
    cursor.fetchone.side_effect = [dict(_sample_run()), {"id": 1}, {"id": 1}, {"id": 1}, {"id": 2}, {"id": 9}]
    run = dict(_sample_run())
    with (
        patch.object(chat_runs, "_lock_session", return_value=0),
        patch.object(chat_runs, "get_cursor", return_value=_FakeContext(cursor)),
    ):
        assert chat_runs.finish_run(run, result={"success": True, "message": "ok", "data": []}) is True
    updates = [call.args for call in cursor.execute.call_args_list if "UPDATE ai_chat_turn" in call.args[0]]
    assert updates, "成功终态必须写出 UPDATE"
    sql, params = updates[0]
    assert "status = 'succeeded'" in sql
    assert "AND user_id = %s" in sql and "status = 'running'" in sql, "终态 UPDATE 必须拼接 _OWNER_PREDICATE"
    assert tuple(params[-3:]) == (run["user_id"], run["generation"], run["execution_id"])
    slot_updates = [call.args for call in cursor.execute.call_args_list if "ai_chat_execution_slot" in call.args[0]]
    assert slot_updates, "终态必须释放 Execution Slot"
    assert "execution_id = NULL" in slot_updates[-1][0]
