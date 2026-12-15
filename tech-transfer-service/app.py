"""
南山科转通 tech-transfer-service —— 模块化单体后端（FastAPI 版）

启动：
  python app.py
默认端口：8787
统一 API 前缀：/api/tech-transfer/v1
"""

from __future__ import annotations

import logging
import re
import urllib.error
import urllib.request
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from config import assert_environment, settings
from core.exception_handlers import configure_logging, register_exception_handlers
from core.response import get_request_id, set_request_id
from db import close_pool, get_cursor, init_pool
from routes.achievement import router as achievement_router
from routes.admin import router as admin_router
from routes.admin_changes import router as admin_changes_router
from routes.admin_ops import router as admin_ops_router
from routes.ai import router as ai_router
from routes.ai_runtime import internal as ai_runtime_internal
from routes.ai_runtime import router as ai_runtime_admin
from routes.auth import router as auth_router
from routes.capital import router as capital_router
from routes.cooperation import router as cooperation_router
from routes.demand import router as demand_router
from routes.favorite import router as favorite_router
from routes.file import router as file_router
from routes.institution import router as institution_router
from routes.institution_registration import router as institution_registration_router
from routes.internal_ai import router as internal_ai_router
from routes.knowledge_graph import router as knowledge_graph_router
from routes.me import router as me_router
from routes.membership import router as membership_router
from routes.moderation import router as moderation_router
from routes.notification import router as notification_router
from routes.patent import router as patent_router
from routes.perf import router as perf_router
from routes.recommendation_ops import router as recommendation_ops_router
from routes.search import router as search_router
from routes.system_management import router as system_management_router
from routes.transfer_ops import router as transfer_ops_router

assert_environment()
configure_logging()

# /docs、/redoc、/openapi.json 仅开发环境启用（联调与测试用）；
# staging/production 关闭，避免对外暴露接口面
_docs_enabled = settings.is_local


# ── DB 连接池生命周期（T007）────────────────────────────────
@asynccontextmanager
async def lifespan(_: FastAPI):
    # 启动即建池（DB 不可用时降级为空池懒填充，不阻塞本地测试启动）
    init_pool()
    if settings.is_production_like:
        from modules.security.schema_gate import (
            assert_required_application_schema,
            assert_required_security_schema,
        )

        assert_required_security_schema()
        assert_required_application_schema()
    else:
        try:
            from modules.security.schema_gate import (
                check_required_application_schema,
                check_required_security_schema,
            )

            gate = check_required_security_schema()
            if not gate["ok"]:
                logging.getLogger("nanshan.security.schema_gate").warning(
                    "本地环境安全 Schema 尚未升级到 %s: missing_columns=%s missing_constraints=%s missing_indexes=%s",
                    gate["required_version"],
                    gate["missing_columns"],
                    gate["missing_constraints"],
                    gate.get("missing_indexes"),
                )
            app_gate = check_required_application_schema()
            if not app_gate["ok"]:
                logging.getLogger("nanshan.security.schema_gate").warning(
                    "本地环境应用 Schema 尚未升级到 %s: missing_columns=%s",
                    app_gate["required_version"],
                    app_gate["missing_columns"],
                )
        except Exception:
            pass
    from modules.security.maintenance import (
        start_security_delivery_consumer,
        start_security_maintenance,
        stop_security_delivery_consumer,
        stop_security_maintenance,
    )

    start_security_maintenance()
    # Security Delivery Consumer：服务恢复后合法领取 queued 投递任务（唯一外呼后台职责）
    from modules.ai_runtime.snapshots import start_monitor

    start_security_delivery_consumer()
    monitor = start_monitor("api")
    try:
        yield
    finally:
        if monitor:
            monitor.stop()
        stop_security_delivery_consumer()
        stop_security_maintenance()
        close_pool()


app = FastAPI(
    title=settings.APP_NAME,
    description="南山科转通 —— 统一后端（成果/需求/对接/机构/AI/Admin）",
    version=settings.APP_VERSION,
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
    lifespan=lifespan,
)

# CORS 白名单来自 Settings（CORS_ORIGINS）；
# 开发环境额外用 regex 放行本机/局域网/隧道 H5 dev server（见 config.cors_origin_regex）
# 性能埋点：慢请求告警+响应头
from core.perf_middleware import PerformanceMiddleware

app.add_middleware(PerformanceMiddleware)
from modules.security.sms_request import SmsBodyLimitMiddleware

app.add_middleware(SmsBodyLimitMiddleware)

# GZip压缩：减少响应体积（Content Download优化）
# minimum_size=512：只压缩>512B的响应，小响应不浪费CPU
# compresslevel=6：平衡压缩率和CPU占用
app.add_middleware(GZipMiddleware, minimum_size=512, compresslevel=6)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=settings.cors_origin_regex,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Request-Id",
        "X-Idempotency-Key",
        "Idempotency-Key",
        "Prefer",
    ],
    expose_headers=["X-Request-Id", "X-Trace-Id", "X-Upstream-Layer", "X-Upstream-Status", "X-Upstream-Reason"],
)


# ── 安全响应头与可观测性中间件（防点击劫持 / MIME 嗅探 / Trace 传播 / Prometheus 计数）──
@app.middleware("http")
async def security_headers(request, call_next):
    import time

    from core.observability import metrics, resolve_trace_id, set_current_trace_id

    trace_id = resolve_trace_id(request.headers)
    set_current_trace_id(trace_id)
    metrics.enter_request()
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
    finally:
        metrics.leave_request(request.method, request.url.path or "/", status_code, time.perf_counter() - started)

    response.headers["X-Trace-Id"] = trace_id
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    path = request.url.path or ""
    is_sensitive_security_path = path.startswith(
        (
            "/reset-password",
            "/forgot-password",
            f"{settings.API_PREFIX}/auth/recovery",
            f"{settings.API_PREFIX}/auth/register",
            f"{settings.API_PREFIX}/institution-registrations",
            f"{settings.API_PREFIX}/me/security",
        )
    )
    response.headers["Referrer-Policy"] = (
        "no-referrer" if is_sensitive_security_path else "strict-origin-when-cross-origin"
    )
    if is_sensitive_security_path:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"
    # E11: HSTS — 部署 HTTPS 后强制浏览器只走 TLS
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    # 限制内嵌 iframe；API 响应不需要 CSP，仅对 HTML 页面设 frame-ancestors
    if "text/html" in response.headers.get("content-type", ""):
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    return response


app.include_router(auth_router)
app.include_router(institution_registration_router)
app.include_router(notification_router)
app.include_router(me_router)
app.include_router(achievement_router)
app.include_router(demand_router)
app.include_router(favorite_router)
app.include_router(cooperation_router)
app.include_router(perf_router, prefix=settings.API_PREFIX)
app.include_router(capital_router)
app.include_router(institution_router)
app.include_router(ai_router)
app.include_router(search_router)
app.include_router(patent_router)
app.include_router(admin_router)
app.include_router(admin_changes_router)
app.include_router(admin_ops_router)
app.include_router(file_router)
app.include_router(membership_router)
app.include_router(moderation_router)
app.include_router(system_management_router)
app.include_router(recommendation_ops_router)
app.include_router(transfer_ops_router)
app.include_router(knowledge_graph_router)
# 服务间内部 API（nanshan-ai-agent 调用，X-AI-Service-Key 鉴权，不走用户 JWT）
app.include_router(internal_ai_router)
app.include_router(ai_runtime_admin)
app.include_router(ai_runtime_internal)


# ── Vue 后台管理静态托管（nanshan-frontend/dist）────────────
# 路由约定与 SPA 一致（vite/vue-router base 均为 '/'）：
#   页面路径 /login、/register、/admin/* 一律回 index.html（history 路由刷新不 404）
#   静态资源挂 /assets（资源名带内容 hash 可长缓存），另挂 /admin/assets 兼容旧缓存页
# 同源直连 API（前端 BASE 为相对路径 /api/tech-transfer/v1），免代理免 CORS；
# 不使用根级 catch-all，避免吞掉 /api/* 的 404 错误契约
_admin_dist = Path(__file__).resolve().parent.parent / "nanshan-frontend" / "dist"
_HASHED_ASSET_PATTERN = re.compile(r"-[A-Za-z0-9_-]{8,}\.(?:js|mjs|css|woff2?|ttf|eot|svg|png|jpe?g|webp|avif|gif)$")


def _load_vite_manifest_assets(dist_dir: Path) -> set[str]:
    import json

    for rel in (".vite/manifest.json", "manifest.json"):
        manifest_path = dist_dir / rel
        if not manifest_path.is_file():
            continue
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        files: set[str] = set()
        for entry in data.values():
            if not isinstance(entry, dict):
                continue
            file_val = entry.get("file")
            if isinstance(file_val, str) and file_val:
                files.add(file_val.lstrip("/"))
            for css_val in entry.get("css") or ():
                if isinstance(css_val, str) and css_val:
                    files.add(css_val.lstrip("/"))
            for asset_val in entry.get("assets") or ():
                if isinstance(asset_val, str) and asset_val:
                    files.add(asset_val.lstrip("/"))
        return files
    return set()


def _is_verified_hashed_asset(rel_path: str, manifest_files: set[str] | None = None) -> bool:
    clean = (rel_path or "").lstrip("/")
    if not clean or clean.endswith((".html", ".json", ".map")):
        return False
    if manifest_files:
        return clean in manifest_files and bool(_HASHED_ASSET_PATTERN.search(clean))
    return bool(_HASHED_ASSET_PATTERN.search(clean))


_admin_manifest_assets = _load_vite_manifest_assets(_admin_dist)

if (_admin_dist / "index.html").is_file():
    _assets_dir = _admin_dist / "assets"

    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=_assets_dir), name="admin-assets")
        app.mount("/admin/assets", StaticFiles(directory=_assets_dir), name="admin-assets-legacy")

        @app.middleware("http")
        async def _hashed_asset_cache_headers(request, call_next):
            response = await call_next(request)
            path = request.url.path
            if (path.startswith("/assets/") or path.startswith("/admin/assets/")) and response.status_code == 200:
                rel = path.removeprefix("/admin/").lstrip("/")
                if _is_verified_hashed_asset(rel, _admin_manifest_assets):
                    response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
                else:
                    response.headers.setdefault("Cache-Control", "public, max-age=0, must-revalidate")
            return response

    _admin_icons_dir = _admin_dist / "admin-icons"
    if _admin_icons_dir.is_dir():
        app.mount("/admin-icons", StaticFiles(directory=_admin_icons_dir), name="admin-icons")

    @app.get("/", include_in_schema=False)
    @app.get("/login", include_in_schema=False)
    @app.get("/register", include_in_schema=False)
    @app.get("/forgot-password", include_in_schema=False)
    @app.get("/reset-password", include_in_schema=False)
    @app.get("/admin", include_in_schema=False)
    @app.get("/admin/{full_path:path}", include_in_schema=False)
    def admin_spa(full_path: str = ""):
        # /admin/ 下的静态文件（favicon 等）命中即返回，其余一律回 index.html
        if full_path:
            candidate = (_admin_dist / full_path).resolve()
            if candidate.is_file() and _admin_dist in candidate.parents:
                return FileResponse(candidate)
        # index.html 不缓存：避免旧页面引用已失效的资源 hash 导致白屏
        return FileResponse(_admin_dist / "index.html", headers={"Cache-Control": "no-cache"})

    # 根级静态文件（favicon / icons）
    for _static_name in ("favicon.svg", "icons.svg"):
        if (_admin_dist / _static_name).is_file():

            def _serve_static(file_name: str = _static_name):
                return FileResponse(_admin_dist / file_name)

            app.add_api_route(f"/{_static_name}", _serve_static, methods=["GET"], include_in_schema=False)

    # 浏览器会默认请求 /favicon.ico；后台只有 SVG 图标时复用它，避免每次访问都
    # 产生一条无意义的 404（现代浏览器支持以 SVG 作为站点图标）。
    if (_admin_dist / "favicon.svg").is_file():

        @app.get("/favicon.ico", include_in_schema=False)
        def admin_favicon_ico():
            return FileResponse(_admin_dist / "favicon.svg", media_type="image/svg+xml")


# ── 小程序 H5（/h5/）────────────────────────────────────────
# 性能优化：直接StaticFiles挂载hash资源目录（绕过Python路由）
_H5_ASSETS_DIR = Path(__file__).resolve().parent.parent / "南山小程序" / "南山" / "dist" / "build" / "h5" / "assets"
if _H5_ASSETS_DIR.is_dir():
    app.mount("/h5/assets", StaticFiles(directory=str(_H5_ASSETS_DIR)), name="h5-assets")

# 公网 Caddy 把 /h5 转到本服务（与 /api 同一上游），再反代本机 :5173。
# VPS 上没有 HBuilder 进程；不能把 /h5 直接打到 127.0.0.1:5173。
_H5_DEV_ORIGIN = "http://127.0.0.1:5173"
_H5_ROOT = Path(__file__).resolve().parent.parent / "南山小程序" / "南山"
_H5_DIST_CANDIDATES = (
    _H5_ROOT / "dist" / "build" / "h5",
    _H5_ROOT / "unpackage" / "dist" / "build" / "h5",
    _H5_ROOT / "unpackage" / "dist" / "dev" / "h5",
)
_H5_PROXY_OPENER = None


def _h5_opener():
    # HTTP-only：避免 build_opener 默认装 HTTPSHandler 时扫 Windows 证书库卡住 reload
    global _H5_PROXY_OPENER
    if _H5_PROXY_OPENER is None:
        opener = urllib.request.OpenerDirector()
        opener.add_handler(urllib.request.ProxyHandler({}))
        opener.add_handler(urllib.request.HTTPHandler())
        _H5_PROXY_OPENER = opener
    return _H5_PROXY_OPENER


def _h5_dist_dir() -> Path | None:
    for candidate in _H5_DIST_CANDIDATES:
        if (candidate / "index.html").is_file():
            return candidate
    return None


def _h5_from_dist(full_path: str):
    dist = _h5_dist_dir()
    if dist is None:
        return None
    relative = (full_path or "").lstrip("/")
    if relative:
        candidate = (dist / relative).resolve()
        if candidate.is_file() and dist in candidate.parents:
            # 仅对严格校验的内容 hash 产物启用 immutable，其余静态资源采用 must-revalidate
            if _is_verified_hashed_asset(relative):
                return FileResponse(
                    candidate,
                    headers={
                        "Cache-Control": "public, max-age=31536000, immutable",
                    },
                )
            return FileResponse(
                candidate,
                headers={"Cache-Control": "public, max-age=0, must-revalidate"},
            )
        # 带扩展名的文件不存在 → 返回404（不兜底HTML）
        if "." in relative.rsplit("/", 1)[-1]:
            from fastapi import HTTPException

            raise HTTPException(status_code=404)
    # SPA路由（无扩展名）→ 返回index.html
    return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})


def _h5_dev_url(full_path: str, query: str) -> str:
    suffix = (full_path or "").lstrip("/")
    target = f"{_H5_DEV_ORIGIN}/h5/{suffix}" if suffix else f"{_H5_DEV_ORIGIN}/h5/"
    if query:
        # 必须用 request.url.query 原样拼接。str(QueryParams) 会把 Vite
        # `?vue&type=style` 改成 `vue=`，Vue SFC 样式就会以裸 CSS 当 JS 下发，H5 白屏。
        target = f"{target}?{query}"
    return target


def _h5_from_dev(full_path: str, query: str):
    target = _h5_dev_url(full_path, query)
    try:
        with _h5_opener().open(target, timeout=15) as resp:  # M1: 降低 H5 代理超时
            headers = {}
            content_type = resp.headers.get("Content-Type")
            cache = resp.headers.get("Cache-Control")
            if cache:
                headers["Cache-Control"] = cache
            return Response(
                content=resp.read(),
                status_code=getattr(resp, "status", 200),
                media_type=content_type,
                headers=headers,
            )
    except urllib.error.HTTPError as exc:
        return Response(
            content=exc.read(),
            status_code=exc.code,
            media_type=exc.headers.get("Content-Type"),
        )
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


@app.api_route("/h5", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/h5/", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/h5/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
def mini_program_h5(request: Request, full_path: str = ""):
    # 性能修复：优先返回静态构建产物（生产模式），
    # Vite dev server 仅在静态文件不存在时兜底（开发模式）。
    # Vite 代理会导致几百个按需编译模块请求，每个 ~50ms(frp)，累积14-17s。
    disted = _h5_from_dist(full_path)
    if disted is not None:
        return disted
    proxied = _h5_from_dev(full_path, request.url.query)
    if proxied is not None:
        return proxied
    if disted is not None:
        return disted
    return JSONResponse(
        {
            "code": "TT_COMMON_50301",
            "message": "小程序 H5 未启动。请在本机运行 start_dev.py --h5 后刷新。",
            "requestId": get_request_id(),
        },
        status_code=503,
    )


# ── 请求超时保护（M1：sync 路由保护，防止长阻塞耗尽线程池）────
import asyncio


@app.middleware("http")
async def request_timeout_middleware(request: Request, call_next):
    max_seconds = getattr(settings, "MAX_REQUEST_SECONDS", 60.0)
    try:
        return await asyncio.wait_for(call_next(request), timeout=max_seconds)
    except TimeoutError:
        from core.errors import TT_COMMON_50301

        code, _message, _status = TT_COMMON_50301
        return JSONResponse(
            status_code=504,
            content={"code": code, "message": "请求处理超时，请稍后重试", "requestId": get_request_id()},
        )


# ── 请求 ID 中间件 ──────────────────────────────────────────
# 客户端 X-Request-Id 合法（受限字符集/长度）→ 复用；否则服务端生成。
# 响应统一回写 X-Request-Id 头，与错误体 requestId 一致，形成前端↔日志追踪链路。
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


@app.middleware("http")
async def _set_request_id(request: Request, call_next):
    incoming = request.headers.get("X-Request-Id", "")
    request_id = incoming if _REQUEST_ID_RE.fullmatch(incoming) else uuid.uuid4().hex
    set_request_id(request_id)
    response = await call_next(request)
    response.headers["X-Request-Id"] = request_id
    return response


# ── 统一错误处理（全部集中在 core/exception_handlers.py 注册） ──
register_exception_handlers(app)


# ── 健康检查 ─────────────────────────────────────────────────
@app.get("/health", tags=["health"], summary="存活检查（Caddy / 负载均衡探针）")
@app.get("/api/health", tags=["health"], summary="健康检查（DB 连通 + 运行环境）")
def health():
    try:
        with get_cursor() as cur:
            # 仅探活，不暴露用户总数（公开端点不应泄露业务量级）
            cur.execute("SELECT 1")
        # R8: 不再暴露 authProvider/appEnv（公开端点不应泄露内部配置）
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "status": "ok",
                "database": "ok",
                "db": True,
            },
        }
    except Exception:
        # degraded 契约保持不变（HTTP 200 + code=1 + data.status=degraded）；
        # 具体异常（含 DB 连接细节）只进日志，不进响应
        logging.getLogger("nanshan.error").exception("health check degraded request_id=%s", get_request_id())
        return JSONResponse(
            status_code=200,
            content={
                "code": 1,
                "message": "数据库暂不可用",
                "data": {"status": "degraded", "database": "unavailable", "db": False},
            },
        )


def _read_build_info() -> dict:
    """R7.2：真实版本信息——不伪造实际 Schema 版本。

    - requiredSchemaVersion：制品要求的 Schema 版本（代码常量）；
    - actualSchemaVersion：真实迁移台账（public.schema_migrations）最新成功版本，
      无台账/不可读一律 "unverified"，绝不编造版本号；
    - schemaCompatible：真实结构门禁（列/约束定义/索引有效性）实测结果，
      校验失败或数据库不可用时为 False，不虚报兼容。
    """
    import os

    from modules.security import schema_gate

    actual = schema_gate.read_actual_schema_version()
    try:
        structural = schema_gate.check_required_application_schema()
        compatible = bool(structural.get("ok"))
    except Exception:
        compatible = False

    return {
        "buildCommit": os.getenv("GIT_COMMIT", "").strip() or "unknown",
        "requiredSchemaVersion": schema_gate.REQUIRED_APPLICATION_SCHEMA_VERSION,
        "actualSchemaVersion": actual if actual else "unverified",
        "schemaCompatible": compatible,
        "buildTime": os.getenv("BUILD_TIME", "").strip() or "unknown",
    }


@app.get("/health/version", tags=["health"], summary="脱敏发布版本信息")
@app.get("/api/health/version", tags=["health"], summary="脱敏发布版本信息")
def health_version():
    return {"code": 0, "message": "ok", "data": _read_build_info()}


@app.get("/health/live", tags=["health"], summary="存活探针（Liveness）")
@app.get("/api/health/live", tags=["health"], summary="存活探针（Liveness）")
def health_live():
    return {"code": 0, "message": "ok", "data": {"status": "alive"}}


def _header_value(request: Request, name: str) -> str:
    """大小写不敏感地读取请求头（兼容普通 dict 测试桩与 Starlette Headers）。"""
    lname = name.lower()
    for key, val in request.headers.items():
        if str(key).lower() == lname:
            return str(val)
    return ""


def _header_present(request: Request, name: str) -> bool:
    lname = name.lower()
    return any(str(key).lower() == lname for key in request.headers)


def _internal_diagnostics_authorized(request: Request) -> bool:
    """R7.3：内部诊断端点鉴权收紧——APP_ENV=local 不再无条件公开。

    - 配置 INTERNAL_HEALTH_KEY 后必须携带匹配的 X-Internal-Health-Key（常量时间比较），
      本机直连也不例外；
    - 未配置密钥时仅「本机直连」免密：来源为私网/回环地址且不带任何代理转发头
      （X-Forwarded-For / X-Real-IP / Forwarded）。FRP 等公网暴露场景请求必然带
      转发头或来源非私网，必须 401，杜绝把内部依赖/Worker 状态暴露到公网。
    """
    import hmac
    import ipaddress
    import os

    internal_key = (os.getenv("INTERNAL_HEALTH_KEY") or "").strip()
    supplied = _header_value(request, "X-Internal-Health-Key").strip()
    if internal_key:
        return bool(supplied) and hmac.compare_digest(supplied, internal_key)
    # 无密钥配置：仅本机直连（无私网转发头 + 私网/回环来源）可免密。
    # 显式白名单（回环/RFC1918/链路本地/IPv6 ULA），不依赖 ipaddress.is_private
    # ——Python 3.13 起该属性把文档保留段（如 203.0.113.0/24）也判为 private。
    if any(_header_present(request, h) for h in ("X-Forwarded-For", "X-Real-IP", "Forwarded")):
        return False
    host = str(getattr(getattr(request, "client", None), "host", "") or "")
    if host == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    direct_networks = (
        ipaddress.ip_network("127.0.0.0/8"),
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("172.16.0.0/12"),
        ipaddress.ip_network("192.168.0.0/16"),
        ipaddress.ip_network("169.254.0.0/16"),
        ipaddress.ip_network("::1/128"),
        ipaddress.ip_network("fc00::/7"),
        ipaddress.ip_network("fe80::/10"),
    )
    return any(ip in net for net in direct_networks)


def _require_internal_diagnostics(request: Request) -> None:
    if not _internal_diagnostics_authorized(request):
        from core.errors import TT_COMMON_40101, BizError

        code, _, status = TT_COMMON_40101
        raise BizError(code, "需要内部健康检查凭据", status)


@app.get("/health/ready", tags=["health"], summary="就绪探针（Readiness：DB + Schema + Redis）")
@app.get("/api/health/ready", tags=["health"], summary="就绪探针（Readiness：DB + Schema + Redis）")
def health_ready():
    """R7.3 分层就绪：核心（DB/Schema）故障才 503，非核心依赖故障只降级对应层级。

    tiers 五级：serviceAlive / businessReady / aiChatReady / aiEvalReady /
    securityDeliveryReady——AI 对话层（Agent/Redis/Chat Worker）故障不得
    停用普通业务（返回 200，仅 aiChatReady=false）。
    """
    from modules.ops import health_diagnostics

    out = health_diagnostics.collect_ai_chat_health()
    tiers = out.get("readiness") or {}
    if settings.AI_RUNTIME_ENABLED:
        from modules.ai_runtime.security import RuntimeFailure
        from modules.ai_runtime.snapshots import cache

        try:
            cache.current()
        except RuntimeFailure:
            tiers.update(aiChatReady=False, aiEvalReady=False)
    redis_ready = out.get("redisReady")
    checks: dict = {
        "database": "ok" if out.get("databaseReady") else "unavailable",
        "schema": "ok" if out.get("schemaCompatible") else "mismatch",
        "redis": "skipped" if redis_ready is None else ("ok" if redis_ready else "unavailable"),
        "tiers": tiers,
    }
    if not tiers.get("businessReady"):
        return JSONResponse(status_code=503, content={"code": 1, "message": "not ready", "data": checks})
    return {"code": 0, "message": "ok", "data": checks}


@app.get("/health/deps", tags=["health"], summary="依赖与 Worker 健康详情（需管理员或内部密钥）")
@app.get("/api/health/deps", tags=["health"], summary="依赖与 Worker 健康详情（需管理员或内部密钥）")
def health_deps(request: Request):
    # R7.3：APP_ENV=local 不再无条件公开——FRP 公网暴露场景必须鉴权
    _require_internal_diagnostics(request)

    from modules.security.maintenance import get_security_maintenance_status

    storage_writable = False
    try:
        media_root = settings.media_root_path
        media_root.mkdir(parents=True, exist_ok=True)
        probe = media_root / ".health_write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        storage_writable = True
    except Exception:
        storage_writable = False

    ai_status = "unconfigured"
    ai_base = str(getattr(settings, "AI_AGENT_BASE", "") or "").strip()
    if ai_base:
        try:
            req = urllib.request.Request(f"{ai_base.rstrip('/')}/health", method="GET")
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                ai_status = "ok" if resp.status == 200 else f"http_{resp.status}"
        except Exception:
            ai_status = "unreachable"

    ready_resp = health_ready()
    ready_data = ready_resp["data"] if isinstance(ready_resp, dict) else {"status": "degraded"}
    return {
        "code": 0,
        "message": "ok",
        "data": {
            "dependencies": ready_data,
            "aiAgent": ai_status,
            "storageWritable": storage_writable,
            "securityMaintenance": get_security_maintenance_status(),
            "version": _read_build_info(),
        },
    }


@app.get("/metrics", tags=["health"], summary="Prometheus 监控指标（需管理员或内部密钥）")
def prometheus_metrics(request: Request):
    from fastapi.responses import PlainTextResponse

    from core.observability import collect_cross_process_worker_metrics, metrics

    _require_internal_diagnostics(request)
    return PlainTextResponse(
        metrics.render_prometheus(worker_queue_counts=collect_cross_process_worker_metrics()),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


@app.get("/health/ai-chat", tags=["health"], summary="AI Chat 专项诊断（16 项清单 + 5 级就绪，需内部凭据）")
@app.get("/api/health/ai-chat", tags=["health"], summary="AI Chat 专项诊断（16 项清单 + 5 级就绪，需内部凭据）")
def health_ai_chat(request: Request):
    """R7.3：AI Chat 16 项证据化诊断清单 + 5 级就绪隔离（详细内部信息仅授权开放）。"""
    _require_internal_diagnostics(request)
    from modules.ops import health_diagnostics

    return {"code": 0, "message": "ok", "data": health_diagnostics.collect_ai_chat_health()}


if __name__ == "__main__":
    assert_environment()
    import uvicorn

    print(f"tech-transfer-service listening on http://{settings.HOST}:{settings.PORT}")
    print(f"  API prefix: {settings.API_PREFIX}")
    print(f"  Health:     http://127.0.0.1:{settings.PORT}/health")
    print(f"  API health: http://127.0.0.1:{settings.PORT}/api/health")
    print(f"  Bootstrap:  POST http://127.0.0.1:{settings.PORT}{settings.API_PREFIX}/auth/bootstrap")
    print(f"  Get Me:     GET  http://127.0.0.1:{settings.PORT}{settings.API_PREFIX}/me")
    uvicorn.run(
        "app:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG or settings.is_local,  # local reload picks up AI_FEATURE_ENABLED
        # 生产环境多 worker 提升吞吐并隔离阻塞；本地 reload 模式不支持多 worker
        workers=settings.UVICORN_WORKERS if not (settings.DEBUG or settings.is_local) else 1,
    )
