"""Embedding 异步 Worker 进程入口（Phase P5-P8-R1 Batch B / B03）。"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time
from pathlib import Path

_SERVICE_ROOT = Path(__file__).resolve().parent.parent
if str(_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SERVICE_ROOT))

from db import close_pool, init_pool  # noqa: E402
from modules.ai.embedding_worker import run_embedding_batch  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Nanshan Embedding Worker")
    parser.add_argument("--once", action="store_true", help="Process a single batch and exit")
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--worker-id", default=f"emb-worker-{os.getpid()}")
    args = parser.parse_args()

    stopping = False

    def _stop(_sig, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    init_pool()
    try:
        while not stopping:
            results = run_embedding_batch(args.worker_id, batch_size=args.batch_size)
            if results:
                print(json.dumps({"worker": args.worker_id, "processed": results}, ensure_ascii=False))
            if args.once:
                break
            time.sleep(max(0.2, args.interval))
    finally:
        close_pool()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
