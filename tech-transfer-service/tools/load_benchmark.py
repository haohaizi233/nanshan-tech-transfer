"""受控并发容量基准压测工具（P5-B / B05）。

默认仅针对本地隔离 TestClient / Fake LLM 运行，禁止未经授权直接压测生产真实大模型。
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import statistics
import time
import urllib.request
from collections.abc import Callable


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return ordered[idx]


def run_benchmark(fn: Callable[[], int], *, concurrency: int = 10, total_requests: int = 50) -> dict[str, object]:
    latencies_ms: list[float] = []
    errors = 0
    started = time.perf_counter()

    def _one(_: int) -> tuple[float, int]:
        t0 = time.perf_counter()
        code = fn()
        return (time.perf_counter() - t0) * 1000.0, code

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        for ms, code in pool.map(_one, range(max(1, total_requests))):
            latencies_ms.append(ms)
            if code >= 500 or code == 0:
                errors += 1

    elapsed = max(0.001, time.perf_counter() - started)
    return {
        "concurrency": concurrency,
        "totalRequests": total_requests,
        "errors": errors,
        "errorRate": round(errors / max(1, total_requests), 4),
        "qps": round(total_requests / elapsed, 2),
        "p50Ms": round(statistics.median(latencies_ms), 2) if latencies_ms else 0.0,
        "p95Ms": round(percentile(latencies_ms, 95), 2),
        "p99Ms": round(percentile(latencies_ms, 99), 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8787/health/live")
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--requests", type=int, default=50)
    parser.add_argument("--allow-real-llm", action="store_true")
    args = parser.parse_args()

    if "/ai/" in args.url and not args.allow_real_llm:
        raise SystemExit("refusing to benchmark /ai/ endpoint without explicit --allow-real-llm")

    def _call() -> int:
        try:
            with urllib.request.urlopen(args.url, timeout=5) as resp:
                return int(resp.status)
        except Exception:
            return 0

    report = run_benchmark(_call, concurrency=args.concurrency, total_requests=args.requests)
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
