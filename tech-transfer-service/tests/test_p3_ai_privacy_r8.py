"""R8 AI 全链路隐私保护（CR-08）——专项测试（任务书 R8.5 清单全覆盖）。

信任边界（R8.3，不同边界策略不同）：
- 用户输入边界：用户自己的输入按产品隐私政策原样保存（与 legacy 一致）；
- 第三方模型输入边界：严格清洗（递归剥离联系方式/凭据，保留合法业务内容）；
- 模型输出边界 / 数据库持久化边界：递归清洗后落库（掩码联系方式保留、明文剥离）；
- 历史回放边界：读取时复核资源当前可见性与授权（下架/撤销即降级）；
- 日志边界：日志不得出现用户原文联系方式。

覆盖（R8.5）：durable chat 主链路 / legacy 路径 / 嵌套 Snapshot / LLM Payload 捕获 /
推荐解释 / 历史对话 / 私有成果下架 / 权限撤销 / 用户切换 / 日志及缓存 / 合法技术内容保留。
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

import psycopg2
import pytest
from psycopg2.extras import RealDictCursor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_migrations_fresh_replay import fresh_db, migrated_db  # noqa: E402,F401

PG_DSN = os.getenv("SMS_TEST_POSTGRES_DSN") or (
    "postgresql://postgres:postgres123@127.0.0.1:5432/postgres" if os.getenv("SMS_TEST_POSTGRES") else None
)
pytestmark = pytest.mark.skipif(not PG_DSN, reason="需要 SMS_TEST_POSTGRES=1 实库环境")

RAW_PHONE = "13812341234"
RAW_EMAIL = "zhangsan@example.com"
PATENT_NO = "CN202410123456.7"
MODEL_NO = "ABC-1200型"
AMOUNT = "80万元"
PUBLIC_URL = "https://example.com/tech/123"


@contextmanager
def _cursor(conn, commit=False):
    cur = conn.cursor(cursor_factory=RealDictCursor)
    try:
        yield cur
        if commit:
            conn.commit()
    finally:
        cur.close()


def _factory(conn):
    def f(commit=False):
        return _cursor(conn, commit)

    return f


def _wire(monkeypatch, conn):
    """把 chat_runs / chat_store 的 get_cursor 接到测试库，短路速率与配置检查。"""
    from modules.ai import chat_runs, chat_store

    monkeypatch.setattr(chat_runs, "get_cursor", _factory(conn))
    monkeypatch.setattr(chat_store, "get_cursor", _factory(conn))
    monkeypatch.setattr(chat_runs, "require_ready", lambda: None)
    monkeypatch.setattr(chat_runs, "check_user_rate", lambda *a, **k: None)


def _new_user(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO app_user(user_no) VALUES (%s) RETURNING id", (f"r8-{uuid.uuid4().hex[:10]}",))
        uid = cur.fetchone()[0]
    conn.commit()
    return uid


def _seed_achievement(conn, owner_id, *, status="published", deleted=False, contact_phone=RAW_PHONE) -> int:
    with conn.cursor() as cur:
        cur.execute(
            f"""INSERT INTO achievement(owner_user_id, created_by_user_id, title, tech_intro, status, deleted_at,
                       contact_name, contact_phone, contact_email)
                       VALUES (%s, %s, %s, %s, %s, {'clock_timestamp()' if deleted else 'NULL'}, '张三', %s, %s)
                       RETURNING id""",
            (
                owner_id,
                owner_id,
                f"成果{uuid.uuid4().hex[:6]}",
                f"技术简介含{PATENT_NO}与{MODEL_NO}，报价{AMOUNT}，详见{PUBLIC_URL}",
                status,
                contact_phone,
                RAW_EMAIL,
            ),
        )
        aid = cur.fetchone()[0]
    conn.commit()
    return aid


def _seed_intent(conn, initiator_id, achievement_id, owner_id, *, status="accepted"):
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO cooperation_intent(initiator_user_id, target_type, target_id,
                       target_owner_user_id, status) VALUES (%s, 'achievement', %s, %s, %s)""",
            (initiator_id, achievement_id, owner_id, status),
        )
    conn.commit()


def _dirty_reply() -> str:
    return f"已为您对接，联系邮箱 {RAW_EMAIL}，电话 {RAW_PHONE}，专有技术 {PATENT_NO}"


def _dirty_cards(aid=None) -> list:
    return [
        {
            "card_type": "achievement",
            "id": aid or 1,
            "title": f"成果标题 {MODEL_NO}",
            "description": f"简介含电话{RAW_PHONE}与邮箱{RAW_EMAIL}，{PATENT_NO}",
            "matchReason": [f"匹配理由：报价{AMOUNT}，联系{RAW_PHONE}"],
            "advisorInsight": {"note": f"建议通过 {RAW_EMAIL} 沟通", "deep": {"tip": f"微信：wxabc123def {RAW_PHONE}"}},
            "advisorCautions": ["注意资质"],
            "contact": {"name": "张三", "phone": RAW_PHONE, "email": RAW_EMAIL},
        }
    ]


def _rows(conn, sql, params=()):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else []


def _complete(chat_store, user_id, turn_id, msg, reply, cards=None):
    gen = chat_store.capture_generation(user_id)
    out = chat_store.complete_turn(user_id, turn_id, msg, reply, cards, expected_generation=gen)
    assert out is not None, "complete_turn 未落库（expected_generation 不匹配）"
    return out


def _assert_no_raw_private(obj) -> None:
    blob = json.dumps(obj, ensure_ascii=False, default=str)
    assert RAW_PHONE not in blob, f"明文手机号泄露：{blob[:500]}"
    assert RAW_EMAIL not in blob, f"明文邮箱泄露：{blob[:500]}"


# ---------------------------------------------------------------------------
# R8.1 durable chat 主链路 + legacy 路径（持久化边界同策略）
# ---------------------------------------------------------------------------


def test_durable_chat_main_path_persists_sanitized(migrated_db, monkeypatch):
    from modules.ai import chat_runs

    _wire(monkeypatch, migrated_db)
    user_id = _new_user(migrated_db)

    chat_runs.submit_run(user_id, "turn-r8-1", f"我的电话是{RAW_PHONE}，请帮我评估")
    claimed = chat_runs.claim_one("r8-worker")
    assert claimed, "durable run 未被认领"

    result = {"success": True, "message": _dirty_reply(), "data": _dirty_cards(), "queryPlan": {}}
    assert chat_runs.finish_run(claimed, result=result)

    turn = _rows(migrated_db, "SELECT reply, cards, user_message FROM ai_chat_turn WHERE turn_id = %s", ("turn-r8-1",))[0]
    msgs = _rows(migrated_db, "SELECT role, content, cards FROM ai_chat_message ORDER BY id")

    # 模型输出/持久化边界：assistant 内容与卡片（含嵌套）无明文联系方式
    _assert_no_raw_private({"reply": turn["reply"], "cards": turn["cards"]})
    for m in msgs:
        if m["role"] == "assistant":
            _assert_no_raw_private({"content": m["content"], "cards": m["cards"]})
    # 用户输入边界：用户自己的输入原样保存（产品隐私政策，与 legacy 一致）
    assert RAW_PHONE in turn["user_message"]
    assert any(m["role"] == "user" and RAW_PHONE in m["content"] for m in msgs)
    # 合法业务内容保留
    assert PATENT_NO in turn["reply"]


def test_legacy_chat_path_persists_sanitized(migrated_db, monkeypatch):
    from modules.ai import chat_store

    _wire(monkeypatch, migrated_db)
    user_id = _new_user(migrated_db)

    chat_store.start_turn(user_id, "t-leg-1", "用户问题")
    _complete(chat_store, user_id, "t-leg-1", "用户问题", _dirty_reply(), _dirty_cards())

    turn = _rows(migrated_db, "SELECT reply, cards FROM ai_chat_turn WHERE turn_id = %s", ("t-leg-1",))[0]
    msgs = _rows(migrated_db, "SELECT role, content, cards FROM ai_chat_message ORDER BY id")
    _assert_no_raw_private({"reply": turn["reply"], "cards": turn["cards"]})
    for m in msgs:
        if m["role"] == "assistant":
            _assert_no_raw_private({"content": m["content"], "cards": m["cards"]})


# ---------------------------------------------------------------------------
# R8.2 嵌套结构递归清洗（受控深度/长度/数量）
# ---------------------------------------------------------------------------


def test_nested_structure_recursive_sanitize_with_limits():
    from modules.ai.privacy_sanitize import sanitize_structure

    nested = {
        "a": ["正常条目", f"列表里的电话{RAW_PHONE}"],
        "b": {"c": {"d": f"深层邮箱{RAW_EMAIL}", "e": [{"f": f"再深一层{RAW_PHONE}"}]}},
        "rich": f"<p>富文本 {RAW_EMAIL} 与 {PATENT_NO}</p>",
        "ocr": f"附件OCR：联系人 张三 电话{RAW_PHONE}",
    }
    out = sanitize_structure(nested)
    _assert_no_raw_private(out)
    # 合法业务内容保留
    assert PATENT_NO in json.dumps(out, ensure_ascii=False)
    assert "正常条目" in out["a"]

    # 深度上限：超深结构被截断而不是递归到底
    deep = {"l": 0}
    node = deep
    for i in range(1, 12):
        node["l"] = {"level": i, "txt": f"x{i}"}
        node = node["l"]
    out = sanitize_structure(deep, max_depth=4)
    depth = 0
    node = out
    while isinstance(node, dict) and isinstance(node.get("l"), dict):
        depth += 1
        node = node["l"]
    assert depth <= 5, f"深度限制失效：{depth}"

    # 文本长度上限
    out = sanitize_structure({"t": "长文" * 5000}, max_text=100)
    assert len(out["t"]) <= 100 + 20  # 允许截断标记余量

    # 候选数量上限
    out = sanitize_structure({"items": [f"i{i}" for i in range(200)]}, max_items=10)
    assert len(out["items"]) <= 12

    # 结构规模上限
    big = {f"k{i}": f"v{i}" for i in range(500)}
    out = sanitize_structure(big, max_nodes=50)
    assert len(out) <= 55


# ---------------------------------------------------------------------------
# R8.5 LLM 实际请求 Payload 捕获（第三方模型输入边界）
# ---------------------------------------------------------------------------


def test_llm_request_payload_captured_without_private_contact(migrated_db, monkeypatch):
    import modules.ai.provider as provider
    from config import settings

    captured = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def __iter__(self):
            payload = {
                "dimensions": {"innovation": {"score": 75, "comment": "ok"}},
                "conclusion": "ok",
                "highlights": ["h"],
                "report": [{"heading": "h", "content": "c"}],
            }
            body = json.dumps({"choices": [{"delta": {"content": json.dumps(payload, ensure_ascii=False)}}]})
            for line in (f"data: {body}".encode(), b"data: [DONE]"):
                yield line + b"\n"

    class _Opener:
        def open(self, req, timeout=None):
            captured["body"] = req.data.decode("utf-8")
            return _Resp()

    monkeypatch.setattr(provider, "_OPENER", _Opener())
    monkeypatch.setattr(settings, "AI_PROVIDER_BASE", "http://127.0.0.1:9", raising=False)
    monkeypatch.setattr(settings, "AI_PROVIDER_MODEL", "probe", raising=False)
    monkeypatch.setattr(settings, "AI_PROVIDER_KEY", "k", raising=False)
    monkeypatch.setattr(provider.evaluation, "normalize_llm_result", lambda d: d)
    monkeypatch.setattr(provider.evaluation, "assemble_result", lambda *a, **k: {"ok": True})

    snapshot = {
        "title": f"成果 {MODEL_NO}",
        "tech_intro": f"简介 {PATENT_NO}，报价{AMOUNT}",
        "application_fields": [f"领域A，联系{RAW_PHONE}", "领域B"],
        "innovation_points": [{"point": f"创新，邮箱{RAW_EMAIL}", "proof": {"ocr": f"OCR文本{RAW_PHONE}"}}],
    }
    provider.evaluate_achievement(snapshot)

    body = captured.get("body") or ""
    assert body, "未捕获 LLM 请求 Payload"
    _assert_no_raw_private(json.loads(body))
    assert PATENT_NO in body and MODEL_NO in body and AMOUNT in body


# ---------------------------------------------------------------------------
# R8.5 推荐解释 + 历史对话（持久化/回放边界）
# ---------------------------------------------------------------------------


def test_recommendation_explanation_and_history_sanitized(migrated_db, monkeypatch):
    from modules.ai import chat_store

    _wire(monkeypatch, migrated_db)
    user_id = _new_user(migrated_db)
    aid = _seed_achievement(migrated_db, user_id)

    chat_store.start_turn(user_id, "t-rec-1", "推荐需求")
    _complete(chat_store, user_id, "t-rec-1", "推荐需求", "为您推荐", _dirty_cards(aid))
    history = chat_store.list_history(user_id)

    _assert_no_raw_private(history["messages"])
    # 推荐解释（matchReason/advisorInsight 嵌套）逐层清洗
    cards = [c for m in history["messages"] for c in (m.get("cards") or [])]
    assert cards, "历史缺卡片"
    _assert_no_raw_private(cards)
    assert PATENT_NO in json.dumps(cards, ensure_ascii=False)


# ---------------------------------------------------------------------------
# R8.4 历史回放复核：私有成果下架 / 权限撤销
# ---------------------------------------------------------------------------


def test_delisted_achievement_history_card_degraded(migrated_db, monkeypatch):
    from modules.ai import chat_store

    _wire(monkeypatch, migrated_db)
    viewer = _new_user(migrated_db)
    owner = _new_user(migrated_db)
    aid = _seed_achievement(migrated_db, owner)

    chat_store.start_turn(viewer, "t-dl-1", "查询")
    _complete(chat_store, viewer, "t-dl-1", "查询", "结果", _dirty_cards(aid))
    # 回放时成果已下架（他人成果，viewer 无权访问受限内容）
    _rows(migrated_db, "UPDATE achievement SET status = 'draft' WHERE id = %s", (aid,))

    history = chat_store.list_history(viewer)
    cards = [c for m in history["messages"] for c in (m.get("cards") or [])]
    assert cards, "历史缺卡片"
    card = cards[0]
    assert card.get("contentUnavailable") is True, "下架成果历史卡片必须降级"
    assert not card.get("description"), "下架成果不得继续展示受限内容"
    _assert_no_raw_private(card)

    # 成果彻底删除同理
    _rows(migrated_db, "UPDATE achievement SET deleted_at = clock_timestamp() WHERE id = %s", (aid,))
    history = chat_store.list_history(viewer)
    cards = [c for m in history["messages"] for c in (m.get("cards") or [])]
    assert cards and cards[0].get("contentUnavailable") is True

    # 成果所有者本人仍可见自己的成果内容
    chat_store.start_turn(owner, "t-dl-2", "查询")
    _complete(chat_store, owner, "t-dl-2", "查询", "结果", _dirty_cards(aid))
    _rows(migrated_db, "UPDATE achievement SET deleted_at = NULL, status = 'draft' WHERE id = %s", (aid,))
    history = chat_store.list_history(owner)
    cards = [c for m in history["messages"] for c in (m.get("cards") or [])]
    own = next(c for c in cards if c.get("id") == aid)
    assert not own.get("contentUnavailable"), "所有者本人应可见自己的成果"


def test_permission_revoked_strips_contact_in_history(migrated_db, monkeypatch):
    from modules.ai import chat_store

    _wire(monkeypatch, migrated_db)
    viewer = _new_user(migrated_db)
    owner = _new_user(migrated_db)
    aid = _seed_achievement(migrated_db, owner)

    chat_store.start_turn(viewer, "t-perm-1", "查询")
    _complete(chat_store, viewer, "t-perm-1", "查询", "结果", _dirty_cards(aid))

    # 授权存续：accepted 对接 → 联系方式（掩码形态）随卡片保留
    _seed_intent(migrated_db, viewer, aid, owner, status="accepted")
    history = chat_store.list_history(viewer)
    cards = [c for m in history["messages"] for c in (m.get("cards") or [])]
    assert cards[0].get("contact"), "已接受对接的发起方应保留联系方式"

    # 权限撤销：对接撤回/拒绝 → 历史卡片不得继续携带联系方式
    _rows(migrated_db, "UPDATE cooperation_intent SET status = 'revoked' WHERE target_id = %s", (aid,))
    history = chat_store.list_history(viewer)
    cards = [c for m in history["messages"] for c in (m.get("cards") or [])]
    assert not cards[0].get("contact"), "权限撤销后历史卡片必须剥离联系方式"
    _assert_no_raw_private(cards[0])


# ---------------------------------------------------------------------------
# R8.5 用户切换 + 多轮引用（历史回放边界）
# ---------------------------------------------------------------------------


def test_user_switch_isolation_and_generation_replay(migrated_db, monkeypatch):
    from modules.ai import chat_store

    _wire(monkeypatch, migrated_db)
    user_a = _new_user(migrated_db)
    user_b = _new_user(migrated_db)

    chat_store.start_turn(user_a, "t-iso-1", "A 的隐私问题")
    _complete(chat_store, user_a, "t-iso-1", "A 的隐私问题", _dirty_reply(), _dirty_cards())

    # 用户切换：B 的历史不得包含 A 的任何内容
    history_b = chat_store.list_history(user_b)
    assert not history_b["messages"], "跨用户历史泄露"

    # 会话代际切换：generation 推进后旧代消息不再回放（回放边界过滤）
    _rows(migrated_db, "UPDATE ai_chat_session SET generation = generation + 1 WHERE user_id = %s", (user_a,))
    history_a = chat_store.list_history(user_a)
    assert not history_a["messages"], "会话切换后旧消息不得回放"


# ---------------------------------------------------------------------------
# R8.5 日志及缓存边界 + 合法技术内容保留
# ---------------------------------------------------------------------------


def test_logs_do_not_contain_raw_private_data(migrated_db, monkeypatch, caplog):
    import logging

    from modules.ai import chat_runs

    _wire(monkeypatch, migrated_db)
    user_id = _new_user(migrated_db)

    with caplog.at_level(logging.DEBUG):
        chat_runs.submit_run(user_id, "t-log-1", f"电话{RAW_PHONE}")
        claimed = chat_runs.claim_one("r8-worker")
        assert claimed
        chat_runs.finish_run(
            claimed,
            result={"success": True, "message": _dirty_reply(), "data": _dirty_cards(), "queryPlan": {}},
        )
        # 失败路径也要过（错误信息入库/日志）
        chat_runs.submit_run(user_id, "t-log-2", f"电话{RAW_PHONE}")
        claimed2 = chat_runs.claim_one("r8-worker")
        assert claimed2
        chat_runs.finish_run(claimed2, error=f"上游错误：{RAW_EMAIL}", error_reason="execution_error")

    _assert_no_raw_private(caplog.text)


def test_legal_technical_content_preserved_round_trip(migrated_db, monkeypatch):
    from modules.ai import chat_store

    _wire(monkeypatch, migrated_db)
    user_id = _new_user(migrated_db)
    aid = _seed_achievement(migrated_db, user_id)

    chat_store.start_turn(user_id, "t-legal-1", f"评估{PATENT_NO}")
    _complete(
        chat_store,
        user_id,
        "t-legal-1",
        f"评估{PATENT_NO}",
        f"{PATENT_NO}（{MODEL_NO}）报价{AMOUNT}，公开资料{PUBLIC_URL}",
        [{"card_type": "achievement", "id": aid, "title": MODEL_NO, "description": f"{PATENT_NO} 见 {PUBLIC_URL}"}],
    )
    history = chat_store.list_history(user_id)
    blob = json.dumps(history["messages"], ensure_ascii=False)
    for token in (PATENT_NO, MODEL_NO, AMOUNT, PUBLIC_URL):
        assert token in blob, f"合法业务内容被误删：{token}"
