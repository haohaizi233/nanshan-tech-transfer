"""Export the administration policy matrix from the running FastAPI schema."""

import json

from app import app
from core.rbac_enforcer import ADMIN_ROUTE_PERMISSIONS


def main() -> None:
    matrix = []
    for path, operations in sorted(app.openapi()["paths"].items()):
        if not path.startswith("/api/tech-transfer/v1/admin/"):
            continue
        for method in sorted(operations.keys() & {"get", "post", "patch", "put", "delete"}):
            rule = ADMIN_ROUTE_PERMISSIONS[method.upper(), path]
            matrix.append(
                {
                    "method": method.upper(),
                    "path": path,
                    "permission": rule.permission,
                    "dataPolicy": rule.data_policy,
                    "resource": rule.resource_type,
                    "stepUpPurpose": rule.step_up_purpose,
                    "businessModule": (operations[method].get("tags") or ["admin"])[0],
                    "potentialWrite": method != "get",
                    "denialTest": "test_all_protected_admin_endpoints_reject_outside_grant",
                }
            )
    if not matrix:
        raise RuntimeError("Empty admin route matrix")
    print(json.dumps(matrix, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
