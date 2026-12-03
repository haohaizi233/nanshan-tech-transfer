"""Real process recovery checks for Agent, SQLite, Worker and PostgreSQL."""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event

import pytest
from psycopg2.extensions import parse_dsn

from tests.test_migrations_fresh_replay import PG_DSN
from tests.test_migrations_fresh_replay import fresh_db as fresh_db
from tests.test_migrations_fresh_replay import migrated_db as migrated_db
from tools.e2e_chat_chain import FakeLLM, http, wait_http_ready

BACKEND = Path(__file__).resolve().parents[1]
KEY = "isolated-usage-test-key"
WORKER_IMPORT = "import sys\nfrom tools import run_ai_chat_worker as worker"
WORKER_DRAIN = "sys.exit(0 if worker.drain_usage_outbox() else 1)"
PAUSE_WRITER = """
import os, time
from pathlib import Path
real_write = worker.record_llm_usage_event

def pause_writer(event, **kwargs):
    if os.environ["P4R4_PAUSE_POSITION"] == "after":
        real_write(event, **kwargs)
    Path(os.environ["P4R4_MARKER"]).touch()
    time.sleep(30)

worker.record_llm_usage_event = pause_writer
"""
DELAY_ACK = """
import os
from urllib.request import Request
real_response = worker.private_response

def delay_ack(request, deadline):
    if request.full_url.endswith("/ack"):
        url = os.environ["P4R4_DELAYED_ACK_URL"]
        request = Request(url, data=request.data, method="POST", headers=request.headers)
    return real_response(request, deadline)

worker.private_response = delay_ack
"""
PAUSE_BEFORE_PROVIDER = """
import os, sys, time, uvicorn
from pathlib import Path
from app import llm_client

def pause_before_post(*args, **kwargs):
    Path(os.environ["P4R4_MARKER"]).touch()
    time.sleep(30)

llm_client.requests.post = pause_before_post
uvicorn.run("app.main:app", host="127.0.0.1", port=int(sys.argv[1]))
"""


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@pytest.fixture
def usage_stack(migrated_db, tmp_path):
    dsn = parse_dsn(PG_DSN)
    port = free_port()
    agent = f"http://127.0.0.1:{port}"
    fake = FakeLLM(0)
    env = {
        **os.environ,
        "APP_ENV": "local",
        "HOST_MODE": "local",
        "AUTH_PROVIDER": "mock",
        "DB_HOST": dsn["host"],
        "DB_PORT": str(dsn.get("port", "5432")),
        "DB_USER": dsn["user"],
        "DB_PASSWORD": dsn.get("password", "isolated-trust-fixture"),
        "DB_NAME": migrated_db.info.dbname,
        "AI_DB_USER": dsn["user"],
        "AI_DB_PASSWORD": dsn.get("password", "isolated-trust-fixture"),
        "JWT_SECRET": "isolated-usage-process-test-key-32",
        "AI_INTERNAL_SERVICE_KEY": KEY,
        "AI_PUBLIC_API_KEY": KEY,
        "LLM_API_URL": f"http://127.0.0.1:{fake.server.server_port}/chat/completions",
        "LLM_API_KEY": "fake",
        "LLM_MODEL": "fake-model",
        "LLM_FALLBACK_URL": "",
        "LLM_FALLBACK_KEY": "",
        "LLM_FALLBACK_MODEL": "",
        "NO_PROXY": "127.0.0.1,localhost",
        "AI_CHAT_STREAM_URL": agent + "/internal/ai/chat/stream",
        "AI_LLM_USAGE_SPOOL": str(tmp_path / "usage.sqlite3"),
    }
    processes = []
    fake.start()
    with (tmp_path / "agent.log").open("w", encoding="utf-8") as log:

        def start_agent(extra=None, code=None):
            entry = (
                ["-c", code, str(port)]
                if code
                else ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)]
            )
            process = subprocess.Popen(
                [sys.executable, *entry],
                cwd=BACKEND.parent / "nanshan-ai-agent",
                env={**env, **(extra or {})},
                stdout=log,
                stderr=log,
            )
            processes.append(process)
            wait_http_ready(agent + "/health", "usage-agent", deadline=15)
            return process

        try:
            yield env, agent, fake, start_agent
        finally:
            for process in processes:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=10)
            fake.stop()


def drain(env, setup=""):
    return subprocess.Popen(
        [sys.executable, "-c", "\n".join((WORKER_IMPORT, setup, WORKER_DRAIN))],
        cwd=BACKEND,
        env=env,
    )


def kill_at_marker(process, marker):
    try:
        deadline = time.monotonic() + 15
        while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert marker.exists(), f"process did not reach {marker.name}"
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)
    assert process.returncode != 0


def kill_at_write(env, position, marker):
    worker = drain(
        {**env, "P4R4_PAUSE_POSITION": position, "P4R4_MARKER": str(marker)},
        PAUSE_WRITER,
    )
    kill_at_marker(worker, marker)


def test_usage_recovers_after_agent_kill_and_database_outage(usage_stack, migrated_db, tmp_path):
    env, agent, fake, start_agent = usage_stack
    process = start_agent()
    headers = {"X-AI-Service-Key": KEY}
    status, response = http("POST", agent + "/api/ai/chat", {"message": "随便说点什么听听"}, headers)
    assert status == 200
    assert fake.calls
    usages = response["llmUsages"]
    assert usages and all(event["totalTokens"] > 0 for event in usages)
    call_ids = {item["llmCallId"] for item in usages}
    process.kill()
    assert process.wait(timeout=10) != 0
    start_agent()
    endpoint = agent + "/internal/ai/usage-outbox"
    status, pending = http("GET", endpoint, headers=headers)
    assert status == 200
    assert {item["event"]["llmCallId"] for item in pending["items"]} == call_ids
    assert all(item["revision"] >= 2 for item in pending["items"])
    stale = [{"llmCallId": call_id, "revision": 1} for call_id in sorted(call_ids)]
    assert http("POST", endpoint + "/ack", {"items": stale}, headers)[0] == 200
    assert http("GET", endpoint, headers=headers)[1]["items"] == pending["items"]
    assert drain({**env, "DB_PORT": str(free_port()), "DB_CONNECT_TIMEOUT": "1"}).wait(timeout=20) == 1
    assert http("GET", endpoint, headers=headers)[1]["items"] == pending["items"]

    kill_at_write(env, "before", tmp_path / "before-write")
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM ai_llm_usage_event")
        assert cur.fetchone() == (0,)
    kill_at_write(env, "after", tmp_path / "after-write")
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM ai_llm_usage_event")
        assert cur.fetchone() == (1,)
    assert http("GET", endpoint, headers=headers)[1]["items"] == pending["items"]

    fake.mode = "hang"
    assert drain({**env, "P4R4_DELAYED_ACK_URL": env["LLM_API_URL"]}, DELAY_ACK).wait(timeout=20) == 1
    assert http("GET", endpoint, headers=headers)[1]["items"] == pending["items"]
    workers = [drain(env), drain(env)]
    try:
        assert all(worker.wait(timeout=20) == 0 for worker in workers)
    finally:
        for worker in workers:
            if worker.poll() is None:
                worker.kill()
                worker.wait(timeout=10)
    assert http("GET", endpoint, headers=headers)[1]["items"] == []
    with migrated_db.cursor() as cur:
        cur.execute("SELECT COUNT(*), SUM(total_tokens) FROM ai_llm_usage_event")
        assert cur.fetchone() == (len(call_ids), sum(item["totalTokens"] for item in usages))
    assert http("GET", endpoint + "/health", headers=headers)[1]["lastSuccessAt"] > 0


def test_unwritable_outbox_prevents_unmetered_model_request(usage_stack, tmp_path):
    _, agent, fake, start_agent = usage_stack
    start_agent({"AI_LLM_USAGE_SPOOL": str(tmp_path)})
    headers = {"X-AI-Service-Key": KEY}
    status, _ = http("POST", agent + "/api/ai/chat", {"message": "随便说点什么听听"}, headers)
    assert status == 502
    assert fake.calls == []
    status, health = http("GET", agent + "/internal/ai/usage-outbox/health", headers=headers)
    assert status == 200
    assert health["status"] == "unavailable"
    assert health["persistenceFailures"] == 1


@pytest.mark.parametrize("dispatch", ["before_provider", "in_flight"])
def test_agent_killed_retains_unknown_attempt(usage_stack, tmp_path, dispatch):
    env, agent, fake, start_agent = usage_stack
    marker = tmp_path / dispatch
    release_provider = Event()
    complete = fake.complete

    def delayed_completion(payload):
        marker.touch()
        release_provider.wait(timeout=18)
        return complete(payload)

    if dispatch == "before_provider":
        process = start_agent({"P4R4_MARKER": str(marker)}, PAUSE_BEFORE_PROVIDER)
    else:
        process = start_agent()
        fake.complete = delayed_completion
    headers = {"X-AI-Service-Key": KEY}
    with ThreadPoolExecutor(max_workers=1) as pool:
        response = pool.submit(http, "POST", agent + "/api/ai/chat", {"message": "随便说点什么听听"}, headers)
        try:
            kill_at_marker(process, marker)
            with pytest.raises(OSError):
                response.result(timeout=5)
        finally:
            release_provider.set()

    start_agent()
    health = http("GET", agent + "/internal/ai/usage-outbox/health", headers=headers)[1]
    assert (health["pending"], health["deferred"]) == (0, 1)
    with closing(sqlite3.connect(env["AI_LLM_USAGE_SPOOL"])) as conn:
        [(revision, raw_event)] = conn.execute("SELECT revision, event FROM usage_outbox").fetchall()
    event = json.loads(raw_event)
    assert revision == 1
    assert event["status"] == "unavailable"
    assert event["errorCategory"] == "attempt_outcome_unknown"
    assert event.get("totalTokens") is None
    assert len(fake.calls) == int(dispatch == "in_flight")


@pytest.mark.parametrize("provider_ok", [True, False], ids=["missing-token-usage", "upstream-error"])
def test_provider_terminal_usage_is_recorded_in_postgres(usage_stack, migrated_db, provider_ok):
    env, agent, fake, start_agent = usage_stack
    start_agent()
    complete = fake.complete

    def without_usage(payload):
        result = complete(payload)
        result.pop("usage")
        return result

    fake.complete = without_usage
    fake.mode = "ok" if provider_ok else "fail"
    headers = {"X-AI-Service-Key": KEY}
    status, _ = http("POST", agent + "/api/ai/chat", {"message": "随便说点什么听听"}, headers)
    assert status == (200 if provider_ok else 502)
    assert drain(env).wait(timeout=20) == 0
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT DISTINCT status, usage_source, total_tokens, error_category FROM ai_llm_usage_event")
        expected = (
            ("succeeded", "unavailable", None, None) if provider_ok else ("failed", "unavailable", None, "http_error")
        )
        assert cur.fetchall() == [expected]


def test_provider_timeout_is_recorded_in_postgres(usage_stack, migrated_db):
    env, agent, fake, start_agent = usage_stack
    start_agent()
    fake.mode = "hang"
    headers = {"X-AI-Service-Key": KEY, "X-AI-Timeout-Seconds": "2"}
    status, _ = http("POST", agent + "/api/ai/chat", {"message": "随便说点什么听听"}, headers)
    assert status == 504
    endpoint = agent + "/internal/ai/usage-outbox"
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if http("GET", endpoint, headers=headers)[1]["items"]:
            break
        time.sleep(0.05)
    assert drain(env).wait(timeout=20) == 0
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT status, usage_source, total_tokens, error_category FROM ai_llm_usage_event")
        assert cur.fetchall() == [("failed", "unavailable", None, "timeout")]
