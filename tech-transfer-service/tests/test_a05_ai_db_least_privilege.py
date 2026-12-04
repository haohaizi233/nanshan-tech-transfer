"""P5-A / A05：AI Agent 数据库最小权限与角色治理测试。"""

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
AI_AGENT_DIR = REPO_ROOT / "nanshan-ai-agent"


def _reload_ai_config(monkeypatch, env_vars: dict[str, str | None]):
    for key in (
        "APP_ENV",
        "LLM_API_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "DB_HOST",
        "DB_NAME",
        "DB_USER",
        "DB_PASSWORD",
        "AI_DB_USER",
        "AI_DB_PASSWORD",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("LLM_API_URL", "http://127.0.0.1:9999/v1")
    monkeypatch.setenv("LLM_API_KEY", "dummy-key")
    monkeypatch.setenv("LLM_MODEL", "dummy-model")
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_NAME", "tech_transfer")
    for k, v in env_vars.items():
        if v is not None:
            monkeypatch.setenv(k, v)

    spec = importlib.util.spec_from_file_location("nanshan_ai_agent_config", AI_AGENT_DIR / "app" / "config.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestA05AiDbLeastPrivilege:
    def test_production_blocks_missing_ai_db_user_or_fallback(self, monkeypatch):
        mod = _reload_ai_config(
            monkeypatch,
            {"APP_ENV": "production", "DB_USER": "app_svc", "DB_PASSWORD": "app_password"},
        )
        assert mod.settings.DB_USER == ""
        with pytest.raises(SystemExit) as exc:
            mod.settings.validate()
        assert exc.value.code == 1

    def test_production_blocks_same_user_as_business_or_superuser(self, monkeypatch):
        mod_same = _reload_ai_config(
            monkeypatch,
            {
                "APP_ENV": "production",
                "DB_USER": "app_svc",
                "DB_PASSWORD": "pw",
                "AI_DB_USER": "app_svc",
                "AI_DB_PASSWORD": "pw2",
            },
        )
        with pytest.raises(SystemExit):
            mod_same.settings.validate()

        mod_super = _reload_ai_config(
            monkeypatch,
            {
                "APP_ENV": "staging",
                "DB_USER": "app_svc",
                "DB_PASSWORD": "pw",
                "AI_DB_USER": "postgres",
                "AI_DB_PASSWORD": "pw2",
            },
        )
        with pytest.raises(SystemExit):
            mod_super.settings.validate()

    def test_production_allows_dedicated_ai_reader_user(self, monkeypatch):
        mod = _reload_ai_config(
            monkeypatch,
            {
                "APP_ENV": "production",
                "DB_USER": "app_svc",
                "DB_PASSWORD": "pw",
                "AI_DB_USER": "ai_reader_svc",
                "AI_DB_PASSWORD": "ai_pw",
            },
        )
        mod.settings.validate()
        assert mod.settings.DB_USER == "ai_reader_svc"

    def test_local_keeps_dev_fallback_working(self, monkeypatch):
        mod = _reload_ai_config(
            monkeypatch,
            {"APP_ENV": "local", "DB_USER": "dev_user", "DB_PASSWORD": "dev_pw"},
        )
        mod.settings.validate()
        assert mod.settings.DB_USER == "dev_user"

    def test_migration_049_defines_five_roles_and_no_hardcoded_passwords(self):
        sql = (
            REPO_ROOT / "tech-transfer-service" / "migrations" / "pg" / "049_phase_p5_a_db_roles_least_privilege.sql"
        ).read_text(encoding="utf-8")
        for role in ("migration_role", "application_role", "ai_reader_role", "monitoring_role", "backup_role"):
            assert role in sql
        for sensitive in ("user_credential", "auth_session", "auth_challenge", "app_user"):
            assert sensitive in sql
        assert "REVOKE ALL ON TABLE" in sql
        assert "PASSWORD '" not in sql.upper()
