"""独立 AI worker：认领 queued 任务，调用 AiProvider，写回结果。

不嵌入 FastAPI lifespan，不占用企业微信长连接。
由 tools/run_ai_worker.py 启动。
"""

from __future__ import annotations

import json
import logging
from typing import Any

from psycopg2.extras import Json

from config import settings
from db import close_pool, get_cursor, transaction
from modules.ai import eval_stream, progress, provider

logger = logging.getLogger("nanshan.ai.worker")
FAIL_REASON_MAX = 500

# 单进程并发上限：避免 worker 把所有 queued 都认领导致内存/连接堆积。
# 多 worker 部署时各自独立计数；该上限是软上限，超过仅跳过新认领。
MAX_RUNNING = 8
# 卡住任务回收阈值：running 超过该时长视为崩溃，标记 failed。
_STUCK_RUNNING_SECONDS = 10 * 60
_running_count = 0


def _clip(reason: str) -> str:
    text = (reason or "AI 服务暂时不可用，请稍后重试").strip()
    return text[:FAIL_REASON_MAX]


# 对外文案脱敏：fail_reason 中可能包含上游 Provider 名称、HTTP 状态、URL 片段、
# 超时栈细节等内部信息。这里替换为通用文案，原始 reason 仍保留在日志中。
_DESENSITIZE_HINTS = (
    "qwen",
    "openai",
    "hermes",
    "deepseek",
    "provider",
    "http",
    "https://",
    "http://",
    "timeout",
    "timed out",
    "url",
    "connection",
    "socket",
    "ssl",
    "proxy",
    "ai_agent",
    "api_key",
    "authorization",
)
_DESENSITIZE_MSG = "AI 服务暂时不可用，请稍后重试"


def _desensitize_reason(reason: str) -> str:
    """屏蔽 fail_reason 中的 Provider 内部细节，避免泄露给客户端。"""
    text = (reason or "").strip()
    if not text:
        return _DESENSITIZE_MSG
    lowered = text.lower()
    if any(hint in lowered for hint in _DESENSITIZE_HINTS):
        return _DESENSITIZE_MSG
    return _clip(text)


def reap_stuck() -> int:
    """回收卡住的 running 任务：超过 _STUCK_RUNNING_SECONDS 标记为 failed。

    worker 崩溃/被 kill 后，认领为 running 的任务会一直停留在该状态，
    阻塞用户重试。reaper 在每次轮询前调用，幂等且安全。
    """
    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            UPDATE ai_task
            SET status = 'failed',
                fail_reason = %s,
                finished_at = NOW(),
                version = version + 1
            WHERE status = 'running' AND task_type = 'evaluation'
              AND started_at IS NOT NULL
              AND NOW() - started_at > (%s || ' seconds')::interval
            """,
            (_clip("timeout: 任务执行超时，已被回收"), str(_STUCK_RUNNING_SECONDS)),
        )
        return int(cur.rowcount or 0)


def claim_one() -> dict | None:
    global _running_count
    if _running_count >= MAX_RUNNING:
        return None
    with transaction() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                SELECT id, task_type, target_id, input_snapshot, version
                FROM ai_task
                WHERE status = 'queued' AND task_type = 'evaluation'
                ORDER BY id
                FOR UPDATE SKIP LOCKED
                LIMIT 1
                """
            )
            row = cur.fetchone()
            if not row:
                return None
            cur.execute(
                """
                UPDATE ai_task
                SET status = 'running',
                    started_at = NOW(),
                    timeout_at = NOW() + INTERVAL '5 minutes',
                    version = version + 1
                WHERE id = %s AND status = 'queued' AND task_type = 'evaluation'
                RETURNING *
                """,
                (row["id"],),
            )
            claimed = cur.fetchone()
        finally:
            cur.close()
    if claimed:
        _running_count += 1
    return dict(claimed) if claimed else None


def _finish_running() -> None:
    global _running_count
    if _running_count > 0:
        _running_count -= 1


def _fail(task_id: int, reason: str, execution_id: str) -> None:
    """失败终态（R5.3）：仅在数据库状态转换成功后广播，且必须携带合法执行身份。"""
    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            UPDATE ai_task
            SET status = 'failed', fail_reason = %s, finished_at = NOW(),
                version = version + 1
            WHERE id = %s AND status = 'running'
            """,
            (_clip(reason), task_id),
        )
        transitioned = cur.rowcount == 1
    if not transitioned:
        # 未发生状态转换（已终态/被新执行者接管）：不得广播终态信号
        logger.info("ai evaluation fail broadcast skipped task=%s (no db transition)", task_id)
        return
    # SSE 流式收尾：失败也告知订阅端（结果体由端点查库组装）
    _stream_signal(eval_stream.finish, task_id, "failed", execution_id)


def _snapshot(raw: Any) -> dict:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _report_stage(task_id: int, stage: str) -> None:
    """实时阶段回传（best-effort）：进度写库失败绝不打断评估主流程。"""
    try:
        progress.set_stage(task_id, stage)
    except Exception:
        logger.exception("ai evaluation stage report failed task=%s stage=%s", task_id, stage)


def _stream_signal(fn, *args) -> None:
    """SSE 流式总线信号（best-effort）：总线异常绝不打断评估主流程。"""
    try:
        fn(*args)
    except Exception:
        logger.exception("ai evaluation stream bus signal failed args=%s", args)


def _run_evaluation(task: dict, timeout: float | None = None) -> None:
    task_id = task["id"]
    achievement_id = task["target_id"]
    execution_id = f"v{task.get('version', 0)}"
    # SSE 流式：打开跨进程/进程内频道（幂等），LLM 增量经 on_delta 实时广播
    _stream_signal(eval_stream.open, task_id, execution_id)
    # 实时阶段回传：每个关键阶段把文案写入 ai_task.progress_stage，
    # 供 GET /ai/evaluation-tasks/{id} 轮询返回（best-effort，失败不影响评估）。
    _report_stage(task_id, progress.STAGE_READING)  # 阶段1：快照加载
    snapshot = _snapshot(task.get("input_snapshot"))
    from modules.ai_runtime.snapshots import bind_version

    version = task.get("runtime_config_version")
    if settings.AI_RUNTIME_ENABLED and version is None:
        raise provider.AiProviderError("模型配置版本缺失，请重新提交评估")
    with bind_version(version, f"eval-{task_id}-{execution_id}"):
        result = provider.evaluate_achievement(
            snapshot,
            timeout=timeout,
            # 阶段2/3/4（LLM 调用 → 解析输出 → 评分换算）由 provider 回传
            on_stage=lambda stage: _report_stage(task_id, stage),
            # 报告原文增量（打字机）：逐 token 推给 SSE 流式总线
            on_delta=lambda delta: _stream_signal(eval_stream.push_delta, task_id, delta, execution_id),
        )
    legacy = result["legacyScores"]
    _report_stage(task_id, progress.STAGE_SAVING)  # 阶段5：写入数据库
    saved = False
    with transaction() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                INSERT INTO ai_evaluation
                    (task_id, achievement_id, score_tech, score_application,
                     score_maturity, score_feasibility, total_score, summary,
                     suggestions, dimensions, report_sections, rating,
                     model_version_id, input_data_version)
                SELECT %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       t.input_data_version
                FROM ai_task t
                WHERE t.id = %s AND t.status = 'running'
                ON CONFLICT (task_id) DO NOTHING
                """,
                (
                    task["id"],
                    achievement_id,
                    legacy["techFeature"],
                    legacy["applyScope"],
                    legacy["maturity"],
                    legacy["cooperation"],
                    result["totalScore"],
                    result["conclusion"],
                    Json(result["highlights"]),
                    Json(result["dimensions"]),
                    Json(result["report"]),
                    result["rating"],
                    0,
                    task["id"],
                ),
            )
            cur.execute(
                """
                UPDATE ai_task
                SET status = 'succeeded', fail_reason = NULL, finished_at = NOW(),
                    version = version + 1
                WHERE id = %s AND status = 'running'
                """,
                (task["id"],),
            )
            if not cur.rowcount:
                # 超时看门狗/清理器已把任务标记 failed：迟到的结果被丢弃，
                # 不覆盖终态（INSERT 的 SELECT 同样带 status='running' 条件，
                # 不会留下孤儿评分行）。
                logger.warning("ai worker result discarded task=%s (no longer running)", task["id"])
            else:
                saved = True
        finally:
            cur.close()
    if saved:
        # SSE 流式收尾：事务提交后再广播 succeeded，订阅端查库必能读到结果
        _stream_signal(eval_stream.finish, task_id, "succeeded", execution_id)


def process_one() -> str:
    """执行一轮评测任务并记录 eval_worker 指标（idle 不计入）。"""
    from core.observability import metrics

    status = _process_one_impl()
    if status != "idle":
        metrics.record_worker_task("eval_worker", status)
    return status


def _process_one_impl() -> str:
    """认领并执行一条任务。返回 idle / succeeded / failed / unconfigured。"""
    if not provider.configured():
        return "unconfigured"
    # 每轮先回收卡住的 running 任务，避免长期占用名额导致新任务无法认领。
    try:
        reaped = reap_stuck()
        if reaped:
            logger.info("ai worker reaped %s stuck task(s)", reaped)
    except Exception:
        logger.exception("ai worker reap_stuck failed")
    task = claim_one()
    if not task:
        return "idle"
    task_id = task["id"]
    exec_id = f"v{task.get('version', 0)}"
    try:
        if task["task_type"] == "evaluation":
            _run_evaluation(task)
        else:
            _fail(task_id, f"unknown task_type={task['task_type']}", exec_id)
            return "failed"
        return "succeeded"
    except provider.AiProviderError as exc:
        logger.warning("ai worker provider error task=%s err=%s", task_id, exc)
        _fail(task_id, _desensitize_reason(str(exc)), exec_id)
        return "failed"
    except Exception as exc:
        logger.exception("ai worker crashed task=%s", task_id)
        _fail(task_id, _desensitize_reason(f"{type(exc).__name__}: {exc}"), exec_id)
        return "failed"
    finally:
        _finish_running()


def close() -> None:
    close_pool()
