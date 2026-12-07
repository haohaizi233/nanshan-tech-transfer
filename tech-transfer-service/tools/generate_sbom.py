"""Deterministic dependency / SBOM inventory for all 4 workspace packages."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _parse_requirements(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    items: list[dict[str, str]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        items.append({"spec": line})
    return items


def _parse_package_json(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {"dependencies": {}, "devDependencies": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        "dependencies": dict(data.get("dependencies") or {}),
        "devDependencies": dict(data.get("devDependencies") or {}),
    }


def build_sbom() -> dict:
    return {
        "schemaVersion": 1,
        "packages": {
            "tech-transfer-service": {
                "ecosystem": "pypi",
                "dependencies": _parse_requirements(ROOT / "tech-transfer-service" / "requirements.txt"),
            },
            "nanshan-ai-agent": {
                "ecosystem": "pypi",
                "dependencies": (
                    _parse_requirements(ROOT / "nanshan-ai-agent" / "requirements.lock.txt")
                    or _parse_requirements(ROOT / "nanshan-ai-agent" / "requirements.txt")
                    or _parse_requirements(ROOT / "nanshan-ai-agent" / "requestment.txt")
                ),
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


if __name__ == "__main__":
    print(json.dumps(build_sbom(), ensure_ascii=False, indent=2))
