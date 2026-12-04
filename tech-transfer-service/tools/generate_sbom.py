"""生成 CycloneDX 1.5 JSON SBOM（P5-B / B01）。"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path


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


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent.parent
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
