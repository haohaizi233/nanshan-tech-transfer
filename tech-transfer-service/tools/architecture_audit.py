"""AST 架构依赖审计与循环依赖门禁工具（P5-C / C01）。"""

from __future__ import annotations

import argparse
import ast
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def audit_modules(modules_root: Path | None = None) -> dict[str, Any]:
    """扫描 modules/ 下所有 Python 文件的跨模块依赖并检测强连通分量（循环依赖）。"""
    if modules_root is None:
        modules_root = Path(__file__).resolve().parent.parent / "modules"

    graph: dict[str, set[str]] = defaultdict(set)
    edges: dict[tuple[str, str], list[str]] = defaultdict(list)
    file_line_counts: list[dict[str, Any]] = []
    all_modules: set[str] = set()

    for py_file in sorted(modules_root.rglob("*.py")):
        rel = py_file.relative_to(modules_root)
        src_mod = rel.parts[0]
        if src_mod == "__pycache__":
            continue
        all_modules.add(src_mod)
        try:
            text = py_file.read_text(encoding="utf-8")
            tree = ast.parse(text)
        except (OSError, SyntaxError):
            continue
        line_count = len(text.splitlines())
        if line_count >= 1000:
            file_line_counts.append({"file": rel.as_posix(), "lines": line_count})

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("modules."):
                dst_mod = node.module.split(".")[1]
                if dst_mod != src_mod:
                    all_modules.add(dst_mod)
                    graph[src_mod].add(dst_mod)
                    edges[(src_mod, dst_mod)].append(f"{rel.as_posix()}:{node.lineno} -> {node.module}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("modules."):
                        dst_mod = alias.name.split(".")[1]
                        if dst_mod != src_mod:
                            all_modules.add(dst_mod)
                            graph[src_mod].add(dst_mod)
                            edges[(src_mod, dst_mod)].append(f"{rel.as_posix()}:{node.lineno} -> {alias.name}")

    # Tarjan's Strongly Connected Components
    idx = [0]
    stack: list[str] = []
    on_stack: set[str] = set()
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    sccs: list[list[str]] = []

    def strongconnect(v: str) -> None:
        indices[v] = lowlink[v] = idx[0]
        idx[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(graph.get(v, ())):
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])
        if lowlink[v] == indices[v]:
            scc: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                scc.append(w)
                if w == v:
                    break
            if len(scc) > 1:
                sccs.append(sorted(scc))

    for mod in sorted(all_modules):
        if mod not in indices:
            strongconnect(mod)

    cycle_details: list[dict[str, Any]] = []
    for scc in sccs:
        scc_edges: list[str] = []
        for a in scc:
            for b in scc:
                scc_edges.extend(edges.get((a, b), []))
        cycle_details.append({"modules": scc, "edges": sorted(scc_edges)})

    return {
        "moduleCount": len(all_modules),
        "edgeCount": sum(len(v) for v in graph.values()),
        "cycleCount": len(cycle_details),
        "cycles": cycle_details,
        "oversizedFiles": sorted(file_line_counts, key=lambda x: x["lines"], reverse=True),
        "adjacency": {k: sorted(v) for k, v in sorted(graph.items()) if v},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Backend modules AST dependency & cycle audit")
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    parser.add_argument("--check", action="store_true", help="Exit non-zero if any circular dependency is detected")
    parser.add_argument("--modules-root", default=None, help="Override modules directory path")
    args = parser.parse_args()

    root = Path(args.modules_root) if args.modules_root else None
    report = audit_modules(root)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"ARCHITECTURE_AUDIT modules={report['moduleCount']} "
            f"edges={report['edgeCount']} cycles={report['cycleCount']}"
        )
        for cyc in report["cycles"]:
            print(f"  CYCLE: {cyc['modules']}")
            for e in cyc["edges"]:
                print(f"    - {e}")

    if args.check and report["cycleCount"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
