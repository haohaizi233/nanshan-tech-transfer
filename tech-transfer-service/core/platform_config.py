"""服务端业务配置读取器（Phase P4-R2：从 config_service 下沉至 core 以避免跨模块循环依赖）。"""

from __future__ import annotations

from threading import Lock
from typing import Any

from core.errors import BizError
from db import get_cursor

CONFIG_SCHEMA: list[dict[str, Any]] = [
    {
        "key": "platformName",
        "group": "基础信息",
        "label": "平台名称",
        "type": "string",
        "default": "南山科转通",
        "maxLen": 40,
    },
    {
        "key": "platformIntro",
        "group": "基础信息",
        "label": "平台简介",
        "type": "string",
        "default": "南山区科技成果转化与产学研合作服务平台",
        "maxLen": 200,
    },
    {"key": "serviceHotline", "group": "基础信息", "label": "服务热线", "type": "string", "default": "", "maxLen": 40},
    {"key": "supportEmail", "group": "基础信息", "label": "客服邮箱", "type": "string", "default": "", "maxLen": 80},
    {
        "key": "serviceHours",
        "group": "基础信息",
        "label": "客服服务时间",
        "type": "string",
        "default": "工作日 09:00-18:00",
        "maxLen": 60,
    },
    {
        "key": "userAgreementVersion",
        "group": "基础信息",
        "label": "用户协议版本",
        "type": "string",
        "default": "v1.0",
        "maxLen": 20,
    },
    {
        "key": "privacyPolicyVersion",
        "group": "基础信息",
        "label": "隐私政策版本",
        "type": "string",
        "default": "v1.0",
        "maxLen": 20,
    },
    {
        "key": "cooperationValidDays",
        "group": "业务规则",
        "label": "合作对接有效期(天)",
        "type": "int",
        "default": 30,
        "min": 1,
        "max": 365,
    },
    {
        "key": "maxPendingCooperationPerUser",
        "group": "业务规则",
        "label": "单用户最大待处理对接数",
        "type": "int",
        "default": 10,
        "min": 1,
        "max": 100,
    },
    {
        "key": "enableNewUserRegistration",
        "group": "功能开关",
        "label": "开放新用户注册",
        "type": "bool",
        "default": True,
    },
    {"key": "enableCapitalService", "group": "功能开关", "label": "开放资本对接服务", "type": "bool", "default": True},
    {"key": "enableAiEvaluation", "group": "功能开关", "label": "开放 AI 成果评价", "type": "bool", "default": True},
]

ALLOWED_CONFIG_KEYS = {item["key"]: item for item in CONFIG_SCHEMA}

_TRUSTED_CFG_LOCK = Lock()
_LAST_TRUSTED_CFG: dict[str, Any] | None = None


def get_effective_platform_config(
    cur: Any = None,
    *,
    fail_closed_on_error: bool = False,
    cursor_factory: Any = None,
) -> dict[str, Any]:
    """统一服务端业务配置读取器：DB 异常时优先回退最近可信快照，绝不静默恢复已停用功能。"""
    global _LAST_TRUSTED_CFG
    defaults = {k: v["default"] for k, v in ALLOWED_CONFIG_KEYS.items()}
    factory = cursor_factory or get_cursor

    def _query(c: Any) -> dict[str, Any]:
        c.execute(
            "SELECT version_no, config_data FROM platform_config_version WHERE status = 'published' ORDER BY id DESC LIMIT 1"
        )
        row = c.fetchone()
        data = {**defaults, **(row.get("config_data") or {})} if row else defaults
        return {"versionNo": row["version_no"] if row else "default", "config": data, "degraded": False}

    try:
        if cur is not None:
            res = _query(cur)
        else:
            with factory() as db_cur:
                res = _query(db_cur)
        with _TRUSTED_CFG_LOCK:
            _LAST_TRUSTED_CFG = {"versionNo": res["versionNo"], "config": dict(res["config"])}
        return res
    except Exception as exc:
        if fail_closed_on_error:
            raise BizError("TT_COMMON_50301", "平台配置服务暂不可用，请稍后重试", 503) from exc
        with _TRUSTED_CFG_LOCK:
            if _LAST_TRUSTED_CFG is not None:
                return {
                    "versionNo": _LAST_TRUSTED_CFG["versionNo"],
                    "config": dict(_LAST_TRUSTED_CFG["config"]),
                    "degraded": True,
                }
        return {"versionNo": "default", "config": defaults, "degraded": True}
