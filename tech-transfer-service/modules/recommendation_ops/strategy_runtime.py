"""向后兼容导出层：真实实现位于 `core.strategy_runtime`。"""

from core.strategy_runtime import (
    BASELINE_STRATEGY_PARAMS,
    compute_params_hash,
    resolve_active_strategy_snapshot,
)

__all__ = [
    "BASELINE_STRATEGY_PARAMS",
    "compute_params_hash",
    "resolve_active_strategy_snapshot",
]
