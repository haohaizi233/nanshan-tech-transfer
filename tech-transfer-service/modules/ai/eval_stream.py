"""AI 评估报告 SSE 流式总线（进程内 pub/sub + Redis List/PubSub 跨进程传输 + 迟到订阅回放）。

设计约定：
- 一切调用 best-effort：总线异常绝不打断评估主流程；
- 终态后增量直接丢弃，且终态不可逆；
- 若传入 execution_id，旧执行者（过期租约/版本号）产生的事件将被围栏拦截；
- 当配置了 `AI_STREAM_REDIS_URL` 或 `settings.REDIS_ENABLED=True` 且 Redis 可用时，
  通过 Redis List（`RPUSH` + `LTRIM` 有界窗口 + TTL 600s）+ `PUBLISH`/`SUBSCRIBE`
  支持独立 Worker 与 API 进程实时互通（兼容 Redis 3.x ~ 7.x，保留 List 方案不迁移 Streams）；
- Redis 不可用或未启用时自动回退至进程内总线 + DB 轮询兜底。

R5 游标与围栏模型（修复绝对 Offset 对 LTRIM 相对下标缺陷）：
- 每条事件携带单调递增的绝对序号 seq（HINCRBY，裁剪不重置），List 元素为
  `{"seq": N, "event": {...}}` 信封；
- meta 记录 task_id / execution_id / event_seq / first_retained_seq /
  last_event_seq / snapshot_version / terminal，与 List 写入、快照 APPEND、
  TTL、PUBLISH 在同一 Lua 脚本内原子完成（R5.2，消除 HGETALL→Pipeline TOCTOU）；
- 全文快照独立存放（`ai:eval:snapshot:{task_id}`，每条增量 APPEND），
  消费者窗口丢失时用快照整体重同步（可检测：gap_count）；
- open() 围栏：execution_id 形如 `v<N>`（随 ai_task.version 递增）时仅允许
  更高版本接管；旧执行者 open/写入/终态一律拦截，不允许重置围栏。
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import queue
import re
import threading
import time
from typing import Any

logger = logging.getLogger("nanshan.ai.eval_stream")

CHANNEL_TTL_SECONDS = 10 * 60
MAX_CHANNELS = 256
_SUB_QUEUE_MAX = 512
_REDIS_LIST_MAXLEN = 512
_TERMINAL_STATUSES = ("succeeded", "failed")

# Lua 原子写入（Redis 3.x 兼容命令集：HGET/HSET/HMSET/HINCRBY/RPUSH/LTRIM/LLEN/APPEND/EXPIRE/PUBLISH）
# KEYS: 1=meta 2=list 3=snapshot 4=notify
# ARGV: 1=op(open|delta|terminal) 2=execution_id 3=event_json 4=delta_text 5=ttl 6=maxlen 7=terminal_status 8=epoch
# 返回: {1, seq} 成功；{-1, 0} 已终态；{-2, 0} 围栏拒绝
_WRITE_LUA = """
local op = ARGV[1]
local exec = ARGV[2]
local terminal = redis.call('HGET', KEYS[1], 'terminal')
if terminal then
    return {-1, 0}
end
local function ver(id)
    local n = string.match(id or '', '^v(%d+)$')
    return n and tonumber(n) or nil
end
local cur = redis.call('HGET', KEYS[1], 'execution_id')
if cur and cur ~= '' and exec ~= '' and cur ~= exec then
    if op == 'open' then
        local cv, nv = ver(cur), ver(exec)
        if not (cv and nv and nv > cv) then
            return {-2, 0}
        end
    else
        return {-2, 0}
    end
end
if exec ~= '' and ((not cur or cur == '') or (op == 'open' and cur ~= exec)) then
    redis.call('HSET', KEYS[1], 'execution_id', exec)
end
-- 频道纪元：meta 首建时安装；TTL 到期/键被清后重建会得到新纪元，
-- 消费者据此检测 seq 重置（事件序号不因裁剪重置，但键整体消失属于新纪元）。
if not redis.call('HGET', KEYS[1], 'epoch') then
    redis.call('HSET', KEYS[1], 'epoch', ARGV[8])
end
local ttl = tonumber(ARGV[5])
if op == 'open' then
    redis.call('EXPIRE', KEYS[1], ttl)
    redis.call('EXPIRE', KEYS[2], ttl)
    redis.call('EXPIRE', KEYS[3], ttl)
    return {1, 0}
end
local maxlen = tonumber(ARGV[6])
local seq = redis.call('HINCRBY', KEYS[1], 'event_seq', 1)
redis.call('RPUSH', KEYS[2], string.format('{"seq":%d,"event":%s}', seq, ARGV[3]))
if op == 'delta' then
    redis.call('APPEND', KEYS[3], ARGV[4])
    redis.call('HSET', KEYS[1], 'snapshot_version', seq)
end
redis.call('LTRIM', KEYS[2], -maxlen, -1)
local len = redis.call('LLEN', KEYS[2])
redis.call('HMSET', KEYS[1], 'first_retained_seq', seq - len + 1, 'last_event_seq', seq)
if op == 'terminal' then
    redis.call('HSET', KEYS[1], 'terminal', ARGV[7])
end
redis.call('EXPIRE', KEYS[1], ttl)
redis.call('EXPIRE', KEYS[2], ttl)
redis.call('EXPIRE', KEYS[3], ttl)
redis.call('PUBLISH', KEYS[4], '1')
return {1, seq}
"""

# 原子读（订阅/重同步）：一次拿齐快照与元数据，消除读侧竞态
_READ_LUA = """
local snap = redis.call('GET', KEYS[3]) or ''
local meta = redis.call('HGETALL', KEYS[1])
local out = {snap}
-- HGETALL 返回扁平数组 {k1,v1,k2,v2,...}，须按下标步进 2（不能用 pairs）
for i = 1, #meta, 2 do
    out[#out + 1] = meta[i]
    out[#out + 1] = meta[i + 1]
end
return out
"""


def _list_key(task_id: int) -> str:
    return f"ai:eval:events:{task_id}"


def _meta_key(task_id: int) -> str:
    return f"ai:eval:meta:{task_id}"


def _snapshot_key(task_id: int) -> str:
    return f"ai:eval:snapshot:{task_id}"


def _pubsub_channel(task_id: int) -> str:
    return f"ai:eval:notify:{task_id}"


_redis_client: Any = None
_redis_client_url: str | None = None
_redis_client_lock = threading.Lock()


def _reset_redis(client: Any = None) -> None:
    """丢弃缓存的 Redis 客户端（写/读故障后重建连接，避免沿用坏连接）。"""
    global _redis_client, _redis_client_url
    with _redis_client_lock:
        if client is None or _redis_client is client:
            _redis_client = None
            _redis_client_url = None


def _get_redis() -> Any | None:
    """获取 Redis 客户端（进程级缓存单例；未启用或不可达时返回 None，自动回退进程内模式）。

    注意：禁止按调用创建客户端——每次新建 TCP 连接会在高频推送下耗尽临时端口，
    引发间歇性连接失败与事件静默丢失（R5 flaky 根因之一）。
    """
    global _redis_client, _redis_client_url
    url = os.getenv("AI_STREAM_REDIS_URL", "").strip()
    if not url:
        try:
            from config import settings

            if not getattr(settings, "REDIS_ENABLED", False):
                return None
            url = str(getattr(settings, "REDIS_URL", "") or "").strip()
        except Exception:
            return None
    if not url:
        return None
    with _redis_client_lock:
        if _redis_client is not None and _redis_client_url == url:
            return _redis_client
        try:
            import redis

            client = redis.Redis.from_url(
                url,
                protocol=2,
                decode_responses=True,
                socket_connect_timeout=1.0,
                socket_timeout=2.0,
                max_connections=16,
                health_check_interval=30,
            )
        except Exception:
            return None
        _redis_client = client
        _redis_client_url = url
        return client


def _version_num(execution_id: str | None) -> int | None:
    match = re.fullmatch(r"v(\d+)", execution_id or "")
    return int(match.group(1)) if match else None


def _may_rebind(current: str | None, new: str | None) -> bool:
    """open() 重绑围栏判定：仅允许 vN 序号更高者接管；其余情况禁止覆盖。"""
    if not new or not current or current == new:
        return True
    current_v = _version_num(current)
    new_v = _version_num(new)
    return current_v is not None and new_v is not None and new_v > current_v


class _Channel:
    __slots__ = ("execution_id", "redis_ok", "subs", "terminal", "text", "updated_at")

    def __init__(self) -> None:
        self.text = ""
        self.terminal: str | None = None
        self.execution_id: str | None = None
        self.subs: list[queue.Queue] = []
        self.updated_at = time.monotonic()
        # 该流的 Redis 传输是否曾健康写入过：
        # - 曾健康而后失败 = 流中途损坏 → 写入须如实报失败（禁止谎报成功）
        # - 从未成功 = Redis 整体不可用 → 优雅降级进程内总线（返回 True）
        self.redis_ok = False


class Subscription:
    """一个 SSE 订阅者：快照 + 增量（Redis 游标 / 进程内队列）。用完必须 close()。

    - ``text``：订阅时刻（含窗口丢失重同步后）的已生成全文快照；
    - ``gap_count``：检测到的窗口丢失次数（>0 说明发生过 LTRIM 截断/键过期重同步）；
    - 消费者一律拿到原始事件 dict（content_delta/terminal/snapshot），不携带内部序号。
    """

    def __init__(
        self,
        task_id: int,
        q: queue.Queue,
        snapshot: str,
        *,
        redis_client: Any = None,
        pubsub: Any = None,
        next_seq: int = 0,
        epoch: str | None = None,
    ) -> None:
        self._task_id = task_id
        self._q = q
        self._text = snapshot
        self._closed = False
        self._redis = redis_client
        self._pubsub = pubsub
        self._next_seq = next_seq
        self._epoch = epoch
        self._buffer: list[dict] = []
        self._terminal_delivered = False
        self._read_failures = 0
        self.gap_count = 0

    @property
    def text(self) -> str:
        """已生成全文快照（订阅时刻；窗口丢失重同步后同步更新）。"""
        return self._text

    def _atomic_read(self) -> tuple[str, dict]:
        raw = self._redis.eval(
            _READ_LUA, 3, _meta_key(self._task_id), _list_key(self._task_id), _snapshot_key(self._task_id)
        )
        snap = raw[0] if raw else ""
        meta = {}
        if raw and len(raw) > 1:
            for i in range(1, len(raw) - 1, 2):
                meta[raw[i]] = raw[i + 1]
        return snap, meta

    def _resync(self) -> None:
        """窗口丢失恢复：以独立快照整体重建全文，并推进游标到最后序号。"""
        self.gap_count += 1
        try:
            snap, meta = self._atomic_read()
        except Exception:
            logger.debug("eval stream resync failed task=%s", self._task_id)
            return
        self._text = snap or ""
        self._epoch = meta.get("epoch") or self._epoch
        self._buffer.append({"type": "snapshot", "text": self._text})
        self._next_seq = int(meta.get("last_event_seq") or 0) + 1
        terminal = meta.get("terminal")
        if terminal and not self._terminal_delivered:
            self._terminal_delivered = True
            self._buffer.append({"type": "terminal", "status": terminal})

    def _drain_redis_list(self) -> None:
        if self._redis is None:
            return
        entries = None
        epoch = None
        for attempt in (1, 2):
            try:
                entries = self._redis.lrange(_list_key(self._task_id), 0, -1)
                epoch = self._redis.hget(_meta_key(self._task_id), "epoch")
                self._read_failures = 0
                break
            except Exception:
                self._read_failures += 1
                logger.warning(
                    "eval stream redis read failed task=%s attempt=%s failures=%s",
                    self._task_id,
                    attempt,
                    self._read_failures,
                )
                if self._read_failures >= 3:
                    self._redis = None
                    return
                # 瞬时故障：重建连接后重试，订阅不得一击即死
                _reset_redis(self._redis)
                self._redis = _get_redis() or self._redis
        if entries is None:
            return
        # 纪元变化 = 键整体消失后重建（TTL 到期/运维清空）：seq 从头计数，
        # 必须走快照重同步而不是按旧游标跳过。首次观测（尚无纪元）直接采纳。
        if self._epoch is None:
            self._epoch = epoch
        elif epoch != self._epoch:
            self._resync()
            return
        got: list[dict] = []
        gap = False
        for raw in entries or []:
            try:
                obj = json.loads(raw)
                seq = obj.get("seq")
                ev = obj.get("event")
            except Exception:
                continue
            if not isinstance(ev, dict) or not isinstance(seq, int):
                continue
            if seq < self._next_seq:
                continue
            if seq > self._next_seq:
                gap = True
                break
            self._next_seq = seq + 1
            if ev.get("type") in ("content_delta", "terminal"):
                got.append(ev)
        if gap:
            # 有缺口：丢弃本次收集（缺口前的内容已全部进入快照），整体重同步
            self._resync()
            return
        for ev in got:
            if ev.get("type") == "terminal":
                if self._terminal_delivered:
                    continue
                self._terminal_delivered = True
            self._buffer.append(ev)

    def get(self, timeout: float = 0.5) -> dict | None:
        """取下一个事件；超时返回 None。"""
        if self._closed:
            return None

        if self._redis is not None:
            if self._buffer:
                return self._buffer.pop(0)
            self._drain_redis_list()
            if self._buffer:
                return self._buffer.pop(0)
            if self._pubsub is not None:
                with contextlib.suppress(Exception):
                    self._pubsub.get_message(ignore_subscribe_messages=True, timeout=max(0.05, timeout))
                self._drain_redis_list()
                if self._buffer:
                    return self._buffer.pop(0)
            return None

        try:
            return self._q.get_nowait()
        except queue.Empty:
            pass
        try:
            return self._q.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._pubsub is not None:
            with contextlib.suppress(Exception):
                self._pubsub.close()
            self._pubsub = None
        with _lock:
            ch = _channels.get(self._task_id)
            if ch is not None and self._q in ch.subs:
                ch.subs.remove(self._q)


_lock = threading.Lock()
_channels: dict[int, _Channel] = {}


def _gc_locked() -> None:
    now = time.monotonic()
    stale = [
        task_id
        for task_id, ch in _channels.items()
        if now - ch.updated_at > CHANNEL_TTL_SECONDS and (ch.terminal is not None or not ch.subs)
    ]
    for task_id in stale:
        _channels.pop(task_id, None)
    overflow = len(_channels) - MAX_CHANNELS
    if overflow > 0:
        oldest = sorted(_channels, key=lambda t: _channels[t].updated_at)[:overflow]
        for task_id in oldest:
            _channels.pop(task_id, None)


def _broadcast(ch: _Channel, event: dict) -> None:
    terminal = event.get("type") == "terminal"
    for q in list(ch.subs):
        try:
            q.put_nowait(event)
        except queue.Full:
            if terminal:
                # 终态事件不得因队列满而丢失：挤掉最旧的增量腾位置
                with contextlib.suppress(queue.Empty):
                    q.get_nowait()
                with contextlib.suppress(queue.Full):
                    q.put_nowait(event)
            else:
                logger.warning("ai eval stream subscriber queue full, frame dropped")


def _valid(task_id) -> bool:
    return isinstance(task_id, int) and task_id > 0


def _redis_write(
    r: Any, task_id: int, op: str, execution_id: str | None, event_json: str, delta_text: str, status: str = ""
) -> tuple[int, int]:
    import uuid

    return tuple(
        r.eval(
            _WRITE_LUA,
            4,
            _meta_key(task_id),
            _list_key(task_id),
            _snapshot_key(task_id),
            _pubsub_channel(task_id),
            op,
            execution_id or "",
            event_json,
            delta_text,
            CHANNEL_TTL_SECONDS,
            _REDIS_LIST_MAXLEN,
            status,
            uuid.uuid4().hex,  # 纪元令牌（仅在 meta 首建时安装）
        )
    )


def _redis_write_retry(
    task_id: int,
    op: str,
    execution_id: str | None,
    event_json: str,
    delta_text: str,
    status: str = "",
    attempts: int = 2,
) -> tuple[int, int] | None:
    """Redis 原子写入 + 瞬时故障重试（故障即重建连接）。

    - Redis 未启用时返回 None（调用方走进程内模式）；
    - 重试耗尽仍失败则抛出异常——调用方必须如实上报失败，
      绝不允许吞掉异常谎报成功（事件静默丢失即数据损坏）。
    """
    last: Exception | None = None
    r = _get_redis()
    for attempt in range(1, attempts + 1):
        if r is None:
            break
        try:
            return _redis_write(r, task_id, op, execution_id, event_json, delta_text, status)
        except Exception as exc:
            last = exc
            logger.warning(
                "eval stream redis write error task=%s op=%s attempt=%s/%s: %r", task_id, op, attempt, attempts, exc
            )
            _reset_redis(r)
            r = _get_redis()
    if last is not None:
        raise last
    return None


def open(task_id: int, execution_id: str | None = None) -> bool:
    """评估开始时打开频道（幂等；终态不可重置；旧执行者不得重置围栏）。"""
    if not _valid(task_id):
        return False
    # 进程内围栏预检（拒绝则不动 Redis，避免两套状态分叉）
    with _lock:
        ch = _channels.get(task_id)
        if ch is None:
            ch = _Channel()
            _channels[task_id] = ch
        if ch.terminal is not None:
            _gc_locked()
            return False
        if execution_id and not _may_rebind(ch.execution_id, execution_id):
            return False
        was_healthy = ch.redis_ok

    r = _get_redis()
    if r is not None:
        try:
            result = _redis_write_retry(task_id, "open", execution_id, "", "")
        except Exception:
            if was_healthy:
                logger.warning("eval stream redis open failed mid-stream task=%s (fence not persisted)", task_id)
                return False
            logger.warning("eval stream redis unavailable task=%s (degraded to in-process bus)", task_id)
        else:
            if result is not None:
                if result[0] != 1:
                    return False
                with _lock:
                    ch = _channels.get(task_id)
                    if ch is not None:
                        ch.redis_ok = True

    with _lock:
        ch = _channels.get(task_id)
        if ch is None:
            ch = _Channel()
            _channels[task_id] = ch
        if ch.terminal is not None:
            return False
        if execution_id and not _may_rebind(ch.execution_id, execution_id):
            return False
        if execution_id:
            ch.execution_id = execution_id
        ch.updated_at = time.monotonic()
        _gc_locked()
    return True


def push_delta(task_id: int, delta: str, execution_id: str | None = None) -> bool:
    """广播一段新增报告文字（LLM 增量）。"""
    if not _valid(task_id) or not delta:
        return False

    # 进程内围栏先判定（拒绝则不写 Redis，避免两套状态分叉）
    with _lock:
        ch = _channels.get(task_id)
        if ch is None:
            ch = _Channel()
            _channels[task_id] = ch
        if ch.terminal is not None:
            return False
        if execution_id and ch.execution_id and ch.execution_id != execution_id:
            return False
        was_healthy = ch.redis_ok

    midstream_failure = False
    r = _get_redis()
    if r is not None:
        payload = json.dumps({"type": "content_delta", "text": delta}, ensure_ascii=False)
        try:
            result = _redis_write_retry(task_id, "delta", execution_id, payload, delta)
        except Exception:
            if was_healthy:
                # 流已交付过 Redis 事件：本次丢失会造成订阅端静默缺口，如实报错
                logger.warning(
                    "eval stream redis push_delta failed mid-stream task=%s (delta NOT persisted to stream)", task_id
                )
                midstream_failure = True
            else:
                logger.warning("eval stream redis unavailable task=%s (degraded to in-process bus)", task_id)
        else:
            if result is not None:
                if result[0] != 1:
                    return False
                with _lock:
                    ch = _channels.get(task_id)
                    if ch is not None:
                        ch.redis_ok = True

    with _lock:
        ch = _channels.get(task_id)
        if ch is None:
            ch = _Channel()
            _channels[task_id] = ch
        if ch.terminal is not None:
            return False
        if execution_id and ch.execution_id and ch.execution_id != execution_id:
            return False
        ch.text += delta
        ch.updated_at = time.monotonic()
        _broadcast(ch, {"type": "content_delta", "text": delta})
        _gc_locked()
    return not midstream_failure


def finish(task_id: int, status: str, execution_id: str | None = None) -> bool:
    """落终态信号（succeeded/failed）。终态不可逆；终态广播必须携带合法执行身份。"""
    if not _valid(task_id) or status not in _TERMINAL_STATUSES:
        return False

    with _lock:
        ch = _channels.get(task_id)
        if ch is None:
            ch = _Channel()
            _channels[task_id] = ch
        if ch.terminal is not None:
            return False
        if execution_id and ch.execution_id and ch.execution_id != execution_id:
            return False
        was_healthy = ch.redis_ok

    midstream_failure = False
    r = _get_redis()
    if r is not None:
        payload = json.dumps({"type": "terminal", "status": status}, ensure_ascii=False)
        try:
            # 终态是关键路径：3 次尝试；仍失败必须如实报 False（DB 为最终权威兜底）
            result = _redis_write_retry(task_id, "terminal", execution_id, payload, "", status, attempts=3)
        except Exception:
            if was_healthy:
                logger.warning(
                    "eval stream redis finish failed mid-stream task=%s (terminal NOT persisted to stream)", task_id
                )
                midstream_failure = True
            else:
                logger.warning("eval stream redis unavailable task=%s (degraded to in-process bus)", task_id)
        else:
            if result is not None:
                if result[0] != 1:
                    return False
                with _lock:
                    ch = _channels.get(task_id)
                    if ch is not None:
                        ch.redis_ok = True

    with _lock:
        ch = _channels.get(task_id)
        if ch is None:
            ch = _Channel()
            _channels[task_id] = ch
        if ch.terminal is not None:
            return False
        if execution_id and ch.execution_id and ch.execution_id != execution_id:
            return False
        ch.terminal = status
        ch.updated_at = time.monotonic()
        _broadcast(ch, {"type": "terminal", "status": status})
        _gc_locked()
    return not midstream_failure


def subscribe(task_id: int) -> Subscription:
    """订阅指定任务的流式事件（原子快照 + Redis List 游标回放 + Pub/Sub 增量订阅）。"""
    if not _valid(task_id):
        raise ValueError("task_id must be a positive int")
    q: queue.Queue = queue.Queue(maxsize=_SUB_QUEUE_MAX)

    r = _get_redis()
    if r is not None:
        try:
            ps = r.pubsub(ignore_subscribe_messages=True)
            ps.subscribe(_pubsub_channel(task_id))
            raw = r.eval(_READ_LUA, 3, _meta_key(task_id), _list_key(task_id), _snapshot_key(task_id))
            snap = raw[0] if raw else ""
            meta = {}
            for i in range(1, len(raw) - 1, 2):
                meta[raw[i]] = raw[i + 1]
            sub = Subscription(
                task_id,
                q,
                snap or "",
                redis_client=r,
                pubsub=ps,
                next_seq=int(meta.get("last_event_seq") or 0) + 1,
                epoch=meta.get("epoch"),
            )
            terminal = meta.get("terminal")
            if terminal is not None:
                # Redis 模式下 get() 走缓冲区，初始终态必须入 buffer（q 仅进程内模式使用）
                sub._terminal_delivered = True
                sub._buffer.append({"type": "terminal", "status": terminal})
            return sub
        except Exception:
            logger.debug("redis subscribe fallback task=%s", task_id)

    with _lock:
        ch = _channels.get(task_id)
        if ch is None:
            ch = _Channel()
            _channels[task_id] = ch
        snapshot = ch.text
        terminal = ch.terminal
        ch.subs.append(q)
        ch.updated_at = time.monotonic()
    if terminal is not None:
        with contextlib.suppress(queue.Full):
            q.put_nowait({"type": "terminal", "status": terminal})
    return Subscription(task_id, q, snapshot)


def clear(task_id: int | None = None) -> None:
    """清空频道（仅测试/运维用途）。"""
    with _lock:
        if task_id is None:
            _channels.clear()
        else:
            _channels.pop(task_id, None)
    r = _get_redis()
    if r is not None and task_id is not None:
        with contextlib.suppress(Exception):
            r.delete(_list_key(task_id), _meta_key(task_id), _snapshot_key(task_id))
