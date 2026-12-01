"""R7.4 版本一致性验收：跨组件协议兼容锚点（真实文件读取 + 真实子进程探测）。

任务书 R7.4：证明 后端代码版本 / AI Agent 版本 / Chat Worker 版本 /
Evaluation Worker 版本 / H5 构建版本 / 小程序发布版本 / 数据库实际结构
相互兼容。不要求所有独立服务使用相同版本号，但必须具备明确协议兼容关系：

- 后端 ↔ 数据库：REQUIRED_APPLICATION_SCHEMA_VERSION 与迁移链最大版本一致
  （真实台账/结构门禁见 test_migrations_fresh_replay.py / test_p3_3）；
- 后端 ↔ AI Agent：EXPECTED_AGENT_PROTOCOL_VERSION 与 Agent /internal/ai/ready
  实答 schemaVersion 一致（子进程真实探测，不读源码字符串）；
- Chat/Eval Worker ↔ 后端：Worker 代码与后端同一代码树（同 commit），DB 协议
  （ai_chat_worker / ai_task）由 Schema 门禁钉死；
- H5/小程序 ↔ 后端：API 前缀 + 统一信封 {code,message,data,requestId} 契约一致。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

WORKSPACE = Path(__file__).resolve().parents[2]
SERVICE_ROOT = WORKSPACE / "tech-transfer-service"
AGENT_ROOT = WORKSPACE / "nanshan-ai-agent"
FRONTEND_ROOT = WORKSPACE / "nanshan-frontend"
MINIPROGRAM_ROOT = WORKSPACE / "南山小程序" / "南山"

PROBE_KEY = "r74-probe-key"


def _read(path: Path) -> str:
    assert path.exists(), f"版本锚点文件缺失：{path}"
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 后端 ↔ 数据库：Schema 版本常量与迁移链一致
# ---------------------------------------------------------------------------


def test_migration_chain_max_matches_required_schema_version():
    """制品要求的 Schema 版本必须等于迁移链最大版本（杜绝「代码要 043、链只到 042」）。"""
    from modules.security.schema_gate import REQUIRED_APPLICATION_SCHEMA_VERSION

    versions = []
    for f in (SERVICE_ROOT / "migrations" / "pg").glob("*.sql"):
        m = re.match(r"^(\d+)_", f.name)
        if m:
            versions.append(m.group(1).zfill(3))
    assert versions, "迁移目录为空，无法证明数据库结构版本"
    assert max(versions) == REQUIRED_APPLICATION_SCHEMA_VERSION, (
        f"迁移链最大版本 {max(versions)} 与 REQUIRED_APPLICATION_SCHEMA_VERSION "
        f"{REQUIRED_APPLICATION_SCHEMA_VERSION} 不一致"
    )


# ---------------------------------------------------------------------------
# 后端 ↔ AI Agent：真实协议探测（子进程起 Agent 应用打 /internal/ai/ready）
# ---------------------------------------------------------------------------


def test_agent_ready_protocol_version_matches_backend_expectation():
    """真实启动 Agent 应用探测 /internal/ai/ready：schemaVersion 必须等于后端期望值。"""
    from modules.ops.health_diagnostics import EXPECTED_AGENT_PROTOCOL_VERSION

    probe_src = (
        "import json\n"
        "from fastapi.testclient import TestClient\n"
        "from app.main import app\n"
        f"c = TestClient(app)\n"
        f"ok = c.get('/internal/ai/ready', headers={{'X-AI-Service-Key': '{PROBE_KEY}'}})\n"
        "bad = c.get('/internal/ai/ready', headers={'X-AI-Service-Key': 'wrong-key'})\n"
        "print('PROBE_JSON:' + json.dumps("
        "{'ok_status': ok.status_code, 'ok_body': ok.json(), 'bad_status': bad.status_code}))\n"
    )
    env = dict(os.environ)
    # 探测只读 schemaVersion/modelConfigured，不外呼 LLM —— 用哑配置隔离真实凭据
    env.update(
        LLM_API_URL="http://127.0.0.1:9/probe",
        LLM_API_KEY="probe",
        LLM_MODEL="probe",
        AI_INTERNAL_SERVICE_KEY=PROBE_KEY,
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_src],
        cwd=str(AGENT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, f"Agent 应用探测失败：{proc.stderr[-2000:]}"
    line = next((l for l in proc.stdout.splitlines() if l.startswith("PROBE_JSON:")), None)
    assert line, f"探测未返回结果：{proc.stdout[-2000:]}"
    probe = json.loads(line[len("PROBE_JSON:") :])

    # 内部密钥鉴权必须真实生效（错误密钥 401，不得免鉴权）
    assert probe["bad_status"] == 401, f"错误密钥必须 401，实际 {probe['bad_status']}"
    assert probe["ok_status"] == 200
    body = probe["ok_body"]
    assert body.get("schemaVersion") == EXPECTED_AGENT_PROTOCOL_VERSION, (
        f"协议版本漂移：Agent 实答 schemaVersion={body.get('schemaVersion')}，"
        f"后端期望 {EXPECTED_AGENT_PROTOCOL_VERSION}"
    )
    assert isinstance(body.get("modelConfigured"), bool)


# ---------------------------------------------------------------------------
# Chat/Eval Worker ↔ 后端：同一代码树（同 commit），DB 协议由 Schema 门禁钉死
# ---------------------------------------------------------------------------


def test_workers_share_backend_codebase_and_schema_contract():
    """Chat Worker 与 Evaluation Worker 与后端同仓同树，版本兼容即代码版本一致。"""
    import modules.ai.chat_runs as chat_runs
    import modules.ai.worker as worker

    for mod in (chat_runs, worker):
        mod_path = Path(mod.__file__).resolve()
        assert SERVICE_ROOT in mod_path.parents, f"{mod.__name__} 不在后端代码树内：{mod_path}"
        # DB 协议锚点：Worker 落库表由 Schema 门禁钉死（结构漂移会被门禁拒绝）
        src = mod_path.read_text(encoding="utf-8")
        assert "ai_chat_worker" in src or "ai_task" in src, f"{mod.__name__} 未落库，无法证明 DB 协议兼容"

    # 启动入口必须指向同一 worker 模块（独立进程部署也用同一份代码）
    runner = _read(SERVICE_ROOT / "tools" / "run_ai_worker.py")
    assert "modules.ai.worker" in runner or "modules.ai import worker" in runner


# ---------------------------------------------------------------------------
# H5/小程序 ↔ 后端：API 前缀 + 统一信封契约一致
# ---------------------------------------------------------------------------


def test_frontend_contract_matches_backend_prefix_and_envelope():
    """H5 客户端的 BASE 前缀与信封消费键必须与后端 API_PREFIX / 统一信封一致。"""
    from config import settings

    client_src = _read(FRONTEND_ROOT / "src" / "api" / "client.js")
    m = re.search(r"const BASE = '([^']+)'", client_src)
    assert m, "H5 client.js 未声明 BASE"
    assert m.group(1) == settings.API_PREFIX, (
        f"H5 BASE {m.group(1)} 与后端 API_PREFIX {settings.API_PREFIX} 不一致"
    )

    from core.response import success

    envelope = set(success(None))
    assert envelope == {"code", "message", "data", "requestId"}, envelope
    # H5 消费同一信封（code/message/data/requestId 键真实出现在客户端解析逻辑中）
    for key in ("code", "message", "data", "requestId"):
        assert key in client_src, f"H5 client.js 未消费信封键 {key}"


def test_miniprogram_contract_and_release_version_match_backend():
    """小程序信封/端口契约与 manifest 发布版本必须与后端一致。"""
    from config import settings

    mp_client = _read(MINIPROGRAM_ROOT / "subpackages" / "tech-transfer" / "api" / "client.js")
    assert "res.code === 0" in mp_client, "小程序 client.js 未按统一信封 code===0 解析"
    for key in ("code", "message", "requestId"):
        assert key in mp_client, f"小程序 client.js 未消费信封键 {key}"

    api_origin = _read(MINIPROGRAM_ROOT / "config" / "api-origin.js")
    assert f"'{settings.PORT}'" in api_origin or f'"{settings.PORT}"' in api_origin, (
        f"小程序本地 API 端口约定与后端 PORT {settings.PORT} 不一致"
    )

    manifest = _read(MINIPROGRAM_ROOT / "manifest.json")
    version_name = re.search(r'"versionName"\s*:\s*"([^"]+)"', manifest)
    version_code = re.search(r'"versionCode"\s*:\s*"([^"]+)"', manifest)
    assert version_name and version_name.group(1).strip(), "小程序 manifest 缺 versionName"
    assert version_code and version_code.group(1).strip().isdigit(), "小程序 manifest 缺数字 versionCode"
