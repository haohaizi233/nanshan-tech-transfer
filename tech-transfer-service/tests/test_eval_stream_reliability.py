"""R5 评价 SSE 流式总线可靠性测试（测试先行：先复现缺陷，再修复转绿）。

覆盖任务书 R5.1 游标缺陷 / R5.2 Lua 原子执行权 / R5.3 失败路径 / R5.4 长序列与并发矩阵：
  - 长序列 1/511/512/513/1024/4096 事件完整交付（慢消费者窗口恢复 + 快消费者零缺口）
  - 超过 LTRIM 窗口后消费者仍可继续读取（旧实现 512 事件后永久卡死）
  - 窗口丢失可检测（gap_count / snapshot 重同步）
  - 终态事件不因裁剪永久丢失（迟到订阅可取回 terminal）
  - open() 不允许旧执行者重置围栏；新版本执行者可接管；接管后旧执行者写入被拦截
  - _fail 仅在数据库状态转换成功后广播终态，且携带 execution_id
  - SSE API 收到总线 terminal 后必须核对数据库真实状态
"""

from __future__ import annotations

import os
import threading
import time
from unittest.mock import MagicMock, patch

import pytest

from modules.ai import eval_stream

REDIS_URL = os.getenv("AI_STREAM_REDIS_URL") or os.getenv("SMS_TEST_REDIS_URL") or "redis://127.0.0.1:6379/15"


def _redis_reachable(url: str) -> bool:
    try:
        import redis

        client = redis.Redis.from_url(url, protocol=2, decode_responses=True, socket_connect_timeout=1.0)
        return bool(client.ping())
    except Exception:
        return False


needs_redis = pytest.mark.skipif(not _redis_reachable(REDIS_URL), reason="需要本地 Redis 运行")


def _collect(sub, deadline: float = 30.0, stop_at_terminal: bool = True):
    """消费订阅流并重建全文（snapshot 覆盖 / content_delta 追加）。"""
    text = sub.text
    terminal = None
    events = []
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        ev = sub.get(timeout=0.5)
        if ev is None:
            if terminal is not None:
                break
            continue
        events.append(ev)
        if ev["type"] == "content_delta":
            text += ev["text"]
        elif ev["type"] == "snapshot":
            text = ev["text"]
        elif ev["type"] == "terminal":
            terminal = ev
            if stop_at_terminal:
                break
    return text, terminal, events


def _expected_text(n: int) -> str:
    return "".join(f"片段{i};" for i in range(n))


class _FlakyRedis:
    """包装真实 Redis 客户端：按调用序号 / 按写入 op 注入确定性故障（回归取证用）。"""

    def __init__(self, inner, *, eval_fail=(), lrange_fail=(), fail_ops=()):
        self._inner = inner
        self._eval_fail = set(eval_fail)
        self._lrange_fail = set(lrange_fail)
        self._fail_ops = set(fail_ops)
        self.eval_calls = 0
        self.lrange_calls = 0

    def eval(self, *args, **kwargs):
        self.eval_calls += 1
        op = args[6] if len(args) > 6 else None
        if self.eval_calls in self._eval_fail or op in self._fail_ops:
            raise ConnectionError("simulated transient redis failure")
        return self._inner.eval(*args, **kwargs)

    def lrange(self, *args, **kwargs):
        self.lrange_calls += 1
        if self.lrange_calls in self._lrange_fail:
            raise ConnectionError("simulated transient redis failure")
        return self._inner.lrange(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._inner, name)


# ── R5.1/R5.4 长序列：超过 LTRIM 窗口仍完整交付 ─────────────────────────


@needs_redis
@pytest.mark.parametrize("n", [1, 511, 512, 513, 1024, 4096])
def test_long_sequence_slow_consumer_recovers_full_text(monkeypatch, n):
    """生产者一口气推 n 条后消费者才开始读（订阅者慢于生产者）：全文可恢复 + 终态不丢。"""
    monkeypatch.setenv("AI_STREAM_REDIS_URL", REDIS_URL)
    task_id = 990300 + n
    eval_stream.clear(task_id)
    sub = eval_stream.subscribe(task_id)
    try:
        assert eval_stream.open(task_id, execution_id="v1") is True
        for i in range(n):
            assert eval_stream.push_delta(task_id, f"片段{i};", execution_id="v1") is True
        assert eval_stream.finish(task_id, "succeeded", execution_id="v1") is True

        text, terminal, events = _collect(sub, deadline=60.0)
        assert text == _expected_text(n), f"n={n} 全文不一致（截断/丢失/重复）"
        assert terminal == {"type": "terminal", "status": "succeeded"}
        if n > 512:
            # 超出窗口的部分必须以「窗口丢失可检测」的方式恢复（snapshot 重同步）
            assert sub.gap_count >= 1, f"n={n} 超窗未检测到窗口丢失"
            assert any(e["type"] == "snapshot" for e in events), f"n={n} 缺少 snapshot 重同步"
    finally:
        sub.close()
        eval_stream.clear(task_id)


@needs_redis
@pytest.mark.parametrize("n", [513, 1024])
def test_long_sequence_fast_consumer_zero_gap(monkeypatch, n):
    """逐条推送逐条消费（订阅者快于生产者）：越过裁剪窗口仍零缺口、顺序一致。"""
    monkeypatch.setenv("AI_STREAM_REDIS_URL", REDIS_URL)
    task_id = 990400 + n
    eval_stream.clear(task_id)
    sub = eval_stream.subscribe(task_id)
    try:
        assert eval_stream.open(task_id, execution_id="v1") is True
        for i in range(n):
            assert eval_stream.push_delta(task_id, f"片段{i};", execution_id="v1") is True
            ev = sub.get(timeout=2.0)
            assert ev is not None, f"i={i} 消费者卡死（游标失效）"
            assert ev["type"] == "content_delta", f"i={i} 事件类型异常: {ev}"
            assert ev["text"] == f"片段{i};"
        assert eval_stream.finish(task_id, "succeeded", execution_id="v1") is True
        terminal = sub.get(timeout=2.0)
        assert terminal == {"type": "terminal", "status": "succeeded"}
        assert sub.gap_count == 0
    finally:
        sub.close()
        eval_stream.clear(task_id)


@needs_redis
def test_window_loss_is_detectable(monkeypatch):
    """窗口丢失必须可被消费者检测（不静默丢内容）。"""
    monkeypatch.setenv("AI_STREAM_REDIS_URL", REDIS_URL)
    task_id = 990501
    eval_stream.clear(task_id)
    sub = eval_stream.subscribe(task_id)
    try:
        eval_stream.open(task_id, execution_id="v1")
        # 先消费前 10 条（建立游标），再灌入 600 条制造窗口截断
        for i in range(10):
            eval_stream.push_delta(task_id, f"片段{i};", execution_id="v1")
        for i in range(10, 610):
            eval_stream.push_delta(task_id, f"片段{i};", execution_id="v1")
        eval_stream.finish(task_id, "succeeded", execution_id="v1")
        text, terminal, _events = _collect(sub, deadline=30.0)
        assert terminal is not None
        assert sub.gap_count >= 1
        # 检测到丢失后必须经 snapshot 恢复完整内容，不得静默截断
        assert text == _expected_text(610)
    finally:
        sub.close()
        eval_stream.clear(task_id)


@needs_redis
def test_terminal_survives_window_trim_for_late_subscriber(monkeypatch):
    """终态事件不会因裁剪永久丢失：迟到订阅必须拿回 terminal 与完整快照。"""
    monkeypatch.setenv("AI_STREAM_REDIS_URL", REDIS_URL)
    task_id = 990502
    eval_stream.clear(task_id)
    try:
        eval_stream.open(task_id, execution_id="v1")
        for i in range(700):
            eval_stream.push_delta(task_id, f"片段{i};", execution_id="v1")
        assert eval_stream.finish(task_id, "succeeded", execution_id="v1") is True
        sub = eval_stream.subscribe(task_id)  # 终态后才订阅
        try:
            assert sub.text == _expected_text(700)
            ev = sub.get(timeout=2.0)
            assert ev == {"type": "terminal", "status": "succeeded"}
        finally:
            sub.close()
    finally:
        eval_stream.clear(task_id)


# ── R5.2 执行权围栏（Lua 原子语义） ─────────────────────────────────────


@needs_redis
def test_open_old_execution_cannot_reset_fence(monkeypatch):
    """open(task_id, old_execution_id) 不得重置围栏（旧执行者不能夺回身份）。"""
    monkeypatch.setenv("AI_STREAM_REDIS_URL", REDIS_URL)
    task_id = 990503
    eval_stream.clear(task_id)
    sub = eval_stream.subscribe(task_id)
    try:
        assert eval_stream.open(task_id, execution_id="v3") is True
        assert eval_stream.open(task_id, execution_id="v1") is False, "旧执行者 open 重置了围栏"
        # 围栏仍属 v3：v1 写入被拒，v3 写入放行
        assert eval_stream.push_delta(task_id, "脏数据", execution_id="v1") is False
        assert eval_stream.push_delta(task_id, "合法数据", execution_id="v3") is True
        assert eval_stream.finish(task_id, "failed", execution_id="v1") is False
        assert eval_stream.finish(task_id, "succeeded", execution_id="v3") is True
        text, terminal, _ = _collect(sub, deadline=10.0)
        assert text == "合法数据"
        assert terminal == {"type": "terminal", "status": "succeeded"}
    finally:
        sub.close()
        eval_stream.clear(task_id)


@needs_redis
def test_newer_execution_takes_over_then_stale_writer_blocked(monkeypatch):
    """任务书场景：旧 Worker 校验通过 → 新 Worker 接管 → 旧 Worker 恢复 → 继续写入必须被拦。"""
    monkeypatch.setenv("AI_STREAM_REDIS_URL", REDIS_URL)
    task_id = 990504
    eval_stream.clear(task_id)
    sub = eval_stream.subscribe(task_id)
    try:
        assert eval_stream.open(task_id, execution_id="v1") is True
        assert eval_stream.push_delta(task_id, "旧Worker首轮", execution_id="v1") is True
        # 新 Worker 凭更高版本接管
        assert eval_stream.open(task_id, execution_id="v2") is True
        assert eval_stream.push_delta(task_id, "新Worker内容", execution_id="v2") is True
        # 旧 Worker「恢复」后继续写入 / 终态：全部拦截
        assert eval_stream.push_delta(task_id, "旧Worker迟到增量", execution_id="v1") is False
        assert eval_stream.finish(task_id, "succeeded", execution_id="v1") is False
        assert eval_stream.push_delta(task_id, "新Worker收尾", execution_id="v2") is True
        assert eval_stream.finish(task_id, "succeeded", execution_id="v2") is True
        text, terminal, _ = _collect(sub, deadline=10.0)
        assert text == "旧Worker首轮新Worker内容新Worker收尾"
        assert terminal == {"type": "terminal", "status": "succeeded"}
    finally:
        sub.close()
        eval_stream.clear(task_id)


@needs_redis
def test_concurrent_stale_writer_never_overwrites_after_takeover(monkeypatch):
    """并发压力：接管后旧执行者持续抢写，任何一条都不得混入。"""
    monkeypatch.setenv("AI_STREAM_REDIS_URL", REDIS_URL)
    task_id = 990505
    eval_stream.clear(task_id)
    sub = eval_stream.subscribe(task_id)
    errors = []

    def stale_writer():
        for i in range(50):
            try:
                eval_stream.push_delta(task_id, f"毒{i}", execution_id="v1")
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

    try:
        eval_stream.open(task_id, execution_id="v1")
        eval_stream.push_delta(task_id, "接管前", execution_id="v1")
        assert eval_stream.open(task_id, execution_id="v2") is True
        t = threading.Thread(target=stale_writer)
        t.start()
        for i in range(50):
            assert eval_stream.push_delta(task_id, f"新{i}", execution_id="v2") is True
        t.join(timeout=10)
        assert not errors
        assert eval_stream.finish(task_id, "succeeded", execution_id="v2") is True
        text, terminal, _ = _collect(sub, deadline=30.0)
        assert terminal == {"type": "terminal", "status": "succeeded"}
        assert "毒" not in text, "接管后旧执行者的写入混入了结果"
        assert text.startswith("接管前")
    finally:
        sub.close()
        eval_stream.clear(task_id)


@needs_redis
def test_finish_is_immutable_and_post_terminal_writes_dropped(monkeypatch):
    """终态不可逆：terminal 后任何增量/重复终态（含持合法身份者）一律丢弃。"""
    monkeypatch.setenv("AI_STREAM_REDIS_URL", REDIS_URL)
    task_id = 990506
    eval_stream.clear(task_id)
    try:
        eval_stream.open(task_id, execution_id="v1")
        assert eval_stream.finish(task_id, "failed", execution_id="v1") is True
        assert eval_stream.finish(task_id, "succeeded", execution_id="v1") is False
        assert eval_stream.push_delta(task_id, "终态后", execution_id="v1") is False
        assert eval_stream.open(task_id, execution_id="v2") is False, "终态后 open 重开了频道"
    finally:
        eval_stream.clear(task_id)


# ── Redis TTL / 临时不可用 / 队列溢出 ───────────────────────────────────


@needs_redis
def test_stream_survives_key_expiry_mid_run(monkeypatch):
    """Redis TTL 到期（键被清除）后推送/终态仍可用，订阅端不悬挂、终态可达。"""
    monkeypatch.setenv("AI_STREAM_REDIS_URL", REDIS_URL)
    task_id = 990507
    eval_stream.clear(task_id)
    sub = eval_stream.subscribe(task_id)
    try:
        eval_stream.open(task_id, execution_id="v1")
        eval_stream.push_delta(task_id, "前段", execution_id="v1")
        # 模拟 TTL 到期：整组键消失
        import redis as _redis

        client = _redis.Redis.from_url(REDIS_URL, protocol=2, decode_responses=True)
        client.delete(
            eval_stream._list_key(task_id), eval_stream._meta_key(task_id), eval_stream._snapshot_key(task_id)
        )
        assert eval_stream.push_delta(task_id, "后段", execution_id="v1") is True
        assert eval_stream.finish(task_id, "succeeded", execution_id="v1") is True
        _, terminal, events = _collect(sub, deadline=10.0)
        assert terminal == {"type": "terminal", "status": "succeeded"}
        assert events, "TTL 到期后订阅端不得悬挂"
    finally:
        sub.close()
        eval_stream.clear(task_id)


def test_inprocess_subscriber_overflow_still_receives_terminal(monkeypatch):
    """进程内总线队列溢出（订阅者慢于生产者）：增量可丢，终态不得丢。"""
    monkeypatch.delenv("AI_STREAM_REDIS_URL", raising=False)
    monkeypatch.setattr(eval_stream, "_get_redis", lambda: None)
    task_id = 990508
    eval_stream.clear(task_id)
    sub = eval_stream.subscribe(task_id)
    try:
        eval_stream.open(task_id, execution_id="v1")
        for i in range(2000):
            eval_stream.push_delta(task_id, f"{i};", execution_id="v1")
        assert eval_stream.finish(task_id, "succeeded", execution_id="v1") is True
        # 队列已满（512），继续拉取直至看到终态
        terminal = None
        end = time.monotonic() + 5.0
        while time.monotonic() < end and terminal is None:
            ev = sub.get(timeout=0.2)
            if ev is not None and ev["type"] == "terminal":
                terminal = ev
        assert terminal == {"type": "terminal", "status": "succeeded"}, "队列溢出导致终态丢失"
    finally:
        sub.close()
        eval_stream.clear(task_id)


@needs_redis
def test_transient_write_failure_is_retried_and_loses_nothing(monkeypatch):
    """Redis 写入瞬时故障（连接抖动）：必须重试吸收，任何 delta 都不得静默丢失。"""
    monkeypatch.setenv("AI_STREAM_REDIS_URL", REDIS_URL)
    task_id = 990601
    eval_stream.clear(task_id)
    inner = eval_stream._get_redis()
    # subscribe 会先用掉 1 次 eval；第 4 次 eval（第 2 个 delta 的写入）注入连接故障
    flaky = _FlakyRedis(inner, eval_fail={4})
    monkeypatch.setattr(eval_stream, "_get_redis", lambda: flaky)
    sub = eval_stream.subscribe(task_id)
    try:
        assert eval_stream.open(task_id, execution_id="v1") is True
        for i in range(10):
            assert eval_stream.push_delta(task_id, f"片段{i};", execution_id="v1") is True
        assert eval_stream.finish(task_id, "succeeded", execution_id="v1") is True
        text, terminal, _events = _collect(sub, deadline=10.0)
        assert text == _expected_text(10), "瞬时写故障导致内容静默丢失"
        assert terminal == {"type": "terminal", "status": "succeeded"}
    finally:
        sub.close()
        eval_stream.clear(task_id)


@needs_redis
def test_transient_read_failure_does_not_kill_subscription(monkeypatch):
    """Redis 读取瞬时故障：订阅不得永久停摆（游标恢复、终态可达）。"""
    monkeypatch.setenv("AI_STREAM_REDIS_URL", REDIS_URL)
    task_id = 990602
    eval_stream.clear(task_id)
    inner = eval_stream._get_redis()
    flaky = _FlakyRedis(inner, lrange_fail={1})
    monkeypatch.setattr(eval_stream, "_get_redis", lambda: flaky)
    sub = eval_stream.subscribe(task_id)
    try:
        assert eval_stream.open(task_id, execution_id="v1") is True
        for i in range(5):
            assert eval_stream.push_delta(task_id, f"片段{i};", execution_id="v1") is True
        assert eval_stream.finish(task_id, "succeeded", execution_id="v1") is True
        text, terminal, _events = _collect(sub, deadline=10.0)
        assert text == _expected_text(5), "读故障后订阅未恢复"
        assert terminal == {"type": "terminal", "status": "succeeded"}, "读故障后终态丢失"
    finally:
        sub.close()
        eval_stream.clear(task_id)


@needs_redis
def test_finish_reports_failure_when_terminal_cannot_persist(monkeypatch):
    """终态写入持续失败：finish 必须如实报失败（不得谎报成功），meta 不留半截状态。"""
    monkeypatch.setenv("AI_STREAM_REDIS_URL", REDIS_URL)
    task_id = 990603
    eval_stream.clear(task_id)
    inner = eval_stream._get_redis()
    flaky = _FlakyRedis(inner, fail_ops={"terminal"})
    monkeypatch.setattr(eval_stream, "_get_redis", lambda: flaky)
    try:
        assert eval_stream.open(task_id, execution_id="v1") is True
        assert eval_stream.push_delta(task_id, "内容", execution_id="v1") is True
        assert eval_stream.finish(task_id, "succeeded", execution_id="v1") is False, "终态持久化失败时 finish 谎报成功"
        meta = inner.hgetall(eval_stream._meta_key(task_id))
        assert "terminal" not in meta, "终态写失败却留下了半截 meta 状态"
    finally:
        eval_stream.clear(task_id)


# ── R5.3 失败路径：DB 状态转换先行 + execution_id 携带 ───────────────────


def test_fail_broadcast_only_after_db_transition():
    """_fail：数据库未发生状态转换（rowcount=0）时不得广播 failed 终态。"""
    from modules.ai import worker

    cursor = MagicMock()
    cursor.rowcount = 0
    cursor.__enter__ = lambda s: cursor
    cursor.__exit__ = lambda s, *a: False
    with (
        patch.object(worker, "get_cursor", return_value=cursor),
        patch.object(worker.eval_stream, "finish") as mock_finish,
    ):
        worker._fail(7, "超时", execution_id="v3")
    mock_finish.assert_not_called()

    cursor2 = MagicMock()
    cursor2.rowcount = 1
    cursor2.__enter__ = lambda s: cursor2
    cursor2.__exit__ = lambda s, *a: False
    with (
        patch.object(worker, "get_cursor", return_value=cursor2),
        patch.object(worker.eval_stream, "finish") as mock_finish2,
    ):
        worker._fail(7, "超时", execution_id="v3")
    mock_finish2.assert_called_once_with(7, "failed", "v3")


def test_fail_requires_execution_identity():
    """R5.3：终态广播必须携带合法执行身份。"""
    from modules.ai import worker

    with pytest.raises(TypeError):
        worker._fail(7, "超时")  # 缺少 execution_id 不允许（位置参数唯一）


def test_sse_terminal_must_be_confirmed_by_database(monkeypatch):
    """SSE API 收到总线 terminal 后必须核对数据库真实状态，不得提前结束运行中的任务。"""
    from modules.ai import worker  # noqa: F401  (确保依赖模块加载)
    from routes import ai as ai_routes

    monkeypatch.delenv("AI_STREAM_REDIS_URL", raising=False)
    monkeypatch.setattr(eval_stream, "_get_redis", lambda: None)
    monkeypatch.setattr(ai_routes, "_SSE_MAX_SECONDS", 3.0)
    monkeypatch.setattr(ai_routes, "_SSE_POLL_SECONDS", 0.2)

    task_id = 990509
    eval_stream.clear(task_id)
    states = [
        {"status": "running", "progressStage": "生成中"},
        {"status": "running"},
        {"status": "succeeded", "result": {}},
    ]
    calls = {"n": 0}

    def fake_get(user_id, tid):
        idx = min(calls["n"], len(states) - 1)
        calls["n"] += 1
        return dict(states[idx])

    monkeypatch.setattr(ai_routes, "get_evaluation_task", fake_get)

    eval_stream.open(task_id, execution_id="v1")
    eval_stream.push_delta(task_id, "正文", execution_id="v1")
    eval_stream.finish(task_id, "succeeded", execution_id="v1")  # 总线宣称终态

    frames = []
    gen = ai_routes._evaluation_event_stream(1, task_id)
    try:
        for frame in gen:
            frames.append(frame)
            if b'"done"' in frame.encode("utf-8") if isinstance(frame, bytes) else '"done"' in frame:
                # done 只有在数据库确认终态后才允许出现；出现则继续验证其内容
                break
    finally:
        gen.close()
        eval_stream.clear(task_id)

    done_frames = [f for f in frames if '"done"' in f]
    assert done_frames, "数据库确认终态后应输出 done"
    # 关键断言：数据库仍 running 期间不得输出 done（第一个假状态就是 running，
    # 若实现不核对数据库，done 会携带 status=running 提前出现）
    for f in done_frames:
        assert '"status": "running"' not in f, f"未核对数据库的提前 done: {f}"
