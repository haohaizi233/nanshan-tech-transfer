"""Phase P6 混合检索评测门禁运行器（D01/D08）。"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

AGENT_ROOT = Path(__file__).resolve().parents[2]
if str(AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENT_ROOT))

from app.services.hybrid_retrieval import HybridRetrievalEngine, verify_hard_constraints  # noqa: E402
from evaluation.metrics.ir_metrics import (  # noqa: E402
    aggregate_metrics,
    mrr,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
)


def run_eval_gate(
    *,
    corpus_path: Path | None = None,
    dataset_path: Path | None = None,
    output_path: Path | None = None,
    split: str | None = None,
) -> dict[str, Any]:
    corpus_file = corpus_path or (AGENT_ROOT / "evaluation" / "datasets" / "corpus_v1.json")
    dataset_file = dataset_path or (AGENT_ROOT / "evaluation" / "datasets" / "v2_p6_benchmark.json")
    report_file = output_path or (AGENT_ROOT / "evaluation" / "reports" / "p6_hybrid_eval_report.json")

    corpus = json.loads(corpus_file.read_text(encoding="utf-8"))
    dataset = json.loads(dataset_file.read_text(encoding="utf-8"))
    engine = HybridRetrievalEngine()

    case_reports: list[dict[str, Any]] = []
    ir_cases: list[dict[str, Any]] = []
    channel_contributions: dict[str, int] = {}
    private_leak_count = 0

    raw_cases = dataset.get("cases") or []
    if split:
        raw_cases = [c for c in raw_cases if c.get("split") == split]

    for case in raw_cases:
        entity_type = case["entity_type"]
        items = corpus.get("achievements" if entity_type == "achievement" else "demands") or []
        by_id = {int(x["id"]): x for x in items}
        constraints = case.get("constraints") or {}
        expect_zero = bool(case.get("expect_zero_results"))

        t0 = time.perf_counter()
        out = engine.search(
            entity_type=entity_type,
            query=case["query"],
            corpus=items,
            keywords=case.get("keywords") or [],
            constraints=constraints,
            top_k=20,
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0
        returned_ids = [int(r["id"]) for r in out["results"]]

        forbidden_hits = [rid for rid in returned_ids if rid in set(case.get("forbidden_ids") or [])]
        constraint_violations = 0
        for rid in returned_ids:
            row = by_id[rid]
            ok, _ = verify_hard_constraints(entity_type, row, constraints)
            if not ok:
                constraint_violations += 1
            if row.get("status") != "published" or row.get("deleted_at") is not None:
                private_leak_count += 1
        constraint_violations += len(forbidden_hits)
        for ch, cnt in (out["diagnostics"].get("channelCounts") or {}).items():
            channel_contributions[ch] = channel_contributions.get(ch, 0) + int(cnt)

        relevant_ids = [int(x) for x in (case.get("relevant_ids") or [])]
        rel_set = set(relevant_ids)
        gains = dict.fromkeys(rel_set, 1.0)

        evidence_ok = all(
            isinstance(r.get("evidence"), list) and len(r["evidence"]) >= 1 for r in out["results"]
        )

        ir_row = {
            "expect_zero": expect_zero,
            "intent_ok": True,
            "constraint_ok": constraint_violations == 0,
            "hard_violation": constraint_violations > 0,
            "recall_5": recall_at_k(returned_ids, rel_set, 5) if rel_set else 1.0,
            "recall_10": recall_at_k(returned_ids, rel_set, 10) if rel_set else 1.0,
            "recall_20": recall_at_k(returned_ids, rel_set, 20) if rel_set else 1.0,
            "precision_5": precision_at_k(returned_ids, rel_set, 5) if rel_set else 1.0,
            "ndcg_5": ndcg_at_k(returned_ids, gains, 5) if gains else 1.0,
            "ndcg_10": ndcg_at_k(returned_ids, gains, 10) if gains else 1.0,
            "mrr": mrr(returned_ids, rel_set) if rel_set else 1.0,
            "zero_ok": (len(returned_ids) == 0) if expect_zero else True,
            "evidence_checked": len(returned_ids) > 0,
            "evidence_ok": evidence_ok,
            "latency_ms": latency_ms,
            "llm_calls": 0,
            "degraded": bool(out["diagnostics"]["degradedChannels"]),
        }
        ir_cases.append(ir_row)

        case_reports.append(
            {
                "id": case["id"],
                "category": case["category"],
                "returnedIds": returned_ids,
                "constraintViolations": constraint_violations,
                "diagnostics": out["diagnostics"],
                "metrics": {
                    "recall_5": ir_row["recall_5"],
                    "recall_10": ir_row["recall_10"],
                    "mrr": ir_row["mrr"],
                    "ndcg_10": ir_row["ndcg_10"],
                    "latency_ms": round(latency_ms, 3),
                },
            }
        )

    agg = aggregate_metrics(ir_cases)
    agg["privateLeakCount"] = private_leak_count
    agg["channelContributions"] = channel_contributions
    gate_checks = {
        "hardConstraintViolationRateZero": agg.get("hardConstraintViolationRate", 1.0) == 0.0,
        "privateLeakCountZero": private_leak_count == 0,
        "zeroResultAccuracy": agg.get("zeroResultAccuracy", 0.0) >= 0.90,
        "recallAt10Min": agg.get("recallAt10", 0.0) >= 0.85,
        "mrrMin": agg.get("mrr", 0.0) >= 0.70,
        "groundedEvidenceAccuracy": agg.get("groundedEvidenceAccuracy", 0.0) >= 0.95,
    }
    passed = all(gate_checks.values())

    report = {
        "datasetVersion": dataset.get("version"),
        "engineVersion": "hybrid-rrf-v1",
        "evaluationType": "DETERMINISTIC_OFFLINE_HYBRID_EVALUATION",
        "latencyDisclaimer": "离线内存语料库评测耗时仅反映算法与融合排序路径，不代表生产 PostgreSQL/远程向量模型延迟。",
        "summary": agg,
        "gateChecks": gate_checks,
        "passed": passed,
        "cases": case_reports,
    }

    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Phase P6 hybrid retrieval eval gate")
    parser.add_argument("--dataset", default=None)
    parser.add_argument("--split", default=None)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    report = run_eval_gate(
        dataset_path=Path(args.dataset) if args.dataset else None,
        output_path=Path(args.output) if args.output else None,
        split=args.split,
    )
    print("P6_EVAL_GATE=" + ("PASS" if report["passed"] else "FAIL"), json.dumps(report["summary"], ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
