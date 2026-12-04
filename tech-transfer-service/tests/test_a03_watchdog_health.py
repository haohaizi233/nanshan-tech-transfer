"""P5-A / A03：Watchdog、进程守护与健康探针治理测试。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.process_guard import (
    LockFile,
    ProcessMeta,
    RestartLimiter,
    graceful_stop_pid,
    verify_managed_process,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class TestA03WatchdogScriptsAudit:
    def test_watchdog_never_kills_by_port_and_uses_liveness_probe(self):
        script = (REPO_ROOT / "watchdog.sh").read_text(encoding="utf-8")
        assert "lsof -i" not in script
        assert "-h 127.0.0.1 -p 5432" not in script
        assert "/health/live" in script
        assert "is_managed_pid_alive" in script
        assert "acquire_service_lock" in script
        assert "allow_restart_with_backoff" in script

    def test_start_services_uses_owned_pid_and_liveness_readiness_split(self):
        script = (REPO_ROOT / "start_services.sh").read_text(encoding="utf-8")
        assert "/health/live" in script
        assert "/health/ready" in script
        assert "is_owned_pid" in script


class TestA03ProcessGuard:
    def test_pid_reuse_by_start_time_or_cmdline_is_detected_and_not_killed(self):
        meta = ProcessMeta(
            service="tech-transfer-api",
            pid=4321,
            start_time="10001",
            cmd_marker="uvicorn app:app",
            recorded_at=1.0,
        )
        # Same PID reused by an unrelated process
        signals: list[tuple[int, int]] = []
        owned, reason = verify_managed_process(
            meta, probe_fn=lambda pid: (True, "99999", "python other_service.py")
        )
        assert not owned
        assert reason == "pid_reused_start_time"

        stopped, stop_reason = graceful_stop_pid(
            meta,
            probe_fn=lambda pid: (True, "10001", "nginx: master process"),
            signal_fn=lambda p, s: signals.append((p, s)),
            sleep_fn=lambda _: None,
        )
        assert not stopped
        assert stop_reason == "pid_reused_cmdline"
        assert signals == []  # Foreign process on same PID/port is NEVER killed

    def test_stale_pid_file_is_detected_cleanly(self):
        meta = ProcessMeta(
            service="ai-chat-worker",
            pid=99999,
            start_time="100",
            cmd_marker="run_ai_chat_worker.py",
            recorded_at=1.0,
        )
        owned, reason = verify_managed_process(meta, probe_fn=lambda pid: (False, "", ""))
        assert not owned
        assert reason == "not_running"

    def test_graceful_stop_sends_sigterm_then_sigkill_if_stuck(self):
        meta = ProcessMeta(
            service="ai-agent",
            pid=1234,
            start_time="555",
            cmd_marker="uvicorn app.main:app",
            recorded_at=1.0,
        )
        sent: list[int] = []
        stopped, reason = graceful_stop_pid(
            meta,
            timeout=0.1,
            probe_fn=lambda pid: (True, "555", "uvicorn app.main:app --port 8001"),
            signal_fn=lambda p, s: sent.append(s),
            sleep_fn=lambda _: None,
        )
        assert stopped
        assert reason == "stopped_forced"
        assert len(sent) >= 2

    def test_restart_limiter_enforces_exponential_backoff_and_storm_cap(self, tmp_path):
        limiter = RestartLimiter(
            max_restarts=3,
            window_seconds=300,
            base_backoff=2.0,
            max_backoff=10.0,
            state_file=tmp_path / "api.restarts.json",
        )
        assert limiter.allow_restart(now=100.0) == (True, 2.0)
        assert limiter.allow_restart(now=110.0) == (True, 4.0)
        assert limiter.allow_restart(now=120.0) == (True, 8.0)
        # 4th restart within 300s is blocked (restart storm protection)
        assert limiter.allow_restart(now=130.0) == (False, 10.0)
        # Once window expires, restarts are allowed again
        assert limiter.allow_restart(now=500.0) == (True, 2.0)

    def test_lock_file_prevents_concurrent_start(self, tmp_path):
        lock_path = tmp_path / "svc.lock"
        lock1 = LockFile(lock_path, stale_seconds=60)
        lock2 = LockFile(lock_path, stale_seconds=60)
        assert lock1.acquire(now=1000.0) is True
        assert lock2.acquire(now=1001.0) is False
        lock1.release()
        assert lock2.acquire(now=1002.0) is True
        lock2.release()
