"""算法备案：内容生态治理门禁。

- 关键词匹配 NFKC / 大小写归一，BLOCK 优先于 REVIEW；
- 自动审核写入独立记录表，外部游标用 SAVEPOINT 隔离，失败降级放行；
- 成果/需求创建、编辑、提交必须真实调用 moderate_fields（AST 断言）；
- 举报原因、复核状态机校验。
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.errors import BizError  # noqa: E402
from modules.moderation import service as moderation  # noqa: E402
from modules.moderation.keywords import decide, find_matches, normalize  # noqa: E402


class FakeCursor:
    def __init__(self, words=None, fail_select=False):
        self.words = words or []
        self.fail_select = fail_select
        self.executed: list[tuple[str, object]] = []
        self.rows: list[dict] = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        if self.fail_select and sql.lstrip().upper().startswith("SELECT"):
            raise RuntimeError("relation does not exist")
        if "FROM content_sensitive_word" in sql and sql.lstrip().upper().startswith("SELECT"):
            self.rows = self.words
        elif "RETURNING id" in sql:
            self.rows = [{"id": 123}]
        elif "SELECT COUNT(*)" in sql:
            self.rows = [{"c": 1}]
        else:
            self.rows = []
        return len(self.rows)

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _words():
    return [
        {"id": 1, "word": "赌博", "category": "illegal", "level": "BLOCK"},
        {"id": 2, "word": "虚假宣传", "category": "misleading", "level": "REVIEW"},
        {"id": 3, "word": "ＡＢＣ", "category": "spam", "level": "REVIEW"},
    ]


def test_normalize_handles_fullwidth_and_case():
    assert normalize("ＡＢＣ 赌博") == "abc 赌博"
    assert normalize(None) == ""


def test_find_matches_and_decision_priority():
    matches = find_matches("这里是abc和赌博内容", _words())
    words = {item["word"] for item in matches}
    assert {"abc", "赌博"}.issubset(words)
    assert decide(matches) == "BLOCK"
    assert decide([{"level": "REVIEW"}]) == "REVIEW"
    assert decide([]) == "PASS"


def test_moderate_text_records_decision_with_savepoint():
    cur = FakeCursor(words=_words())
    result = moderation.moderate_text(
        "描述里有赌博", target_type="achievement", target_id=7, user_id=3, cur=cur
    )
    assert result["decision"] == "BLOCK"
    assert result["matchedCount"] == 1
    assert result["recordId"] == 123
    sqls = [sql for sql, _ in cur.executed]
    assert any("SAVEPOINT content_moderation" in sql for sql in sqls)
    assert any("INSERT INTO content_moderation_record" in sql for sql in sqls)
    assert any("RELEASE SAVEPOINT content_moderation" in sql for sql in sqls)


def test_moderate_text_degrades_without_breaking_business_transaction():
    cur = FakeCursor(fail_select=True)
    result = moderation.moderate_text("任意文本", target_type="demand", cur=cur)
    assert result["decision"] == "PASS"
    assert result["degraded"] is True
    sqls = [sql for sql, _ in cur.executed]
    assert any("ROLLBACK TO SAVEPOINT content_moderation" in sql for sql in sqls)


def test_assert_allowed_blocks_only_block_decision():
    assert moderation.assert_allowed({"decision": "REVIEW", "matchedCount": 1})["decision"] == "REVIEW"
    with pytest.raises(BizError):
        moderation.assert_allowed({"decision": "BLOCK", "matchedCount": 2})


def test_moderate_fields_only_scans_approved_text_columns():
    cur = FakeCursor(words=_words())
    moderation.moderate_fields(
        {"title": "正常标题", "tech_intro": "含赌博描述", "contact_phone": "赌博"},
        "achievement",
        cur=cur,
    )
    insert_params = next(
        params for sql, params in cur.executed if "INSERT INTO content_moderation_record" in sql
    )
    assert "赌博" in insert_params[6]  # matched_words JSON
    assert "正常标题" not in insert_params[6]


def test_report_reason_whitelist():
    with pytest.raises(BizError):
        moderation.create_report(
            {"userId": 1, "userNo": "u1"},
            {"targetType": "achievement", "targetId": 1, "reason": "unknown", "detail": "x"},
        )


def _calls_in(path: Path, func_name: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                    names.add(sub.func.id)
    return names


@pytest.mark.parametrize(
    "path,func",
    [
        ("modules/achievement/service.py", "create_achievement"),
        ("modules/achievement/service.py", "update_achievement"),
        ("modules/achievement/service.py", "_transition"),
        ("modules/demand/service.py", "create_demand"),
        ("modules/demand/service.py", "update_demand"),
        ("modules/demand/service.py", "_transition"),
    ],
)
def test_real_content_write_paths_invoke_moderation(path, func):
    calls = _calls_in(ROOT / path, func)
    assert "moderate_fields" in calls
    assert "assert_allowed" in calls
