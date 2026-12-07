"""AI 检索结构化错误分类与诊断日志（Phase P5-P8-R2 Batch A / A02）。"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from app.runtime_trace import current_trace_id

logger = logging.getLogger("nanshan.ai.retrieval_diagnostics")


class RetrievalErrorCode:
    CHANNEL_DISABLED = "CHANNEL_DISABLED"
    CHANNEL_UNAVAILABLE = "CHANNEL_UNAVAILABLE"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    QUERY_TIMEOUT = "QUERY_TIMEOUT"
    EMBEDDING_PROVIDER_ERROR = "EMBEDDING_PROVIDER_ERROR"
    VECTOR_DIMENSION_MISMATCH = "VECTOR_DIMENSION_MISMATCH"


@dataclass(frozen=True)
class ChannelDiagnostic:
    channel: str
    status: str  # ok | disabled | degraded | error
    error_code: str | None = None
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "channel": self.channel,
            "status": self.status,
            "errorCode": self.error_code,
            "detail": self.detail,
        }


def classify_db_error(exc: BaseException) -> str:
    """根据 PostgreSQL SQLSTATE / 异常类型将数据库异常归类为标准错误码，绝不暴露凭据或 SQL 参数。"""
    pgcode = str(getattr(exc, "pgcode", "") or "").strip()
    msg = str(exc or "").lower()
    if pgcode == "42501" or "permission denied" in msg:
        return RetrievalErrorCode.PERMISSION_DENIED
    if pgcode == "57014" or "statement timeout" in msg or "canceling statement" in msg:
        return RetrievalErrorCode.QUERY_TIMEOUT
    if "different vector dimensions" in msg or "expected" in msg and "dim" in msg:
        return RetrievalErrorCode.VECTOR_DIMENSION_MISMATCH
    return RetrievalErrorCode.CHANNEL_UNAVAILABLE


def record_channel_event(
    channel: str,
    *,
    status: str,
    error_code: str | None = None,
    detail: str = "",
) -> ChannelDiagnostic:
    """记录结构化通道诊断事件（带 Trace ID，严禁输出敏感参数）。"""
    safe_detail = str(detail or "")[:160]
    diag = ChannelDiagnostic(channel=channel, status=status, error_code=error_code, detail=safe_detail)
    trace_id = current_trace_id() or "-"
    if status in ("error", "degraded"):
        logger.warning(
            "retrieval_channel_event trace_id=%s channel=%s status=%s error_code=%s detail=%s",
            trace_id,
            channel,
            status,
            error_code or "-",
            safe_detail,
        )
    return diag


class RetrievalPermissionError(PermissionError):
    """AI 检索数据库只读权限被拒绝（不可静默伪装为空召回）。"""

    def __init__(self, channel: str, detail: str = "数据库检索权限不足"):
        self.channel = channel
        self.error_code = RetrievalErrorCode.PERMISSION_DENIED
        super().__init__(f"[{channel}] {self.error_code}: {detail}")
