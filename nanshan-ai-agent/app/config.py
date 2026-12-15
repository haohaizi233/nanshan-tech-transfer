"""
L5: ai-agent 配置校验 — 启动时检查必填项，缺失时 fail-fast。
"""
import math
import os
import sys
from dotenv import load_dotenv

load_dotenv()


_PRODUCTION_ENVS = {"production", "staging"}
_FORBIDDEN_SUPERUSERS = {"postgres", "root", "admin", "rdsadmin", "superuser"}


class Settings:
    APP_ENV = os.getenv("APP_ENV", "local").strip().lower() or "local"

    AI_RUNTIME_ENABLED = os.getenv("AI_RUNTIME_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}
    AI_RUNTIME_AGENT_TOKEN = os.getenv("AI_RUNTIME_AGENT_TOKEN", "")
    AI_RUNTIME_MAX_STALE_SECONDS = float(os.getenv("AI_RUNTIME_MAX_STALE_SECONDS", "30"))

    # LLM
    LLM_API_URL = os.getenv("LLM_API_URL")
    LLM_API_KEY = os.getenv("LLM_API_KEY")
    LLM_MODEL = os.getenv("LLM_MODEL")

    # 备用 LLM Provider（主 Provider 不可用时自动切换）
    LLM_FALLBACK_URL = os.getenv("LLM_FALLBACK_URL")
    LLM_FALLBACK_KEY = os.getenv("LLM_FALLBACK_KEY")
    LLM_FALLBACK_MODEL = os.getenv("LLM_FALLBACK_MODEL")

    # M4: TLS 证书校验开关。默认开启；仅内网自签证书等特殊场景可显式关闭。
    LLM_VERIFY_SSL = os.getenv("LLM_VERIFY_SSL", "true").strip().lower() not in (
        "0", "false", "no", "off",
    )
    # N5: 主 + 备 Provider 共享的墙钟总超时预算（秒）。<=0 表示自动（2×单次 timeout，上限 120s）。
    LLM_FALLBACK_BUDGET_SECONDS = float(os.getenv("LLM_FALLBACK_BUDGET_SECONDS", "0"))

    # PostgreSQL —— 最小权限原则：生产/预发布强制使用独立只读角色 AI_DB_USER / AI_DB_PASSWORD，
    # 禁止回退到主业务账号 DB_USER 或使用超级用户；本地开发可回退 DB_USER。
    DB_HOST = os.getenv("DB_HOST")
    DB_PORT = int(os.getenv("DB_PORT", "5432"))
    DB_NAME = os.getenv("DB_NAME")
    BUSINESS_DB_USER = (os.getenv("DB_USER") or "").strip()
    AI_DB_USER = (os.getenv("AI_DB_USER") or "").strip()
    AI_DB_PASSWORD = os.getenv("AI_DB_PASSWORD") or ""
    DB_USER = AI_DB_USER if APP_ENV in _PRODUCTION_ENVS else (AI_DB_USER or BUSINESS_DB_USER)
    DB_PASSWORD = AI_DB_PASSWORD if APP_ENV in _PRODUCTION_ENVS else (AI_DB_PASSWORD or os.getenv("DB_PASSWORD") or "")
    # 连接池上限：AI 服务并发低，限制连接数避免与主服务争抢 PG max_connections
    DB_MAX_CONN = int(os.getenv("AI_DB_MAX_CONN", "3"))
    DB_POOL_WAIT_SECONDS = float(os.getenv("AI_DB_POOL_WAIT_SECONDS", "1.5"))
    DB_STATEMENT_TIMEOUT_MS = int(os.getenv("AI_DB_STATEMENT_TIMEOUT_MS", "5000"))
    AI_CHAT_TIMEOUT_SECONDS = float(os.getenv("AI_CHAT_TIMEOUT_SECONDS", "90"))
    AI_CHAT_MAX_CONCURRENCY = int(os.getenv("AI_CHAT_MAX_CONCURRENCY", "4"))
    AI_RERANK_MAX_CHARS = int(os.getenv("AI_RERANK_MAX_CHARS", "24000"))
    AI_INTERNAL_SERVICE_KEY = os.getenv("AI_INTERNAL_SERVICE_KEY", "")
    # 成果评估工具：对话内发起/查询评估时调用 tech-transfer-service 的内部 API。
    # 异步 run 通道没有用户 JWT，不能调公共评估 API，走 service-key 鉴权的内部端点。
    TECH_TRANSFER_API_URL = os.getenv("TECH_TRANSFER_API_URL", "http://127.0.0.1:8787").rstrip("/")
    # 服务间密钥：留空时复用 AI_INTERNAL_SERVICE_KEY（与后端 settings.AI_INTERNAL_SERVICE_KEY 对齐）
    TECH_TRANSFER_SERVICE_KEY = os.getenv("TECH_TRANSFER_SERVICE_KEY", "")
    # 评估结果轮询预算（可选，不进 fail-fast 必填）：
    # 评估 LLM 通常 >45s，同步轮询超预算时回「任务进行中，稍后查看评估结果」。
    EVAL_POLL_INTERVAL_SECONDS = float(os.getenv("EVAL_POLL_INTERVAL_SECONDS", "2.0"))
    EVAL_POLL_TIMEOUT_SECONDS = float(os.getenv("EVAL_POLL_TIMEOUT_SECONDS", "55"))
    # 为收尾（组装回复/入库）预留的墙钟余量：剩余预算低于该值即停止轮询
    EVAL_POLL_RESERVE_SECONDS = float(os.getenv("EVAL_POLL_RESERVE_SECONDS", "3"))
    # 同步对话通道（后端 → /api/ai/chat）的服务间密钥。
    # 留空时复用 AI_INTERNAL_SERVICE_KEY；两者都为空时仅接受本机回环调用。
    AI_PUBLIC_API_KEY = os.getenv("AI_PUBLIC_API_KEY", "")
    # 零结果诊断：额外跑一次聚合查询，把库里客观事实带进"没找到"的说明里。
    # 离线评测 / 压测场景可关闭，避免额外 DB 往返。
    AI_EMPTY_DIAGNOSTICS = os.getenv("AI_EMPTY_DIAGNOSTICS", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )
    AI_ENFORCE_LEAST_PRIVILEGE = os.getenv(
        "AI_ENFORCE_LEAST_PRIVILEGE",
        "1" if APP_ENV in _PRODUCTION_ENVS else "0",
    ).strip().lower() not in ("0", "false", "no", "off")

    # L5: 日志级别可配
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

    def validate(self) -> None:
        """启动自检：必填配置缺失时终止进程，避免「启动假成功，首请求才失败」。"""
        violations = []

        if self.AI_RUNTIME_ENABLED:
            if len(self.AI_RUNTIME_AGENT_TOKEN) < 32 or not 3 <= self.AI_RUNTIME_MAX_STALE_SECONDS <= 300:
                violations.append("AI Runtime 服务认证或最大陈旧期限配置无效")
        else:
            if not self.LLM_API_URL:
                violations.append("LLM_API_URL 未配置")
            if not self.LLM_API_KEY:
                violations.append("LLM_API_KEY 未配置")
            if not self.LLM_MODEL:
                violations.append("LLM_MODEL 未配置")
        if not self.DB_HOST:
            violations.append("DB_HOST 未配置")
        if not self.DB_NAME:
            violations.append("DB_NAME 未配置")
        if self.APP_ENV in _PRODUCTION_ENVS:
            if not self.AI_DB_USER:
                violations.append("生产/预发布环境必须配置独立只读数据库账号 AI_DB_USER（禁止回退业务账号）")
            if not self.AI_DB_PASSWORD:
                violations.append("生产/预发布环境必须配置 AI_DB_PASSWORD")
            if self.AI_DB_USER and self.BUSINESS_DB_USER and self.AI_DB_USER == self.BUSINESS_DB_USER:
                violations.append("AI_DB_USER 不得与业务数据库账号 DB_USER 相同")
            if self.AI_DB_USER and self.AI_DB_USER.lower() in _FORBIDDEN_SUPERUSERS:
                violations.append(f"AI_DB_USER 不得使用高权限/超级用户账号: {self.AI_DB_USER}")
        else:
            if not self.DB_USER:
                violations.append("DB_USER / AI_DB_USER 未配置")
            if not self.DB_PASSWORD:
                violations.append("DB_PASSWORD / AI_DB_PASSWORD 未配置")
        if self.AI_CHAT_MAX_CONCURRENCY < 1:
            violations.append(f"AI_CHAT_MAX_CONCURRENCY 必须 >= 1，当前: {self.AI_CHAT_MAX_CONCURRENCY}")
        if self.DB_MAX_CONN < 1:
            violations.append(f"AI_DB_MAX_CONN 必须 >= 1，当前: {self.DB_MAX_CONN}")
        if not 4000 <= self.AI_RERANK_MAX_CHARS <= 64000:
            violations.append("AI_RERANK_MAX_CHARS 必须在 4000-64000 之间")
        if not math.isfinite(self.AI_CHAT_TIMEOUT_SECONDS) or self.AI_CHAT_TIMEOUT_SECONDS <= 0:
            violations.append("AI_CHAT_TIMEOUT_SECONDS 必须为有限正数")
        if not math.isfinite(self.LLM_FALLBACK_BUDGET_SECONDS):
            violations.append("LLM_FALLBACK_BUDGET_SECONDS 必须为有限数值")
        for _key in ("EVAL_POLL_INTERVAL_SECONDS", "EVAL_POLL_TIMEOUT_SECONDS", "EVAL_POLL_RESERVE_SECONDS"):
            _value = getattr(self, _key)
            if not math.isfinite(_value) or _value < 0:
                violations.append(f"{_key} 必须为有限非负数")
        if self.LOG_LEVEL not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            violations.append(f"LOG_LEVEL 非法: {self.LOG_LEVEL}")

        if violations:
            sys.stderr.write(
                "[FATAL] ai-agent 配置校验失败：\n  - "
                + "\n  - ".join(violations)
                + "\n请检查 .env 或环境变量后重新启动\n"
            )
            sys.exit(1)


settings = Settings()
