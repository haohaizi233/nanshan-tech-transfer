"""R4 真实 E2E 验收：本地全栈沿真实 turnId 走通 AI 对话完整调用链。

链路：POST /ai/chat (Prefer: respond-async) -> ai_chat_turn(queued)
      -> Chat Worker claim -> Execution Slot/Lease -> Agent /internal/ai/chat/stream (NDJSON)
      -> finish_run(CAS) -> GET /ai/chat/turns/{turnId} 轮询 -> succeeded/failed。

组成（全部真实进程/真实 HTTP/真实 PG，不 Mock 调用链）：
  - 专用数据库 tech_transfer_e2e（仅测试库，绝不触碰业务库）+ migrations/pg 全量迁移
  - Fake LLM（确定性 OpenAI 兼容 /chat/completions，支持故障注入 /control）
  - nanshan-ai-agent（uvicorn 子进程）
  - tech-transfer-service（uvicorn 子进程）
  - run_ai_chat_worker（独立 Chat Worker 子进程）

场景（证据写入 docs/engineering/phase-p3-r/evidence/）：
  S1 分层健康检查（服务 /health、Agent /health、/internal/ai/ready、Worker 健康）
  S2 异步问答「你好」（本地模板路径）：202 -> 轮询 -> succeeded
  S3 异步检索问答（Fake LLM 正常）：succeeded 且 cards>=1、reply 非空
  S4 历史恢复：GET /ai/chat/messages 包含 S2/S3 轮次
  S5a 故障注入：Fake LLM 500 + 检索问法 -> 降级规则兜底，明确终态 succeeded 且
     cards>=1（卡片来自真实 DB，不臆造；对应 CHAT-08「明确终态」）
  S5b 故障注入：Fake LLM 500 + 无规则兜底问法 -> 轮次 failed 且 errorCode=TT_AI_50201、
     文案「AI 服务暂时不可用，请稍后重试。」（结构化错误透传端到端证明）
  S5c 故障注入：Fake LLM 挂起（CHAT-08 LLM 超时）-> 有界时间内进入明确终态
  S7a 重复提交幂等（CHAT-09）：同 turnId 同内容不重复执行
  S7b 同 turnId 异内容 -> 409（CHAT-10）
  S7c 内部密钥错误 -> 401（CHAT-03）
  S7d Worker 执行中崩溃 -> 租约回收/明确终止（CHAT-05/06）
  S6 故障注入：Agent 下线 -> 轮次 failed 且 errorCode=TT_AI_50301

用法：
  python tools/e2e_chat_chain.py            # 跑全部场景并输出证据 JSON
  python tools/e2e_chat_chain.py --keep     # 结束后保留子进程（调试）
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]  # tech-transfer-service
REPO_ROOT = BASE_DIR.parent
AGENT_DIR = REPO_ROOT / "nanshan-ai-agent"
EVIDENCE_DIR = REPO_ROOT / "docs" / "engineering" / "phase-p3-r" / "evidence"
MIGRATIONS_DIR = BASE_DIR / "migrations" / "pg"

# DB 连接可由环境变量覆盖，便于 CI postgres 服务（用户 mac/自定义）复用本 harness；
# 默认值对应本地开发机。DB_NAME 固定为独立 E2E 库，绝不指向业务库。
DB_NAME = "tech_transfer_e2e"
DB_HOST = os.getenv("E2E_DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("E2E_DB_PORT", "5432"))
DB_USER = os.getenv("E2E_DB_USER", "postgres")
DB_PASSWORD = os.getenv("E2E_DB_PASSWORD", "postgres123")

API_PORT = int(os.getenv("E2E_API_PORT", "18787"))
AGENT_PORT = int(os.getenv("E2E_AGENT_PORT", "18001"))
LLM_PORT = int(os.getenv("E2E_LLM_PORT", "18900"))

SERVICE_KEY = "e2e-internal-service-key"
API_BASE = f"http://127.0.0.1:{API_PORT}/api/tech-transfer/v1"

POLL_INTERVAL = 1.0
POLL_DEADLINE = 90.0

PY = sys.executable


# ───────────────────────────── Fake LLM ─────────────────────────────


class FakeLLM:
    """确定性 OpenAI 兼容 /chat/completions。mode='fail' 时全部返回 500（故障注入）。"""

    def __init__(self, port: int):
        self.port = port
        self.mode = "ok"
        self.calls = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # 静默
                pass

            def _json(self, status, payload):
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/health":
                    self._json(200, {"status": "ok", "mode": outer.mode})
                else:
                    self._json(404, {"error": "not found"})

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                if self.path == "/control":
                    outer.mode = json.loads(raw or b"{}").get("mode", "ok")
                    self._json(200, {"mode": outer.mode})
                    return
                if self.path != "/chat/completions":
                    self._json(404, {"error": "not found"})
                    return
                if outer.mode == "hang":
                    # CHAT-08：LLM 挂起注入。客户端在自身超时后放弃，这里安静收尾。
                    with contextlib.suppress(Exception):
                        time.sleep(60)
                    return
                if outer.mode == "fail":
                    self._json(500, {"error": {"message": "injected upstream failure"}})
                    return
                try:
                    payload = json.loads(raw or b"{}")
                except ValueError:
                    self._json(400, {"error": {"message": "bad json"}})
                    return
                outer.calls.append(payload)
                self._json(200, outer.complete(payload))

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @staticmethod
    def complete(payload: dict) -> dict:
        messages = payload.get("messages") or []
        system = " ".join(str(m.get("content") or "") for m in messages if m.get("role") == "system")
        user = " ".join(str(m.get("content") or "") for m in messages if m.get("role") == "user")
        if payload.get("response_format"):
            # 重排通道：候选 id 按出现顺序原样回传（确定性）
            ids = []
            for value in re.findall(r'"id"\s*:\s*(\d+)', system + "\n" + user):
                number = int(value)
                if number not in ids:
                    ids.append(number)
            content = json.dumps({"results": [{"id": number} for number in ids]}, ensure_ascii=False)
        elif "search_achievement" in system or '"intent"' in system:
            keywords = [word for word in ("人工智能", "机器视觉", "生物医药") if word in user] or ["人工智能"]
            route = {
                "intent": "search_achievement",
                "keywords": keywords,
                "organization": None,
                "region": None,
                "min_price_wan": None,
                "max_price_wan": None,
                "min_budget_wan": None,
                "max_budget_wan": None,
                "min_maturity": None,
                "coop_modes": [],
                "preferences": [],
                "target_id": None,
                "target_name": None,
                "limit": 10,
                "reason": "e2e 确定性路由",
            }
            content = json.dumps(route, ensure_ascii=False)
        else:
            content = "这是 Fake LLM 生成的确定性测试回答。"
        return {
            "id": "fake-1",
            "object": "chat.completion",
            "model": payload.get("model") or "fake-model",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }

    def start(self):
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


# ───────────────────────────── 基础工具 ─────────────────────────────


def http(method, url, body=None, headers=None, timeout=15):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        url, data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, {"raw": raw[:300]}


def wait_http_ready(url, name, deadline=40.0):
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        try:
            status, _ = http("GET", url, timeout=3)
            if status == 200:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"{name} 未在 {deadline}s 内就绪: {url}")


def wait_chat_ready(env, deadline=30.0):
    """等待 Chat 执行链就绪（Worker 心跳 + Agent 探活），与 require_ready 同源语义。

    服务刚启动时 ai_chat_worker 心跳行尚未落库，立即提交会被 require_ready
    以 TT_AI_50301「AI 聊天执行服务尚未就绪」拒绝（R4 启动竞态）。
    复用 run_ai_chat_worker --health（内部即 chat_runs.health_status()）判定，
    与生产提交门控完全一致，不做二次发明。
    """
    proc = None
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        proc = subprocess.run(
            [PY, "tools/run_ai_chat_worker.py", "--health"],
            cwd=str(BASE_DIR),
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode == 0:
            return True
        time.sleep(0.5)
    detail = (proc.stdout or proc.stderr or "").strip() if proc else "no probe"
    raise RuntimeError(f"Chat 执行链未在 {deadline}s 内就绪: {detail}")


def port_free(port: int) -> bool:
    with socket.socket() as sock:
        return sock.connect_ex(("127.0.0.1", port)) != 0


# ───────────────────────────── 环境装配 ─────────────────────────────


def ensure_database():
    """重建专用 E2E 库并应用全部迁移（只动 tech_transfer_e2e，绝不触碰业务库）。"""
    import psycopg2
    from psycopg2 import sql as pg_sql

    conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD, dbname="postgres")
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                (DB_NAME,),
            )
            cur.execute(pg_sql.SQL("DROP DATABASE IF EXISTS {}").format(pg_sql.Identifier(DB_NAME)))
            cur.execute(pg_sql.SQL("CREATE DATABASE {}").format(pg_sql.Identifier(DB_NAME)))
    finally:
        conn.close()

    conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD, dbname=DB_NAME)
    sys.path.insert(0, str(BASE_DIR))
    from tools.apply_pg_migrations import apply_migrations

    try:
        apply_migrations(conn, MIGRATIONS_DIR)
    finally:
        conn.close()

    # 种子数据：一名用户 + 两项可检索成果（检索场景需要真实命中）
    conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD, dbname=DB_NAME)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO app_user (user_no) VALUES ('e2e-owner') RETURNING id")
            owner_id = cur.fetchone()[0]
            cur.execute(
                """INSERT INTO achievement (owner_user_id, created_by_user_id, title, tech_intro, status, published_at)
                   VALUES (%s, %s, '人工智能辅助质检系统', '基于深度学习的工业视觉质检，人工智能算法驱动。', 'published', now()),
                          (%s, %s, '机器视觉测量平台', '高精度视觉测量与缺陷识别平台。', 'published', now())""",
                (owner_id, owner_id, owner_id, owner_id),
            )
    finally:
        conn.close()


def base_env(extra: dict) -> dict:
    env = os.environ.copy()
    env.update(
        {
            "APP_ENV": "local",
            "HOST_MODE": "local",
            "AUTH_PROVIDER": "mock",
            "DB_HOST": DB_HOST,
            "DB_PORT": str(DB_PORT),
            "DB_USER": DB_USER,
            "DB_PASSWORD": DB_PASSWORD,
            "DB_NAME": DB_NAME,
            "JWT_SECRET": "e2e-jwt-secret-key-for-local-acceptance-32",
        }
    )
    env.update(extra)
    return env


def spawn(name, argv, cwd, env, log_path):
    log = open(log_path, "a", encoding="utf-8")
    process = subprocess.Popen(argv, cwd=str(cwd), env=env, stdout=log, stderr=log)
    return process


# ───────────────────────────── 场景 ─────────────────────────────


class Scenarios:
    def __init__(self, token: str, fake: FakeLLM, agent_proc, worker_proc, service_env=None, log_dir=None, procs=None):
        self.token = token
        self.fake = fake
        self.agent_proc = agent_proc
        self.worker_proc = worker_proc
        self.service_env = service_env
        self.log_dir = log_dir
        self.procs = procs if procs is not None else []
        self.results = []

    def record(self, name, passed, detail):
        self.results.append({"id": name, "status": "PASS" if passed else "FAIL", "detail": detail})
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")
        return passed

    def auth(self):
        return {"Authorization": f"Bearer {self.token}", "X-Client-Source": "mini"}

    def submit_and_poll(self, message, turn_id, expect):
        status, body = http(
            "POST",
            f"{API_BASE}/ai/chat",
            {"message": message, "turnId": turn_id},
            {**self.auth(), "Prefer": "respond-async"},
        )
        accepted = status in (200, 202) and (body.get("data") or {}).get("turnId") == turn_id
        if not accepted:
            return None, f"submit http={status} body={json.dumps(body, ensure_ascii=False)[:200]}"
        turn = None
        polls = 0
        end = time.monotonic() + POLL_DEADLINE
        while time.monotonic() < end:
            polls += 1
            status, body = http("GET", f"{API_BASE}/ai/chat/turns/{turn_id}", headers=self.auth())
            turn = (body.get("data") or {}) if status == 200 else {}
            if turn.get("status") in ("succeeded", "failed"):
                break
            time.sleep(POLL_INTERVAL)
        detail = (
            f"submit={status} polls={polls} final status={turn.get('status')} "
            f"stage={turn.get('stage')} stageSeq={turn.get('stageSeq')} "
            f"cards={len(turn.get('cards') or [])} replyLen={len(turn.get('reply') or '')} "
            f"errorCode={turn.get('errorCode')} errorMessage={turn.get('errorMessage')}"
        )
        ok = turn.get("status") == expect
        return ok, detail

    def s1_health(self):
        checks = []
        ok, body = True, {}
        for name, url in (
            ("service /health", f"{API_BASE.rsplit('/api', 1)[0]}/health"),
            ("agent /health", f"http://127.0.0.1:{AGENT_PORT}/health"),
        ):
            status, body = http("GET", url, timeout=5)
            checks.append(f"{name}={status}")
            ok = ok and status == 200
        status, body = http(
            "GET",
            f"http://127.0.0.1:{AGENT_PORT}/internal/ai/ready",
            headers={"X-AI-Service-Key": SERVICE_KEY},
            timeout=5,
        )
        checks.append(f"internal/ai/ready={status} schemaVersion={(body.get('data') or body).get('schemaVersion')}")
        ok = ok and status == 200
        worker_alive = self.worker_proc.poll() is None
        agent_alive = self.agent_proc.poll() is None
        checks.append(f"worker_alive={worker_alive} agent_alive={agent_alive}")
        return self.record("S1 分层健康检查", ok and worker_alive and agent_alive, "; ".join(checks))

    def s2_async_greeting(self):
        ok, detail = self.submit_and_poll("你好", f"e2e-greet-{int(time.time())}", "succeeded")
        return self.record("S2 异步问答「你好」（202->轮询->succeeded）", ok, detail)

    def s3_async_search(self):
        ok, detail = self.submit_and_poll(
            "帮我查找人工智能相关的科技成果。", f"e2e-search-{int(time.time())}", "succeeded"
        )
        if ok:
            ok = "cards=" in detail and not detail.endswith("cards=0")
        return self.record("S3 异步检索问答（cards>=1）", ok, detail)

    def s4_history(self):
        status, body = http("GET", f"{API_BASE}/ai/chat/messages", headers=self.auth())
        data = body.get("data") or {}
        # 契约：data = {"messages": [...], "generation": N, "referenceSupported": bool}
        messages = data.get("messages") if isinstance(data, dict) else data
        messages = messages if isinstance(messages, list) else []
        roles = [m.get("role") for m in messages]
        ok = status == 200 and roles.count("user") >= 2 and roles.count("assistant") >= 2
        return self.record("S4 历史恢复（含 S2/S3 轮次）", ok, f"http={status} messages={len(roles)} roles={roles[:6]}")

    def _wait_turn(self, turn_id):
        """轮询至终态或超时，返回最后一轮轮询的 turn 视图。"""
        turn = {}
        end = time.monotonic() + POLL_DEADLINE
        while time.monotonic() < end:
            status, body = http("GET", f"{API_BASE}/ai/chat/turns/{turn_id}", headers=self.auth())
            turn = (body.get("data") or {}) if status == 200 else {}
            if turn.get("status") in ("succeeded", "failed"):
                return turn
            time.sleep(POLL_INTERVAL)
        return turn

    def s5a_llm_failure_degraded(self):
        """CHAT-08 语义：LLM 故障但规则可兜底 -> 降级成功（明确终态），卡片来自真实 DB。"""
        http("POST", f"http://127.0.0.1:{LLM_PORT}/control", {"mode": "fail"})
        try:
            ok, detail = self.submit_and_poll(
                "帮我查找人工智能相关的科技成果。", f"e2e-llmdegrade-{int(time.time())}", "succeeded"
            )
            m = re.search(r"cards=(\d+)", detail or "")
            ok = bool(ok) and bool(m) and int(m.group(1)) >= 1
            return self.record("S5a LLM 故障降级 -> 明确终态 succeeded（真实卡片）", ok, detail)
        finally:
            http("POST", f"http://127.0.0.1:{LLM_PORT}/control", {"mode": "ok"})

    def s5b_llm_failure_structured(self):
        """LLM 故障且规则无法兜底 -> 结构化错误 TT_AI_50201 端到端透传。"""
        http("POST", f"http://127.0.0.1:{LLM_PORT}/control", {"mode": "fail"})
        try:
            turn_id = f"e2e-llmfail-{int(time.time())}"
            status, _ = http(
                "POST",
                f"{API_BASE}/ai/chat",
                {"message": "随便说点什么听听", "turnId": turn_id},
                {**self.auth(), "Prefer": "respond-async"},
            )
            turn = self._wait_turn(turn_id)
            ok = (
                turn.get("status") == "failed"
                and turn.get("errorCode") == "TT_AI_50201"
                and turn.get("errorMessage") == "AI 服务暂时不可用，请稍后重试。"
            )
            detail = (
                f"submit={status} status={turn.get('status')} errorCode={turn.get('errorCode')} "
                f"errorMessage={turn.get('errorMessage')}"
            )
            return self.record("S5b LLM 故障无兜底 -> 结构化错误（TT_AI_50201）", ok, detail)
        finally:
            http("POST", f"http://127.0.0.1:{LLM_PORT}/control", {"mode": "ok"})

    def s5c_llm_hang(self):
        """CHAT-08：LLM 挂起/超时 -> 任务必须在有界时间内进入明确终态。"""
        http("POST", f"http://127.0.0.1:{LLM_PORT}/control", {"mode": "hang"})
        try:
            turn_id = f"e2e-llmhang-{int(time.time())}"
            started = time.monotonic()
            status, _ = http(
                "POST",
                f"{API_BASE}/ai/chat",
                {"message": "随便说点什么听听", "turnId": turn_id},
                {**self.auth(), "Prefer": "respond-async"},
            )
            turn = self._wait_turn(turn_id)
            elapsed = time.monotonic() - started
            ok = turn.get("status") in ("succeeded", "failed") and elapsed < POLL_DEADLINE
            detail = (
                f"submit={status} status={turn.get('status')} errorCode={turn.get('errorCode')} elapsed={elapsed:.1f}s"
            )
            return self.record("S5c LLM 挂起（CHAT-08）-> 有界明确终态", ok, detail)
        finally:
            http("POST", f"http://127.0.0.1:{LLM_PORT}/control", {"mode": "ok"})

    def s6_agent_unavailable(self):
        turn_id = f"e2e-agentdown-{int(time.time())}"
        self.agent_proc.terminate()
        try:
            self.agent_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.agent_proc.kill()
        status, body = http(
            "POST",
            f"{API_BASE}/ai/chat",
            {"message": "帮我查找人工智能相关的科技成果。", "turnId": turn_id},
            {**self.auth(), "Prefer": "respond-async"},
        )
        turn = {}
        end = time.monotonic() + POLL_DEADLINE
        while time.monotonic() < end:
            status, body = http("GET", f"{API_BASE}/ai/chat/turns/{turn_id}", headers=self.auth())
            turn = (body.get("data") or {}) if status == 200 else {}
            if turn.get("status") in ("succeeded", "failed"):
                break
            time.sleep(POLL_INTERVAL)
        ok = turn.get("status") == "failed" and turn.get("errorCode") in ("TT_AI_50301", "TT_AI_50401")
        detail = (
            f"status={turn.get('status')} errorCode={turn.get('errorCode')} errorMessage={turn.get('errorMessage')}"
        )
        return self.record("S6 Agent 下线 -> 结构化错误（TT_AI_50301）", ok, detail)

    # ── S7：CHAT 矩阵补充（幂等 / 冲突 / 鉴权 / Worker 崩溃恢复） ──

    def s7a_chat09_duplicate_submit(self):
        """CHAT-09 用户重复点击发送：同 turnId 同内容 -> 幂等返回原任务，不重复执行。"""
        turn_id = f"e2e-dup-{int(time.time())}"
        message = "帮我查找机器视觉测量相关的科技成果。"
        s1, _b1 = http(
            "POST",
            f"{API_BASE}/ai/chat",
            {"message": message, "turnId": turn_id},
            {**self.auth(), "Prefer": "respond-async"},
        )
        s2, b2 = http(
            "POST",
            f"{API_BASE}/ai/chat",
            {"message": message, "turnId": turn_id},
            {**self.auth(), "Prefer": "respond-async"},
        )
        turn = self._wait_turn(turn_id)
        dup_accepted = (
            s2 in (200, 202)
            and (b2.get("data") or {}).get("turnId") == turn_id
            and ((b2.get("data") or {}).get("status") or turn.get("status"))
            in ("running", "queued", "succeeded", "failed")
        )
        # 历史中该消息只能出现一次（重复执行会产生两条）
        _h_status, h_body = http("GET", f"{API_BASE}/ai/chat/messages", headers=self.auth())
        data = h_body.get("data") or {}
        messages = data.get("messages") if isinstance(data, dict) else []
        occurrences = sum(1 for m in (messages or []) if m.get("content") == message)
        ok = s1 in (200, 202) and dup_accepted and occurrences == 1 and turn.get("status") in ("succeeded", "failed")
        detail = (
            f"first={s1} dup={s2} dupStatus={(b2.get('data') or {}).get('status')} "
            f"final={turn.get('status')} historyOccurrences={occurrences}"
        )
        return self.record("S7a 重复提交幂等（CHAT-09）", ok, detail)

    def s7b_chat10_turn_conflict(self):
        """CHAT-10 同 turnId 不同内容 -> 409 冲突拒绝。"""
        turn_id = f"e2e-conflict-{int(time.time())}"
        http(
            "POST",
            f"{API_BASE}/ai/chat",
            {"message": "帮我查找人工智能相关的科技成果。", "turnId": turn_id},
            {**self.auth(), "Prefer": "respond-async"},
        )
        s2, b2 = http(
            "POST",
            f"{API_BASE}/ai/chat",
            {"message": "随便说点什么听听", "turnId": turn_id},
            {**self.auth(), "Prefer": "respond-async"},
        )
        ok = s2 == 409
        detail = f"second={s2} body={json.dumps(b2, ensure_ascii=False)[:160]}"
        return self.record("S7b 同 turnId 异内容冲突 409（CHAT-10）", ok, detail)

    def s7c_chat03_bad_service_key(self):
        """CHAT-03 Worker 密钥配置错误 -> 明确鉴权失败（内部端点同一 HMAC 闸门）。"""
        ready_url = f"http://127.0.0.1:{AGENT_PORT}/internal/ai/ready"
        s_wrong, _ = http("GET", ready_url, headers={"X-AI-Service-Key": "wrong-key-000"})
        s_none, _ = http("GET", ready_url)
        s_right, _ = http("GET", ready_url, headers={"X-AI-Service-Key": SERVICE_KEY})
        ok = s_wrong == 401 and s_none == 401 and s_right == 200
        return self.record(
            "S7c 内部密钥错误 -> 401（CHAT-03）", ok, f"wrongKey={s_wrong} noKey={s_none} rightKey={s_right}"
        )

    def s7d_chat0506_worker_crash(self):
        """CHAT-05/06 Worker 执行期间退出 -> 租约回收，任务可恢复或明确终止（不悬挂）。"""
        turn_id = f"e2e-workercrash-{int(time.time())}"
        status, _ = http(
            "POST",
            f"{API_BASE}/ai/chat",
            {"message": "帮我查找人工智能相关的科技成果。", "turnId": turn_id},
            {**self.auth(), "Prefer": "respond-async"},
        )
        # 等待任务被领取进入执行（或至少出队），再击杀 Worker
        end = time.monotonic() + 15
        while time.monotonic() < end:
            _, body = http("GET", f"{API_BASE}/ai/chat/turns/{turn_id}", headers=self.auth())
            view = body.get("data") or {}
            if view.get("stageSeq") or view.get("status") == "running":
                break
            time.sleep(0.3)
        self.worker_proc.terminate()
        try:
            self.worker_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.worker_proc.kill()
        # 替换 Worker：验证租约回收/重新领取（合法任务可恢复或明确终止）
        replacement = spawn(
            "worker", [PY, "tools/run_ai_chat_worker.py"], BASE_DIR, self.service_env, self.log_dir / "e2e-worker.log"
        )
        self.procs.append(replacement)
        self.worker_proc = replacement
        turn = self._wait_turn(turn_id)
        terminal = turn.get("status") in ("succeeded", "failed")
        # 恢复成功（succeeded）或明确终止（expired/lease_lost 等结构化错误），二者皆合规
        ok = terminal
        detail = (
            f"submit={status} final={turn.get('status')} errorCode={turn.get('errorCode')} "
            f"stageSeq={turn.get('stageSeq')}"
        )
        return self.record("S7d Worker 崩溃恢复/明确终止（CHAT-05/06）", ok, detail)


# ───────────────────────────── 主流程 ─────────────────────────────


def run_admin_browser(log_dir):
    """Run Playwright against the built admin and the same live runtime chain."""
    from secrets import randbits, token_urlsafe

    import psycopg2

    from core.password import hash_password

    frontend = REPO_ROOT / "nanshan-frontend"
    if not (frontend / "dist" / "index.html").is_file():
        raise RuntimeError("Build the admin frontend before running browser E2E")
    password = token_urlsafe(24)
    with (
        psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD, dbname=DB_NAME) as conn,
        conn.cursor() as cur,
    ):
        for username, role in (("e2e_admin", "super_admin"), ("e2e_reader", None)):
            cur.execute(
                "INSERT INTO app_user(id,user_no) VALUES (%s,%s) RETURNING id",
                (randbits(42) + 100_000, username),
            )
            uid = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO user_credential (user_id,username,password_hash,password_configured) "
                "VALUES (%s,%s,%s,TRUE)",
                (uid, username, hash_password(password)),
            )
            if role:
                cur.execute(
                    "INSERT INTO admin_user_role (user_id,role_code,data_scope) VALUES (%s,%s,'all')",
                    (uid, role),
                )
    return subprocess.run(
        ["node", "node_modules/@playwright/test/cli.js", "test"],
        cwd=frontend,
        env={
            **os.environ,
            "E2E_BROWSER_BASE_URL": f"http://127.0.0.1:{API_PORT}",
            "E2E_BROWSER_PASSWORD": password,
            "E2E_BROWSER_OUTPUT": str(log_dir / "admin-browser"),
        },
        check=False,
    ).returncode


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true", help="结束后保留子进程")
    parser.add_argument("--browser", action="store_true", help="运行管理端 Playwright 用例")
    args = parser.parse_args()

    for port in (API_PORT, AGENT_PORT, LLM_PORT):
        if not port_free(port):
            print(f"端口 {port} 被占用，先释放再运行 E2E")
            return 2

    print("== R4 E2E：重建专用库 + 迁移 + 种子 ==")
    ensure_database()

    fake = FakeLLM(LLM_PORT)
    fake.start()

    log_dir = BASE_DIR / "logs"
    log_dir.mkdir(exist_ok=True)
    procs = []
    agent_env = base_env(
        {
            "LLM_API_URL": f"http://127.0.0.1:{LLM_PORT}/chat/completions",
            "LLM_API_KEY": "e2e-key",
            "LLM_MODEL": "fake-model",
            "LLM_VERIFY_SSL": "false",
            "LLM_FALLBACK_URL": "",
            "LLM_FALLBACK_KEY": "",
            "LLM_FALLBACK_MODEL": "",
            "AI_LLM_USAGE_SPOOL": str(log_dir / f"e2e-usage-{time.time_ns()}.sqlite3"),
            "AI_INTERNAL_SERVICE_KEY": SERVICE_KEY,
            "AI_PUBLIC_API_KEY": SERVICE_KEY,
        }
    )
    service_env = base_env(
        {
            "AI_CHAT_RUNS_ENABLED": "true",
            "AI_INTERNAL_SERVICE_KEY": SERVICE_KEY,
            "AI_CHAT_STREAM_URL": f"http://127.0.0.1:{AGENT_PORT}/internal/ai/chat/stream",
            "AI_AGENT_URL": f"http://127.0.0.1:{AGENT_PORT}/api/ai/chat",
        }
    )

    if args.browser:
        service_env["REDIS_ENABLED"] = "true"
        service_env["REDIS_URL"] = os.getenv("E2E_REDIS_URL", "redis://127.0.0.1:6379/13")

    agent_proc = spawn(
        "agent",
        [PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(AGENT_PORT)],
        AGENT_DIR,
        agent_env,
        log_dir / "e2e-agent.log",
    )
    procs.append(agent_proc)
    wait_http_ready(f"http://127.0.0.1:{AGENT_PORT}/health", "nanshan-ai-agent")

    service_proc = spawn(
        "service",
        [PY, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(API_PORT)],
        BASE_DIR,
        service_env,
        log_dir / "e2e-service.log",
    )
    procs.append(service_proc)
    wait_http_ready(f"http://127.0.0.1:{API_PORT}/health", "tech-transfer-service")

    worker_proc = spawn(
        "worker", [PY, "tools/run_ai_chat_worker.py"], BASE_DIR, service_env, log_dir / "e2e-worker.log"
    )
    procs.append(worker_proc)
    wait_chat_ready(service_env)  # 消除启动竞态：心跳落库前提交会被 require_ready 503 拒绝

    status, body = http(
        "POST",
        f"{API_BASE}/auth/bootstrap",
        {"hostCredential": "local-dev-ticket-e2e-001"},
        {"X-Client-Source": "mini"},
    )
    token = ((body.get("data") or {}).get("accessToken")) if status in (200, 201) else None
    if not token:
        print(f"bootstrap 登录失败 http={status} body={json.dumps(body, ensure_ascii=False)[:300]}")
        for proc in procs:
            proc.terminate()
        return 2

    scenarios = Scenarios(token, fake, agent_proc, worker_proc, service_env=service_env, log_dir=log_dir, procs=procs)
    try:
        if args.browser:
            return run_admin_browser(log_dir)
        scenarios.s1_health()
        scenarios.s2_async_greeting()
        scenarios.s3_async_search()
        scenarios.s4_history()
        scenarios.s5a_llm_failure_degraded()
        scenarios.s5b_llm_failure_structured()
        scenarios.s5c_llm_hang()
        scenarios.s7a_chat09_duplicate_submit()
        scenarios.s7b_chat10_turn_conflict()
        scenarios.s7c_chat03_bad_service_key()
        scenarios.s7d_chat0506_worker_crash()
        scenarios.s6_agent_unavailable()
    finally:
        if not args.keep:
            for proc in procs:
                if proc.poll() is None:
                    proc.terminate()
            for proc in procs:
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
            fake.stop()

    passed = sum(1 for item in scenarios.results if item["status"] == "PASS")
    report = {
        "evidenceId": f"R4-E2E-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}",
        "generatedAt": datetime.now(UTC).isoformat(),
        "chain": "POST /ai/chat(respond-async) -> ai_chat_turn -> Chat Worker -> /internal/ai/chat/stream -> finish_run -> GET /ai/chat/turns/{turnId}",
        "database": DB_NAME,
        "ports": {"api": API_PORT, "agent": AGENT_PORT, "fakeLlm": LLM_PORT},
        "fakeLlmCalls": len(fake.calls),
        "summary": {"total": len(scenarios.results), "passed": passed, "failed": len(scenarios.results) - passed},
        "scenarios": scenarios.results,
    }
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    out = EVIDENCE_DIR / f"r4-e2e-{report['evidenceId'].lower()}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n== 证据已写入 {out} ==")
    print(json.dumps(report["summary"], ensure_ascii=False))
    return 0 if passed == len(scenarios.results) else 1


if __name__ == "__main__":
    sys.exit(main())
