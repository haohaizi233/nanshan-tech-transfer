"""可观测性核心模块（P5-B / B04）：Prometheus 指标暴露、Trace ID 传播与高基数/敏感标签防呆。"""

from __future__ import annotations

import contextvars
import re
import threading
import uuid
from collections import defaultdict

_current_trace_id: contextvars.ContextVar[str] = contextvars.ContextVar("nanshan_trace_id", default="")


def set_current_trace_id(trace_id: str) -> contextvars.Token:
    return _current_trace_id.set(str(trace_id or ""))


def get_current_trace_id() -> str:
    """当前请求上下文的 Trace ID（用于跨服务透传至 AI Agent）。"""
    return _current_trace_id.get()


_SENSITIVE_LABEL_KEYS = frozenset(
    {
        "user_id",
        "userid",
        "phone",
        "mobile",
        "email",
        "token",
        "access_token",
        "refresh_token",
        "file_token",
        "prompt",
        "body",
        "password",
        "authorization",
    }
)
_UUID_SEG = re.compile(r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?=/|$)")
_INT_SEG = re.compile(r"/\d+(?=/|$)")
_TRACEPARENT = re.compile(r"^[0-9a-f]{2}-([0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}$", re.IGNORECASE)
_DURATION_BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


def normalize_route_label(path: str) -> str:
    """将动态数值/UUID 路径段归一化为 :id，防止高基数指标爆炸与路径参数泄露。"""
    clean = (path or "/").split("?", 1)[0].split("#", 1)[0]
    clean = _UUID_SEG.sub("/:id", clean)
    clean = _INT_SEG.sub("/:id", clean)
    return clean[:120] or "/"


def sanitize_metric_label(key: str, value: str) -> str:
    """拒绝把用户标识、手机号、邮箱、Token、Prompt 原文等写入指标标签。"""
    k = (key or "").strip().lower()
    if k in _SENSITIVE_LABEL_KEYS:
        raise ValueError(f"forbidden sensitive/high-cardinality metric label: {key}")
    if k == "route":
        return normalize_route_label(value)
    return str(value or "")[:64].replace("\\", "_").replace('"', "'").replace("\n", " ")


def resolve_trace_id(headers: dict[str, str] | object) -> str:
    """解析上游 X-Trace-Id / W3C traceparent，缺失时生成 32 位十六进制 Trace ID。"""
    getter = getattr(headers, "get", None)
    if callable(getter):
        raw_trace = str(getter("x-trace-id") or getter("X-Trace-Id") or "").strip()
        if raw_trace and re.fullmatch(r"[A-Za-z0-9_-]{8,64}", raw_trace):
            return raw_trace
        traceparent = str(getter("traceparent") or "").strip()
        m = _TRACEPARENT.match(traceparent)
        if m:
            return m.group(1).lower()
    return uuid.uuid4().hex


class MetricsRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._in_flight = 0
        self._http_requests: dict[tuple[str, str, str], int] = defaultdict(int)
        self._http_duration_sum = 0.0
        self._http_duration_count = 0
        self._http_duration_buckets: dict[float, int] = dict.fromkeys(_DURATION_BUCKETS, 0)
        self._db_slow_queries = 0
        self._worker_tasks: dict[tuple[str, str], int] = defaultdict(int)
        self._ai_stage_sum: dict[str, float] = defaultdict(float)
        self._ai_stage_count: dict[str, int] = defaultdict(int)
        self._ai_degraded = 0
        self._ai_empty_results = 0
        self._legacy_query_access_token_used = 0

    def enter_request(self) -> None:
        with self._lock:
            self._in_flight += 1

    def leave_request(self, method: str, route: str, status_code: int, duration_seconds: float) -> None:
        safe_method = sanitize_metric_label("method", method.upper())
        safe_route = sanitize_metric_label("route", route)
        status_class = f"{max(1, int(status_code) // 100)}xx"
        dur = max(0.0, float(duration_seconds))
        with self._lock:
            self._in_flight = max(0, self._in_flight - 1)
            self._http_requests[(safe_method, safe_route, status_class)] += 1
            self._http_duration_sum += dur
            self._http_duration_count += 1
            for bucket in _DURATION_BUCKETS:
                if dur <= bucket:
                    self._http_duration_buckets[bucket] += 1

    def record_db_slow_query(self) -> None:
        with self._lock:
            self._db_slow_queries += 1

    def record_worker_task(self, worker: str, status: str) -> None:
        safe_worker = sanitize_metric_label("worker", worker)
        safe_status = sanitize_metric_label("status", status)
        with self._lock:
            self._worker_tasks[(safe_worker, safe_status)] += 1

    def record_legacy_query_access_token(self) -> None:
        with self._lock:
            self._legacy_query_access_token_used += 1

    def record_ai_stage(
        self, stage: str, duration_seconds: float, *, degraded: bool = False, empty: bool = False
    ) -> None:
        safe_stage = sanitize_metric_label("stage", stage)
        with self._lock:
            self._ai_stage_sum[safe_stage] += max(0.0, float(duration_seconds))
            self._ai_stage_count[safe_stage] += 1
            if degraded:
                self._ai_degraded += 1
            if empty:
                self._ai_empty_results += 1

    def render_prometheus(self, *, worker_queue_counts: dict[tuple[str, str], int] | None = None) -> str:
        lines: list[str] = [
            "# HELP nanshan_http_in_flight_requests Current in-flight HTTP requests.",
            "# TYPE nanshan_http_in_flight_requests gauge",
        ]
        with self._lock:
            lines.append(f"nanshan_http_in_flight_requests {self._in_flight}")
            lines.extend(
                [
                    "# HELP nanshan_http_requests_total Total HTTP requests by method, normalized route, and status class.",
                    "# TYPE nanshan_http_requests_total counter",
                ]
            )
            for (method, route, status_class), val in sorted(self._http_requests.items()):
                lines.append(
                    f'nanshan_http_requests_total{{method="{method}",route="{route}",status_class="{status_class}"}} {val}'
                )
            lines.extend(
                [
                    "# HELP nanshan_http_request_duration_seconds HTTP request latency histogram.",
                    "# TYPE nanshan_http_request_duration_seconds histogram",
                ]
            )
            for bucket in _DURATION_BUCKETS:
                lines.append(
                    f'nanshan_http_request_duration_seconds_bucket{{le="{bucket}"}} {self._http_duration_buckets[bucket]}'
                )
            lines.append(f'nanshan_http_request_duration_seconds_bucket{{le="+Inf"}} {self._http_duration_count}')
            lines.append(f"nanshan_http_request_duration_seconds_sum {self._http_duration_sum:.6f}")
            lines.append(f"nanshan_http_request_duration_seconds_count {self._http_duration_count}")
            lines.extend(
                [
                    "# HELP nanshan_db_slow_queries_total Total observed slow DB queries.",
                    "# TYPE nanshan_db_slow_queries_total counter",
                    f"nanshan_db_slow_queries_total {self._db_slow_queries}",
                    "# HELP nanshan_worker_tasks_total Total background worker tasks by worker and status.",
                    "# TYPE nanshan_worker_tasks_total counter",
                ]
            )
            for (worker, status), val in sorted(self._worker_tasks.items()):
                lines.append(f'nanshan_worker_tasks_total{{worker="{worker}",status="{status}"}} {val}')
            lines.extend(
                [
                    "# HELP nanshan_ai_stage_duration_seconds_sum Total AI stage latency seconds.",
                    "# TYPE nanshan_ai_stage_duration_seconds_sum counter",
                ]
            )
            for stage, stage_total in sorted(self._ai_stage_sum.items()):
                lines.append(f'nanshan_ai_stage_duration_seconds_sum{{stage="{stage}"}} {stage_total:.6f}')
            lines.extend(
                [
                    "# HELP nanshan_ai_stage_duration_seconds_count Total AI stage executions.",
                    "# TYPE nanshan_ai_stage_duration_seconds_count counter",
                ]
            )
            for stage, val in sorted(self._ai_stage_count.items()):
                lines.append(f'nanshan_ai_stage_duration_seconds_count{{stage="{stage}"}} {val}')
            lines.extend(
                [
                    "# HELP nanshan_ai_degraded_total Total degraded AI responses.",
                    "# TYPE nanshan_ai_degraded_total counter",
                    f"nanshan_ai_degraded_total {self._ai_degraded}",
                    "# HELP nanshan_ai_empty_results_total Total empty AI retrieval responses.",
                    "# TYPE nanshan_ai_empty_results_total counter",
                    f"nanshan_ai_empty_results_total {self._ai_empty_results}",
                    "# HELP nanshan_legacy_query_access_token_used_total Total file requests using deprecated query access_token.",
                    "# TYPE nanshan_legacy_query_access_token_used_total counter",
                    f"nanshan_legacy_query_access_token_used_total {self._legacy_query_access_token_used}",
                ]
            )
            if worker_queue_counts:
                lines.extend(
                    [
                        "# HELP nanshan_worker_queue_tasks Cross-process background worker task counts from PostgreSQL.",
                        "# TYPE nanshan_worker_queue_tasks gauge",
                    ]
                )
                for (worker, status), cnt in sorted(worker_queue_counts.items()):
                    safe_w = sanitize_metric_label("worker", worker)
                    safe_s = sanitize_metric_label("status", status)
                    lines.append(f'nanshan_worker_queue_tasks{{worker="{safe_w}",status="{safe_s}"}} {int(cnt)}')
        return "\n".join(lines) + "\n"


def collect_cross_process_worker_metrics() -> dict[tuple[str, str], int]:
    """跨进程聚合独立 Worker 队列任务状态计数（DB 不可用时安全返回空映射）。"""
    counts: dict[tuple[str, str], int] = {}
    try:
        from db import get_cursor

        with get_cursor() as cur:
            for worker_name, table_name in (
                ("match_worker", "bidirectional_match_task"),
                ("embedding_worker", "ai_embedding_job"),
            ):
                cur.execute("SELECT to_regclass(%s) AS rel", (table_name,))
                rel_row = cur.fetchone()
                exists = bool(rel_row.get("rel")) if isinstance(rel_row, dict) else bool(rel_row and rel_row[0])
                if not exists:
                    continue
                cur.execute(f"SELECT status, COUNT(*) AS cnt FROM {table_name} GROUP BY status")
                for row in cur.fetchall() or []:
                    st = str(row.get("status") if isinstance(row, dict) else row[0])
                    cnt = int(row.get("cnt") if isinstance(row, dict) else row[1])
                    counts[(worker_name, st)] = cnt
    except Exception:
        return counts
    return counts


metrics = MetricsRegistry()
