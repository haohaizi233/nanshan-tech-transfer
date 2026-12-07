"""生成 CycloneDX 1.5 JSON SBOM 与四端工作区依赖清单（P5-B / R2-G）。"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def parse_lockfile(path: Path) -> list[dict[str, str]]:
    components: list[dict[str, str]] = []
    if not path.exists():
        return components
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "==" not in line:
            continue
        name, version = line.split("==", 1)
        name = name.strip()
        version = version.split(";", 1)[0].strip()
        if not name or not version:
            continue
        components.append(
            {
                "type": "library",
                "name": name,
                "version": version,
                "purl": f"pkg:pypi/{name.lower()}@{version}",
            }
        )
    return components


def _parse_package_json(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {"dependencies": {}, "devDependencies": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        "dependencies": dict(data.get("dependencies") or {}),
        "devDependencies": dict(data.get("devDependencies") or {}),
    }


def build_sbom(lock_paths: list[Path]) -> dict[str, object]:
    merged: dict[tuple[str, str], dict[str, str]] = {}
    for p in lock_paths:
        for comp in parse_lockfile(p):
            merged[(comp["name"].lower(), comp["version"])] = comp
    components = sorted(merged.values(), key=lambda c: c["name"].lower())
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{hashlib.sha256(json.dumps(components, sort_keys=True).encode()).hexdigest()[:32]}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(UTC).isoformat(),
            "component": {"type": "application", "name": "nanshan-tech-transfer"},
        },
        "components": components,
    }


def build_workspace_inventory() -> dict[str, object]:
    return {
        "schemaVersion": 1,
        "packages": {
            "tech-transfer-service": {
                "ecosystem": "pypi",
                "dependencies": parse_lockfile(ROOT / "tech-transfer-service" / "requirements.lock.txt"),
            },
            "nanshan-ai-agent": {
                "ecosystem": "pypi",
                "dependencies": parse_lockfile(ROOT / "nanshan-ai-agent" / "requirements.lock.txt"),
            },
            "nanshan-frontend": {
                "ecosystem": "npm",
                **_parse_package_json(ROOT / "nanshan-frontend" / "package.json"),
            },
            "nanshan-miniapp": {
                "ecosystem": "npm",
                **_parse_package_json(ROOT / "南山小程序" / "南山" / "package.json"),
            },
        },
    }


def main() -> int:
    repo_root = ROOT
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        default=str(repo_root / "deploy" / "sbom.json"),
    )
    args = parser.parse_args()
    sbom = build_sbom(
        [
            repo_root / "tech-transfer-service" / "requirements.lock.txt",
            repo_root / "nanshan-ai-agent" / "requirements.lock.txt",
        ]
    )
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(sbom, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"SBOM written: {out} ({len(sbom['components'])} components)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
