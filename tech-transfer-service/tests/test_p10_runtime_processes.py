"""Real PostgreSQL, admin HTTP, Agent, workers, and OpenAI-compatible HTTP providers."""

from __future__ import annotations

import hashlib
import json
import os
import site
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from psycopg2.extensions import parse_dsn

from core.password import hash_password
from modules.ai.evaluation import DIMENSIONS
from tests.test_migrations_fresh_replay import PG_DSN
from tests.test_migrations_fresh_replay import fresh_db as fresh_db
from tests.test_migrations_fresh_replay import migrated_db as migrated_db
from tests.test_phase_p4_r3_release_postgres import API, PASSWORD, _issue, _prepare
from tests.test_phase_p4_r4_usage_processes import free_port
from tools.e2e_chat_chain import wait_http_ready

BACKEND = Path(__file__).resolve().parents[1]
PREFIX = f"{API}/admin/ai/runtime"
SERVICE_TOKEN = "p10-private-runtime-fixture-token-0000"
AGENT_TOKEN = "p10-chat-fixture-service-token-000000"
SCENES = ("intent_routing", "recommendation_rerank", "graph_analysis", "achievement_evaluation")


@contextmanager
def provider(label):
    calls = []
    state: dict[str, Any] = {"status": 200, "interrupt": False, "by_model": {}, "delay": 0}
    started = threading.Event()
    gate = threading.Event()
    gate.set()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def handle(self):
            with suppress(ConnectionError):
                super().handle()

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            fingerprint = hashlib.sha256(self.headers.get("Authorization", "").encode()).hexdigest()[:12]
            calls.append(
                {
                    "provider": label,
                    "id": body["model"],
                    "temperature": body.get("temperature"),
                    "key": fingerprint,
                    "stream": body["stream"],
                    "time": time.monotonic(),
                }
            )
            prompt = body["messages"][-1]["content"]
            if "Respond with exactly this JSON object" in prompt:
                result: dict[str, Any] = {"ready": True}
            elif body["stream"]:
                started.set()
                gate.wait(10)
                result = {
                    "dimensions": {item["key"]: {"score": 80, "comment": "测试点评"} for item in DIMENSIONS},
                    "conclusion": "测试报告",
                    "highlights": ["技术可行"],
                    "report": [{"heading": f"章节 {index}", "content": "测试专用报告内容"} for index in range(1, 5)],
                }
            elif "search_achievement" in body["messages"][0]["content"]:
                result = {"intent": "out_of_scope", "keywords": [], "preferences": [], "reason": "fixture"}
            else:
                result = {"answer": f"Mock {label}", "highlightNodeIds": [], "highlightEdgeIds": []}
            time.sleep(state["delay"])
            status = state["by_model"].get(body["model"], state["status"])
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream" if body["stream"] else "application/json")
            self.end_headers()
            content = json.dumps(result, ensure_ascii=False)
            if status != 200:
                self.wfile.write(json.dumps({"error": {"message": self.headers.get("Authorization")}}).encode())
            elif body["stream"]:
                chunk = {"choices": [{"delta": {"content": content}}]}
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                if not state["interrupt"]:
                    self.wfile.write(b'data: {"choices":[],"usage":{"total_tokens":24}}\n\ndata: [DONE]\n\n')
            else:
                self.wfile.write(
                    json.dumps(
                        {
                            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                            "usage": {"prompt_tokens": 4, "completion_tokens": 5, "total_tokens": 9},
                        }
                    ).encode()
                )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", calls, state, started, gate
    finally:
        gate.set()
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)


def eventually(check, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        outcome = check()
        if outcome:
            return outcome
        time.sleep(0.1)
    raise AssertionError("condition was not met")


def ok(response):
    assert response.status_code in (200, 201, 202), (
        f"{response.request.url.path}: {response.status_code} {response.text}"
    )
    return response.json()["data"]


@pytest.fixture
def managed_stack(migrated_db, tmp_path):
    with ExitStack() as stack:
        providers = {name: stack.enter_context(provider(name)) for name in ("a", "b")}
        dsn = parse_dsn(PG_DSN)
        api_port, agent_port = free_port(), free_port()
        base = f"http://127.0.0.1:{api_port}"
        agent = f"http://127.0.0.1:{agent_port}"
        env = {
            **os.environ,
            "APP_ENV": "local",
            "HOST_MODE": "local",
            "AUTH_PROVIDER": "mock",
            "DB_HOST": dsn["host"],
            "DB_PORT": str(dsn.get("port", "5432")),
            "DB_USER": dsn["user"],
            "DB_PASSWORD": dsn.get("password", "isolated-test"),
            "DB_NAME": migrated_db.info.dbname,
            "AI_DB_USER": dsn["user"],
            "AI_DB_PASSWORD": dsn.get("password", "isolated-test"),
            "AI_RUNTIME_ENABLED": "true",
            "AI_CHAT_RUNS_ENABLED": "true",
            "AI_CHAT_REAP_SECONDS": "1",
            "REDIS_ENABLED": "false",
            "AI_INTERNAL_SERVICE_KEY": AGENT_TOKEN,
            "AI_PUBLIC_API_KEY": AGENT_TOKEN,
            "AI_RUNTIME_AGENT_TOKEN": SERVICE_TOKEN,
            "AI_RUNTIME_ENCRYPTION_KEYS": json.dumps({"fixture": Fernet.generate_key().decode()}),
            "AI_RUNTIME_ENCRYPTION_ACTIVE_KEY": "fixture",
            "AI_RUNTIME_INTERNAL_ORIGINS": json.dumps({item[0]: ["127.0.0.1/32"] for item in providers.values()}),
            "TECH_TRANSFER_API_URL": base,
            "AI_AGENT_URL": agent + "/api/ai/chat",
            "AI_CHAT_STREAM_URL": agent + "/internal/ai/chat/stream",
            "AI_LLM_USAGE_SPOOL": str(tmp_path / "usage.sqlite3"),
            "JWT_SECRET": "isolated-p10-runtime-test-fixture-32",
            "LLM_API_KEY": "",
            "LLM_MODEL": "",
            "LLM_API_URL": "",
            "AI_PROVIDER_BASE": "",
            "AI_PROVIDER_KEY": "",
            "PYTHONUTF8": "1",
        }
        executable = sys.executable
        if os.name == "nt" and sys.prefix != sys.base_prefix:
            executable = getattr(sys, "_base_executable", sys.executable)
            env["PYTHONPATH"] = os.pathsep.join(site.getsitepackages() + [env.get("PYTHONPATH", "")])
        processes = {}
        for name, cwd, args in [
            ("api", BACKEND, ("-m", "uvicorn", "app:app", "--port", str(api_port))),
            (
                "ai-agent",
                BACKEND.parent / "nanshan-ai-agent",
                ("-m", "uvicorn", "app.main:app", "--port", str(agent_port)),
            ),
            ("chat-worker", BACKEND, ("tools/run_ai_chat_worker.py",)),
            ("eval-worker", BACKEND, ("tools/run_ai_worker.py", "--interval", "0.5")),
        ]:
            output = stack.enter_context((tmp_path / f"{name}.log").open("w", encoding="utf-8"))
            process = subprocess.Popen([executable, *args], cwd=cwd, env=env, stdout=output, stderr=output)
            processes[name] = process

            def cleanup(process=process):
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=10)

            stack.callback(cleanup)
        wait_http_ready(base + "/health/live", "P10 API", deadline=20)
        wait_http_ready(agent + "/health/live", "P10 Agent", deadline=20)
        client = stack.enter_context(httpx.Client(base_url=base, timeout=30, trust_env=False))
        with migrated_db, migrated_db.cursor() as cur:
            cur.execute("INSERT INTO app_user(id,user_no) VALUES (8091, 'p10-runtime-admin')")
            cur.execute(
                """INSERT INTO user_credential(user_id, username, password_hash, password_configured)
                   VALUES (8091, 'p10-runtime-admin', %s, TRUE)""",
                (hash_password(PASSWORD),),
            )
            cur.execute(
                "INSERT INTO admin_user_role(user_id, role_code, data_scope) VALUES (8091, 'super_admin', 'all')"
            )
            cur.execute(
                "INSERT INTO achievement(title, created_by_user_id) VALUES ('P10 mock achievement', 8091) RETURNING id"
            )
            achievement = cur.fetchone()[0]
        assert client.get(PREFIX + "/config").status_code == 401
        assert client.get("/internal/ai/runtime/version").status_code == 403
        login = ok(client.post(f"{API}/auth/login", json={"username": "p10-runtime-admin", "password": PASSWORD}))
        client.headers["Authorization"] = f"Bearer {login['accessToken']}"
        yield client, agent, providers, processes, achievement, tmp_path


def credential(client, configuration, provider_id, secret, previous=None):
    body = {
        "revision": configuration["revision"],
        "providerId": provider_id,
        "id": str(uuid4()),
        "previousId": previous,
    }
    preview_body = {**body, "secretHash": hashlib.sha256(secret.encode()).hexdigest()}
    purpose = "admin_ai_runtime_credential"
    grant = _issue(client, purpose, _prepare(client, purpose, body["id"], preview_body), preview_body)
    return ok(client.post(PREFIX + "/credentials", json={**body, "secret": secret}, headers=grant))["id"]


def publish(client, rollback=None):
    config = ok(client.get(PREFIX + "/config"))
    body = {"revision": config["revision"], "expectedActiveVersion": config["activeVersion"]}
    purpose = "admin_ai_runtime_rollback" if rollback else "admin_ai_runtime_publish"
    target = rollback or "draft"
    path = f"/versions/{rollback}/rollback" if rollback else "/draft/publish"
    preview = _prepare(client, purpose, target, body)
    grant = _issue(client, purpose, preview, body)
    response = client.post(PREFIX + path, json=body, headers=grant)
    finished = time.monotonic()
    data = ok(response)
    assert client.post(PREFIX + path, json=body, headers=grant).status_code == 409
    return data["version"], finished


def ready(client, processes, version):
    expected = {role: process.pid for role, process in processes.items()}

    def check():
        rows = ok(client.get(PREFIX + "/instances"))
        matching = {
            row["role"]: row["pid"]
            for row in rows
            if row["online"] and row["applied_version"] == version and not row["last_error"]
        }
        return matching if matching == expected else None

    return eventually(check, timeout=5)


def draft(client, models, routes=None, providers=None):
    latest = ok(client.get(PREFIX + "/config"))
    config = latest["draft"]
    if providers is not None:
        config["providers"] = providers
    if routes is not None:
        config["routes"] = routes
    config["models"] = models
    ok(client.put(PREFIX + "/draft", json={"revision": latest["revision"], "configuration": config}))
    return ok(client.get(PREFIX + "/config"))


def model(name, provider_id, credential_id, temperature):
    return {
        "id": name,
        "name": name,
        "provider_id": provider_id,
        "upstream_id": name,
        "enabled": True,
        "capabilities": ["text", "json", "stream"],
        "credential_ids": [credential_id],
        "parameters": {"temperature": temperature, "timeout_seconds": 5.0},
    }


def check_model(client, configuration, name):
    response = client.post(PREFIX + "/models/test", json={"revision": configuration["revision"], "modelId": name})
    assert ok(response)["ok"], response.text


def test_pid_preserving_hot_reload_and_failover(managed_stack, migrated_db):
    client, agent, providers, processes, achievement, tmp_path = managed_stack
    a, b = providers["a"], providers["b"]
    config = draft(client, [], [], [{"id": name, "name": name, "url": val[0]} for name, val in providers.items()])
    a1, b1 = (credential(client, config, name, f"p10-fixture-key-{name}-v1") for name in providers)
    primary, backup = model("model-a", "a", a1, 0.2), model("model-b", "b", b1, 0.7)
    routes = [
        {"scene": scene, "targets": ["model-a", "model-b"], "failure_threshold": 1, "cooldown_seconds": 2}
        for scene in SCENES
    ]
    config = draft(client, [primary, backup], routes)
    check_model(client, config, "model-a")
    check_model(client, config, "model-b")
    v1, phase1 = publish(client)
    pids = ready(client, processes, v1)
    durations = {"v1": round(time.monotonic() - phase1, 3)}

    graph = {
        "query": "分析这个技术成果",
        "context": {
            "nodes": [
                {"id": "achievement:1", "entityType": "achievement", "entityId": 1, "label": "测试成果"},
            ]
        },
    }

    def send_graph(label, provider_calls, temperature):
        before = len(provider_calls)
        response = httpx.post(agent + "/api/ai/graph-analyze", json=graph, headers={"X-AI-Service-Key": AGENT_TOKEN})
        assert response.status_code == 200, response.text
        assert response.json()["answer"] == f"Mock {label}"
        assert len(provider_calls) == before + 1
        assert provider_calls[-1]["temperature"] == temperature

    send_graph("a", a[1], 0.2)
    v1_key = a[1][-1]["key"]
    b[1].clear()
    a[2]["status"] = 503
    send_graph("b", b[1], 0.7)
    b_old_key = b[1][-1]["key"]
    attempts_at_failure = len(a[1])
    send_graph("b", b[1], 0.7)
    assert len(a[1]) == attempts_at_failure
    a[2]["status"] = 200
    time.sleep(2.05)
    send_graph("a", a[1], 0.2)

    config = ok(client.get(PREFIX + "/config"))
    b2 = credential(client, config, "b", "p10-fixture-key-b-v2", b1)
    backup = model("model-b", "b", b2, 0.8)
    for route in routes:
        if route["scene"] != "intent_routing":
            route["targets"] = ["model-b", "model-a"]
    config = draft(client, [primary, backup], routes)
    invalid = client.post(PREFIX + "/draft/validate", json={"revision": config["revision"]})
    assert invalid.status_code == 400
    assert ok(client.get(PREFIX + "/config"))["activeVersion"] == v1
    check_model(client, config, "model-b")

    a[4].clear()
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute(
            """INSERT INTO ai_task(task_type, status, created_by_user_id, target_type, target_id, input_snapshot,
                   input_data_version, runtime_config_version)
               VALUES ('evaluation', 'queued', 8091, 'achievement', %s, '{}', 'fixture', %s) RETURNING id""",
            (achievement, v1),
        )
        task_id = cur.fetchone()[0]
    assert a[3].wait(8)
    v2, phase2 = publish(client)
    assert v2 > v1
    assert ready(client, processes, v2) == pids
    durations["v2"] = round(time.monotonic() - phase2, 3)
    send_graph("b", b[1], 0.8)
    v2_key = b[1][-1]["key"]
    assert b[1][-1]["id"] == "model-b" and v2_key != b_old_key
    a[4].set()

    # The public async chat endpoint must route intent through A in V2,
    # while the graph scene above routes through B in the same version.
    def chat_ready():
        with migrated_db, migrated_db.cursor() as cur:
            cur.execute("SELECT 1 FROM ai_chat_worker WHERE agent_reachable")
            return cur.fetchone()

    eventually(chat_ready, timeout=5)
    ok(
        client.post(
            f"{API}/ai/chat",
            headers={"Prefer": "respond-async"},
            json={
                "message": "我正在对比高寒和高湿两种使用场景，应该怎样拆解多约束的技术筛选条件？",
                "turnId": "p10-managed-turn",
            },
        )
    )

    def durable_chat():
        with migrated_db, migrated_db.cursor() as cur:
            cur.execute(
                """SELECT status, runtime_config_version FROM ai_chat_turn
                   WHERE user_id = 8091 AND turn_id = 'p10-managed-turn'"""
            )
            row = cur.fetchone()
            return row if row and row[0] in {"succeeded", "failed"} else None

    assert eventually(durable_chat) == ("succeeded", v2)
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute(
            """SELECT DISTINCT model_id FROM ai_llm_usage_event
               WHERE scene = 'intent_routing' AND runtime_config_version = %s""",
            (v2,),
        )
        assert cur.fetchall() == [("model-a",)]

    def old_eval():
        with migrated_db, migrated_db.cursor() as cur:
            cur.execute("SELECT status FROM ai_task WHERE id = %s", (task_id,))
            return cur.fetchone()[0] in {"succeeded", "failed"}

    eventually(old_eval)
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT status, fail_reason FROM ai_task WHERE id = %s", (task_id,))
        status = cur.fetchone()
        assert status[0] == "succeeded", status
        cur.execute(
            "SELECT distinct runtime_config_version, model_id FROM ai_llm_usage_event WHERE execution_id LIKE %s",
            (f"eval-{task_id}-%",),
        )
        assert cur.fetchall() == [(v1, "model-a")]

    # Real public evaluation submission binds V2. An interrupted stream must
    # finish failed without letting A append a second report.
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute(
            """INSERT INTO achievement(title, owner_user_id, created_by_user_id) VALUES ('P10 stream interruption', 8091, 8091)
               RETURNING id"""
        )
        failure_target = cur.fetchone()[0]
    a_stream_count = sum(item["stream"] for item in a[1])
    b[2]["interrupt"] = True
    submitted = ok(client.post(f"{API}/ai/evaluation-tasks", json={"achievementId": failure_target}))

    def interrupted_task():
        with migrated_db, migrated_db.cursor() as cur:
            cur.execute("SELECT status, runtime_config_version FROM ai_task WHERE id = %s", (submitted["taskId"],))
            row = cur.fetchone()
            return row if row and row[0] in {"succeeded", "failed"} else None

    assert eventually(interrupted_task) == ("failed", v2)
    assert sum(item["stream"] for item in a[1]) == a_stream_count
    b[2]["interrupt"] = False

    v3, phase3 = publish(client, rollback=v1)
    assert v3 > v2
    assert ready(client, processes, v3) == pids
    durations["v3"] = round(time.monotonic() - phase3, 3)
    send_graph("a", a[1], 0.2)
    assert a[1][-1]["key"] == v1_key

    # Revoke A while V3 still references it. Requests bound to V1 must
    # immediately use the safe historical B key, and V1 cannot be published again.
    current = ok(client.get(PREFIX + "/config"))
    body = {"revision": current["revision"]}
    purpose = "admin_ai_runtime_credential"
    revoke_grant = _issue(client, purpose, _prepare(client, purpose, a1, body), body)
    ok(client.post(PREFIX + f"/credentials/{a1}/revoke", json=body, headers=revoke_grant))
    a_attempts = len(a[1])
    send_graph("b", b[1], 0.7)
    assert b[1][-1]["key"] == b_old_key
    internal = ok(
        client.post(
            "/internal/ai/runtime/complete",
            headers={"X-AI-Runtime-Token": SERVICE_TOKEN},
            json={
                "scene": "graph_analysis",
                "version": v1,
                "timeout": 2,
                "temperature": 0.1,
                "max_tokens": 300,
                "messages": [{"role": "user", "content": "fixture"}],
            },
        )
    )
    assert "Mock b" in internal["content"] and len(a[1]) == a_attempts
    blocked = client.post(
        f"{API}/me/security/step-up/prepare",
        json={
            "purpose": "admin_ai_runtime_rollback",
            "targetResource": str(v1),
            "operation": {"revision": current["revision"], "expectedActiveVersion": v3},
        },
    )
    assert blocked.status_code == 400

    events = ok(client.get(PREFIX + "/events"))
    assert {"circuit_open", "circuit_recovered"} <= {event["status"] for event in events}
    health = ok(client.get(PREFIX + "/health"))
    assert {row["model_id"] for row in health["models"]} == {"model-a", "model-b"}
    assert any(row["fallback_attempts"] > 0 for row in health["models"])
    usage = ok(client.get(PREFIX + "/usage"))
    assert any(row["usage_source"] == "provider_reported" and row["total_tokens"] > 0 for row in usage["models"])

    assert all(duration <= 5 for duration in durations.values())
    assert all(process.poll() is None for process in processes.values())
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT encrypted_secret FROM ai_runtime_credential")
        assert all(b"p10-fixture-key-" not in bytes(row[0]) for row in cur.fetchall())
        cur.execute(
            "SELECT count(*), count(DISTINCT llm_call_id) FROM ai_llm_usage_event WHERE provider_id IS NOT NULL"
        )
        count, unique = cur.fetchone()
        assert count >= 7 and unique == count
        cur.execute("SELECT action, details::text FROM audit_log WHERE action LIKE 'ai.runtime.%'")
        audits = cur.fetchall()
        assert {
            "ai.runtime.draft.updated",
            "ai.runtime.model.tested",
            "ai.runtime.publish",
            "ai.runtime.rollback",
            "ai.runtime.credential.revoked",
        } <= {row[0] for row in audits}
        assert all("p10-fixture-key-" not in row[1] for row in audits)
        changes = [json.loads(row[1])["resources"] for row in audits if row[0] == "ai.runtime.draft.updated"]
        assert any("model-b" in change["models"]["updated"] for change in changes)
        assert any("graph_analysis" in change["routes"]["updated"] for change in changes)

    for log in tmp_path.glob("*.log"):
        assert "p10-fixture-key-" not in log.read_text(encoding="utf-8")
    print(
        json.dumps(
            {
                "pids": pids,
                "versions": [v1, v2, v3],
                "secondsAfterPublish": durations,
                "upstream": [
                    {"model": "model-a", "temperature": 0.2, "keyId": v1_key},
                    {"model": "model-b", "temperature": 0.8, "keyId": v2_key},
                ],
                "pinnedEvaluation": {"version": v1, "status": "succeeded"},
                "sceneRouting": {"version": v2, "intent_routing": "model-a", "graph_analysis": "model-b"},
                "interruptedEvaluation": {"version": v2, "status": "failed", "splicedFallback": False},
                "revocation": "historical dispatch skipped revoked key and rollback was rejected",
                "failover": "a 503, b served, a skipped while open, a recovered",
            }
        )
    )


def test_competing_publishes_and_ordered_backup_within_deadline(managed_stack, migrated_db):
    client, _agent, providers, processes, _achievement, _tmp_path = managed_stack
    a, b = providers["a"], providers["b"]
    configuration = draft(
        client, [], [], [{"id": name, "name": name, "url": provider[0]} for name, provider in providers.items()]
    )
    credential_a = credential(client, configuration, "a", "p10-fixture-key-a")
    credential_b = credential(client, configuration, "b", "p10-fixture-key-b")
    credential_c = credential(client, configuration, "b", "p10-fixture-key-c")
    configuration = draft(
        client,
        [
            model("model-a", "a", credential_a, 0.2),
            model("model-b", "b", credential_b, 0.3),
            model("model-c", "b", credential_c, 0.4),
        ],
        [
            {
                "scene": "graph_analysis",
                "targets": ["model-a", "model-b", "model-c"],
                "failure_threshold": 1,
                "cooldown_seconds": 2,
            }
        ],
    )
    check_model(client, configuration, "model-a")
    check_model(client, configuration, "model-b")
    time.sleep(2.05)
    check_model(client, configuration, "model-c")
    body = {"revision": configuration["revision"], "expectedActiveVersion": None}
    purpose = "admin_ai_runtime_publish"
    preview = _prepare(client, purpose, "draft", body)
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("INSERT INTO app_user(id,user_no) VALUES (8092, 'p10-second-admin')")
        cur.execute(
            """INSERT INTO user_credential(user_id, username, password_hash, password_configured)
               VALUES (8092, 'p10-second-admin', %s, TRUE)""",
            (hash_password(PASSWORD),),
        )
        cur.execute("INSERT INTO admin_user_role(user_id, role_code, data_scope) VALUES (8092, 'super_admin', 'all')")
    with httpx.Client(base_url=client.base_url, timeout=30, trust_env=False) as second_admin:
        second_login = ok(
            second_admin.post(
                f"{API}/auth/login",
                json={"username": "p10-second-admin", "password": PASSWORD},
            )
        )
        second_admin.headers["Authorization"] = f"Bearer {second_login['accessToken']}"
        competing = [
            (client, _issue(client, purpose, preview, body)),
            (second_admin, _issue(second_admin, purpose, _prepare(second_admin, purpose, "draft", body), body)),
        ]
        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(
                executor.map(
                    lambda attempt: attempt[0].post(PREFIX + "/draft/publish", json=body, headers=attempt[1]),
                    competing,
                )
            )
    assert sorted(response.status_code for response in responses) == [200, 409]
    version = ok(next(response for response in responses if response.status_code == 200))["version"]
    ready(client, processes, version)
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT count(*) FROM ai_runtime_version")
        assert cur.fetchone()[0] == 1

    def complete(timeout):
        return ok(
            client.post(
                "/internal/ai/runtime/complete",
                headers={"X-AI-Runtime-Token": SERVICE_TOKEN},
                json={
                    "scene": "graph_analysis",
                    "version": version,
                    "timeout": timeout,
                    "temperature": 0.1,
                    "max_tokens": 300,
                    "messages": [{"role": "user", "content": "fixture"}],
                },
            )
        )

    a[1].clear()
    b[1].clear()
    a[2]["delay"] = 0.95
    b[2]["by_model"]["model-b"] = 503
    started = time.monotonic()
    result = complete(1.0)
    elapsed = time.monotonic() - started
    assert elapsed < 1.25
    assert "Mock b" in result["content"]
    assert [call["id"] for call in a[1] + b[1]] == ["model-a", "model-b", "model-c"]
    # Primary auth failure is permanent for this key until an operator replaces it.
    a[2]["delay"] = 0
    a[2]["status"] = 401
    b[2]["by_model"].clear()
    time.sleep(2.05)
    complete(2.0)
    assert len(a[1]) == 2
    a[2]["status"] = 200
    complete(2.0)
    assert len(a[1]) == 2
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT invalidated_at IS NOT NULL FROM ai_runtime_credential WHERE id = %s", (credential_a,))
        assert cur.fetchone()[0] is True
    print(
        json.dumps(
            {
                "competingPublishes": [200, 409],
                "orderedAttempts": ["model-a", "model-b", "model-c"],
                "requestSeconds": round(elapsed, 3),
                "credential401Isolated": True,
            }
        )
    )
