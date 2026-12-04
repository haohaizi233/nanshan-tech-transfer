"""进程守护与健康治理辅助模块（P5-A / A03）。

提供跨平台可测试的 PID 归属校验（防 PID 重用误杀）、启停互斥锁、
指数退避与重启频控（防重启风暴）、以及优雅关闭辅助。
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProcessMeta:
    service: str
    pid: int
    start_time: str
    cmd_marker: str
    recorded_at: float

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_file(cls, path: Path) -> ProcessMeta | None:
        if not path.exists():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(raw, dict):
            return None
        try:
            return cls(
                service=str(raw["service"]),
                pid=int(raw["pid"]),
                start_time=str(raw.get("start_time") or ""),
                cmd_marker=str(raw.get("cmd_marker") or ""),
                recorded_at=float(raw.get("recorded_at") or 0.0),
            )
        except (KeyError, TypeError, ValueError):
            return None


def default_probe_process(pid: int) -> tuple[bool, str, str]:
    """探测 PID 是否存活及其启动时间/命令行；无法获取细节时安全返回。"""
    if pid <= 0:
        return False, "", ""
    try:
        os.kill(pid, 0)
    except OSError:
        return False, "", ""
    # Linux /proc 回退读取（不依赖外部命令）
    stat_path = Path(f"/proc/{pid}/stat")
    cmdline_path = Path(f"/proc/{pid}/cmdline")
    start_time = ""
    cmdline = ""
    if stat_path.exists():
        with contextlib.suppress(OSError):
            fields = stat_path.read_text(encoding="utf-8", errors="ignore").split()
            if len(fields) > 21:
                start_time = fields[21]
    if cmdline_path.exists():
        with contextlib.suppress(OSError):
            cmdline = cmdline_path.read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="ignore").strip()
    return True, start_time, cmdline


def verify_managed_process(
    meta: ProcessMeta | None,
    probe_fn: Callable[[int], tuple[bool, str, str]] = default_probe_process,
) -> tuple[bool, str]:
    """校验记录的 PID 是否仍归属本服务，防止 PID 重用误杀无关进程。"""
    if meta is None or meta.pid <= 0:
        return False, "invalid_pid"
    alive, actual_start, actual_cmd = probe_fn(meta.pid)
    if not alive:
        return False, "not_running"
    if meta.start_time and actual_start and actual_start != meta.start_time:
        return False, "pid_reused_start_time"
    if meta.cmd_marker and actual_cmd and meta.cmd_marker not in actual_cmd:
        return False, "pid_reused_cmdline"
    return True, "ok"


class RestartLimiter:
    """窗口期重启频控 + 指数退避，防止依赖短暂抖动引发重启风暴。"""

    def __init__(
        self,
        *,
        max_restarts: int = 5,
        window_seconds: int = 300,
        base_backoff: float = 2.0,
        max_backoff: float = 60.0,
        state_file: Path | None = None,
    ) -> None:
        self.max_restarts = max(1, int(max_restarts))
        self.window_seconds = max(1, int(window_seconds))
        self.base_backoff = max(0.5, float(base_backoff))
        self.max_backoff = max(self.base_backoff, float(max_backoff))
        self.state_file = state_file
        self._timestamps: list[float] = self._load()

    def _load(self) -> list[float]:
        if not self.state_file or not self.state_file.exists():
            return []
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [float(x) for x in data]
        except (OSError, ValueError, TypeError):
            pass
        return []

    def _save(self) -> None:
        if not self.state_file:
            return
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(self._timestamps), encoding="utf-8")

    def allow_restart(self, now: float | None = None) -> tuple[bool, float]:
        ts = time.time() if now is None else float(now)
        cutoff = ts - self.window_seconds
        self._timestamps = [t for t in self._timestamps if t >= cutoff]
        if len(self._timestamps) >= self.max_restarts:
            self._save()
            return False, self.max_backoff
        backoff = min(self.max_backoff, self.base_backoff * (2 ** len(self._timestamps)))
        self._timestamps.append(ts)
        self._save()
        return True, backoff

    def reset(self) -> None:
        self._timestamps = []
        if self.state_file:
            self.state_file.unlink(missing_ok=True)


class LockFile:
    """基于原子文件创建的启停互斥锁（支持过期死锁自动清理）。"""

    def __init__(self, path: Path, stale_seconds: int = 60) -> None:
        self.path = path
        self.stale_seconds = max(1, int(stale_seconds))
        self._acquired = False

    def acquire(self, now: float | None = None) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        ts = time.time() if now is None else float(now)
        for _ in range(2):
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try:
                    os.write(fd, f"{os.getpid()}:{ts}\n".encode())
                finally:
                    os.close(fd)
                self._acquired = True
                return True
            except FileExistsError:
                try:
                    mtime = self.path.stat().st_mtime
                    if ts - mtime > self.stale_seconds:
                        self.path.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                return False
        return False

    def release(self) -> None:
        if self._acquired:
            self.path.unlink(missing_ok=True)
            self._acquired = False


def graceful_stop_pid(
    meta: ProcessMeta | None,
    *,
    timeout: float = 10.0,
    probe_fn: Callable[[int], tuple[bool, str, str]] = default_probe_process,
    signal_fn: Callable[[int, int], None] = os.kill,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[bool, str]:
    """先校验 PID 归属，再执行 SIGTERM -> 等待 -> SIGKILL 优雅关闭。"""
    owned, reason = verify_managed_process(meta, probe_fn=probe_fn)
    if not owned or meta is None:
        return False, reason

    sigterm = getattr(signal, "SIGTERM", 15)
    sigkill = getattr(signal, "SIGKILL", sigterm)
    try:
        signal_fn(meta.pid, sigterm)
    except OSError:
        return True, "already_exited"

    deadline = time.monotonic() + max(0.1, float(timeout))
    while time.monotonic() < deadline:
        still_owned, _ = verify_managed_process(meta, probe_fn=probe_fn)
        if not still_owned:
            return True, "stopped_gracefully"
        sleep_fn(0.2)

    still_owned, _ = verify_managed_process(meta, probe_fn=probe_fn)
    if not still_owned:
        return True, "stopped_gracefully"
    try:
        signal_fn(meta.pid, sigkill)
    except OSError:
        return True, "stopped_gracefully"
    return True, "stopped_forced"
