"""双向匹配异步 Worker 启动脚本（Phase P5-P8-R1 Batch C / C01）。"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parent.parent
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from modules.transfer_ops.match_worker import run_match_worker_once  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run NanShan bidirectional match worker")
    parser.add_argument("--once", action="store_true", help="Process one batch and exit")
    parser.add_argument("--limit", type=int, default=10, help="Max tasks claimed per batch")
    parser.add_argument("--lease-seconds", type=int, default=60, help="Task claim lease TTL in seconds")
    parser.add_argument("--interval", type=float, default=3.0, help="Polling interval in seconds")
    parser.add_argument("--worker-id", default="match-worker-1", help="Worker identifier")
    args = parser.parse_args(argv)

    if args.once:
        summary = run_match_worker_once(args.worker_id, limit=args.limit, lease_seconds=args.lease_seconds)
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    while True:
        summary = run_match_worker_once(args.worker_id, limit=args.limit, lease_seconds=args.lease_seconds)
        if summary["claimed"] == 0:
            time.sleep(max(0.5, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
