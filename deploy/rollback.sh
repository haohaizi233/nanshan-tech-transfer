#!/usr/bin/env bash
set -euo pipefail

# 回滚脚本：切回指定 Git Commit 并重启受管服务与 Liveness/Readiness 验证
TARGET_REF="${1:-HEAD~1}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

cd "$REPO_ROOT"
echo "[rollback] target=${TARGET_REF}"
git checkout --detach "$TARGET_REF"
"${REPO_ROOT}/start_services.sh" restart
curl -fsS http://127.0.0.1:${PORT:-8787}/health/live >/dev/null
curl -fsS http://127.0.0.1:${AI_AGENT_PORT:-8001}/health/live >/dev/null
echo "[rollback] completed and liveness verified"
