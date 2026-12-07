"""Export FastAPI OpenAPI JSON and generate TypeScript DTO definitions (P5-C / C05)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SERVICE_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _SERVICE_ROOT.parent


def _ts_ident(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"Schema_{cleaned}"
    return cleaned


def _schema_to_ts(schema: dict[str, Any] | None, *, indent: int = 2) -> str:
    if not isinstance(schema, dict):
        return "unknown"
    if "$ref" in schema:
        ref_name = schema["$ref"].rsplit("/", 1)[-1]
        return _ts_ident(ref_name)
    for comb in ("anyOf", "oneOf"):
        if comb in schema and isinstance(schema[comb], list):
            parts = [_schema_to_ts(item, indent=indent) for item in schema[comb]]
            return " | ".join(dict.fromkeys(parts)) or "unknown"
    if "allOf" in schema and isinstance(schema["allOf"], list):
        parts = [_schema_to_ts(item, indent=indent) for item in schema["allOf"]]
        return " & ".join(dict.fromkeys(parts)) or "unknown"
    if "enum" in schema and isinstance(schema["enum"], list):
        vals = [json.dumps(v) for v in schema["enum"]]
        return " | ".join(vals) or "unknown"

    typ = schema.get("type")
    if typ == "string":
        return "string"
    if typ in ("integer", "number"):
        return "number"
    if typ == "boolean":
        return "boolean"
    if typ == "null":
        return "null"
    if typ == "array":
        item_ts = _schema_to_ts(schema.get("items"), indent=indent)
        return f"Array<{item_ts}>"
    if typ == "object" or "properties" in schema:
        props = schema.get("properties")
        if not isinstance(props, dict) or not props:
            return "Record<string, unknown>"
        required = set(schema.get("required") or [])
        pad = " " * indent
        lines = ["{"]
        for prop_name, prop_schema in sorted(props.items()):
            opt = "" if prop_name in required else "?"
            safe_key = prop_name if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", prop_name) else json.dumps(prop_name)
            lines.append(f"{pad}{safe_key}{opt}: {_schema_to_ts(prop_schema, indent=indent + 2)};")
        lines.append(" " * max(0, indent - 2) + "}")
        return "\n".join(lines)
    return "unknown"


def generate_ts_declarations(spec: dict[str, Any]) -> str:
    schemas = ((spec.get("components") or {}).get("schemas")) or {}
    paths = spec.get("paths") or {}

    lines: list[str] = [
        "/* eslint-disable */",
        "// Auto-generated from FastAPI OpenAPI schema by tech-transfer-service/tools/export_openapi.py",
        "",
    ]

    for name in sorted(schemas):
        schema = schemas[name]
        ident = _ts_ident(name)
        ts_body = _schema_to_ts(schema, indent=2)
        if ts_body.startswith("{"):
            lines.append(f"export interface {ident} {ts_body}")
        else:
            lines.append(f"export type {ident} = {ts_body};")
        lines.append("")

    lines.append("export interface ApiEndpoints {")
    for path in sorted(paths):
        methods = [
            m.upper()
            for m in sorted((paths[path] or {}).keys())
            if m.lower() in {"get", "post", "put", "patch", "delete"}
        ]
        method_union = " | ".join(json.dumps(m) for m in methods) or "never"
        lines.append(f"  {json.dumps(path)}: {method_union};")
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def export_contracts(
    *,
    openapi_out: Path | None = None,
    ts_out: Path | None = None,
) -> dict[str, Any]:
    if str(_SERVICE_ROOT) not in sys.path:
        sys.path.insert(0, str(_SERVICE_ROOT))
    from app import app

    spec = app.openapi()
    openapi_path = openapi_out or (_REPO_ROOT / "docs" / "api" / "openapi.json")
    ts_path = ts_out or (_REPO_ROOT / "nanshan-frontend" / "src" / "types" / "api-generated.d.ts")

    openapi_path.parent.mkdir(parents=True, exist_ok=True)
    openapi_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    ts_path.parent.mkdir(parents=True, exist_ok=True)
    ts_content = generate_ts_declarations(spec)
    ts_path.write_text(ts_content, encoding="utf-8")

    return {
        "openapiPath": str(openapi_path),
        "tsPath": str(ts_path),
        "pathCount": len(spec.get("paths") or {}),
        "schemaCount": len(((spec.get("components") or {}).get("schemas")) or {}),
    }


def check_contracts(
    *,
    openapi_out: Path | None = None,
    ts_out: Path | None = None,
) -> tuple[bool, list[str]]:
    if str(_SERVICE_ROOT) not in sys.path:
        sys.path.insert(0, str(_SERVICE_ROOT))
    from app import app

    spec = app.openapi()
    openapi_path = openapi_out or (_REPO_ROOT / "docs" / "api" / "openapi.json")
    ts_path = ts_out or (_REPO_ROOT / "nanshan-frontend" / "src" / "types" / "api-generated.d.ts")

    expected_openapi = json.dumps(spec, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    expected_ts = generate_ts_declarations(spec)

    drifted: list[str] = []
    for path, expected in ((openapi_path, expected_openapi), (ts_path, expected_ts)):
        if not path.exists():
            drifted.append(str(path))
            continue
        actual = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        if actual != expected.replace("\r\n", "\n"):
            drifted.append(str(path))
    return (len(drifted) == 0), drifted


def main() -> int:
    parser = argparse.ArgumentParser(description="Export FastAPI OpenAPI JSON & TypeScript DTO declarations")
    parser.add_argument("--openapi-out", default=None)
    parser.add_argument("--ts-out", default=None)
    parser.add_argument("--check", action="store_true", help="Verify checked-in contracts match FastAPI app.openapi()")
    args = parser.parse_args()

    openapi_out = Path(args.openapi_out) if args.openapi_out else None
    ts_out = Path(args.ts_out) if args.ts_out else None
    if args.check:
        ok, drifted = check_contracts(openapi_out=openapi_out, ts_out=ts_out)
        if not ok:
            print("OPENAPI_CHECK=FAIL", json.dumps({"drifted": drifted}, ensure_ascii=False))
            return 1
        print("OPENAPI_CHECK=PASS")
        return 0

    result = export_contracts(
        openapi_out=openapi_out,
        ts_out=ts_out,
    )
    print("OPENAPI_EXPORT=PASS", json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
