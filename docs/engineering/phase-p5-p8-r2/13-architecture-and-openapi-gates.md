# 13 — Architecture & OpenAPI Gates

- **Module Architecture (`tech-transfer-service/tools/architecture_audit.py --check`)**: `ARCHITECTURE_AUDIT modules=28 edges=62 cycles=0` (0 circular dependencies, 0 `core -> modules` reverse dependencies).
- **OpenAPI Drift (`tech-transfer-service/tools/export_openapi.py --check`)**: `OPENAPI_CHECK=PASS` (`262` paths, `72` schemas in `docs/api/openapi.json` & `nanshan-frontend/src/types/api-generated.d.ts`).
- **Verification Status**: **PASS**.
