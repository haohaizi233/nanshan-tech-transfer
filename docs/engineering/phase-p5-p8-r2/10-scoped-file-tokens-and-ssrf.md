# 10 — Scoped File Tokens & SSRF Hardening

- **Scoped Token (`core/file_token.py`)**: Upgraded to `v2:<user_id>:<file_id>:<purpose>:<expires>:<hmac_hex>` (TTL 1–900s) with `expected_purpose` verification and backward compatibility for legacy 4-part tokens.
- **Legacy Query Token Telemetry (`routes/file.py`, `core/observability.py`)**: Increments `nanshan_legacy_query_access_token_used_total`, sets `Deprecation: true` response header on legacy `?access_token=` usage, and sanitizes `Content-Disposition` filenames against header injection.
- **SSRF Proxy Hardening (`modules/file/service.py`)**: Unwraps IPv4-mapped IPv6 addresses (`::ffff:127.0.0.1`, `::ffff:169.254.169.254`), requires `ip.is_global`, rejects non-standard ports (outside 80/443), rejects empty DNS results, rejects userinfo URLs, and re-validates redirects.
- **Client Audit**: `nanshan-frontend/src/` and `南山小程序/南山/{utils,subpackages}/` contain zero `?access_token=` media URL constructions.
- **Verification Status**: **PASS** (`test_phase_p5_p8_r2_batch_f_file_security.py`, `test_a04_file_proxy_lifecycle.py`, `test_profile_avatar.py`: `14 passed`).
