"""CI 工程质量门禁工具（P5-B / B02）：迁移编号连续性、密钥静态扫描与 Release Manifest 生成。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from architecture_audit import audit_modules  # noqa: E402

_SECRET_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bsk-[A-Za-z0-9]{24,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{30,}\b"),
]


_LEGACY_DUPLICATE_PREFIXES = {4, 12}


def check_migrations(migrations_dir: Path) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not migrations_dir.exists():
        return False, [f"missing migrations dir: {migrations_dir}"]
    prefixes: dict[int, list[str]] = {}
    for sql in sorted(migrations_dir.glob("*.sql")):
        m = re.match(r"^(\d{3})_", sql.name)
        if not m:
            errors.append(f"invalid migration filename: {sql.name}")
            continue
        num = int(m.group(1))
        prefixes.setdefault(num, []).append(sql.name)
    for num, files in sorted(prefixes.items()):
        if len(files) > 1 and num not in _LEGACY_DUPLICATE_PREFIXES:
            errors.append(f"duplicate migration prefix {num:03d}: {files}")
    if prefixes:
        expected = list(range(min(prefixes), max(prefixes) + 1))
        missing = [f"{n:03d}" for n in expected if n not in prefixes]
        if missing:
            errors.append(f"non-sequential migration gaps: {missing}")
    return len(errors) == 0, errors


def check_secrets(repo_root: Path) -> tuple[bool, list[str]]:
    findings: list[str] = []
    for folder in ("tech-transfer-service", "nanshan-ai-agent", "deploy"):
        base = repo_root / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in {".py", ".sql", ".sh", ".yml", ".yaml", ".caddy"}:
                continue
            rel = path.relative_to(repo_root).as_posix()
            if "/tests/" in rel or rel.endswith("_test.py") or "test_" in path.name:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for pat in _SECRET_PATTERNS:
                if pat.search(text):
                    findings.append(f"{rel}: matched {pat.pattern}")
    return len(findings) == 0, findings


def generate_release_manifest(repo_root: Path, output: Path) -> dict[str, object]:
    try:
        sha = subprocess.check_output(["git", "-C", str(repo_root), "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        sha = "unknown"
    migrations_dir = repo_root / "tech-transfer-service" / "migrations" / "pg"
    latest_schema = max(
        (int(m.group(1)) for p in migrations_dir.glob("*.sql") if (m := re.match(r"^(\d{3})_", p.name))),
        default=0,
    )
    lock_file = repo_root / "tech-transfer-service" / "requirements.lock.txt"
    lock_sha = hashlib.sha256(lock_file.read_bytes()).hexdigest() if lock_file.exists() else ""
    manifest = {
        "commitSha": sha,
        "schemaVersion": f"{latest_schema:03d}",
        "lockfileSha256": lock_sha,
        "generatedAt": datetime.now(UTC).isoformat(),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent.parent
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default=str(repo_root / "deploy" / "release-manifest.json"))
    args = parser.parse_args()

    ok_mig, mig_err = check_migrations(repo_root / "tech-transfer-service" / "migrations" / "pg")
    ok_sec, sec_err = check_secrets(repo_root)
    arch = audit_modules(repo_root / "tech-transfer-service" / "modules")
    ok_arch = arch["cycleCount"] == 0
    manifest = generate_release_manifest(repo_root, Path(args.manifest))
    if not ok_mig or not ok_sec or not ok_arch:
        print(
            "CI_QUALITY_GATES=FAIL",
            {"migrations": mig_err, "secrets": sec_err, "architectureCycles": arch["cycles"]},
        )
        return 1
    print("CI_QUALITY_GATES=PASS", manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
