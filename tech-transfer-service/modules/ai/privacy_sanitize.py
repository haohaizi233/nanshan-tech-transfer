"""R8 AI 全链路隐私清洗（CR-08）——受控递归清洗与信任边界策略。

信任边界（R8.3，不同边界策略不同，禁止一刀切）：

- 用户输入边界：用户自己的输入按产品隐私政策原样保存（与 legacy chat_store 策略一致），
  但绝不直接外发第三方模型；
- 第三方模型输入边界：严格清洗（递归剥离联系方式/凭据，保留合法业务内容
  ——专利号、技术型号、正常金额、企业公开链接不得误删）；
- 模型输出边界：模型可能复读用户隐私，assistant 文本/卡片落库前递归清洗；
- 数据库持久化边界：assistant 内容与卡片（含嵌套 dict/list/富文本/OCR 文本/
  推荐依据）递归清洗后落库；掩码联系方式（138****1234）视为已脱敏可保留，
  明文联系方式/邮箱/凭据一律剥离；
- 用户可见输出边界：实时结果沿用既有权限门控（owner / accepted intent）；
- 历史回放边界：读取时复核资源当前可见性与授权（见 replay_guard，下架/撤销即降级）；
- 日志边界：日志不得记录用户原文联系方式（由调用方遵守，专项测试锁定）。

受控递归清洗限制（R8.2）：
- 最大递归深度 DEFAULT_MAX_DEPTH；
- 最大文本长度 DEFAULT_MAX_TEXT；
- 最大候选数量 DEFAULT_MAX_ITEMS；
- 最大结构规模 DEFAULT_MAX_NODES。
"""

from __future__ import annotations

from typing import Any

from modules.achievement.extract import strip_private_contact_text

DEFAULT_MAX_DEPTH = 6
DEFAULT_MAX_TEXT = 4000
DEFAULT_MAX_ITEMS = 50
DEFAULT_MAX_NODES = 500

_TRUNCATED = "…[截断]"
_TOO_DEEP = "…[层级过深]"
_TOO_MANY_ITEMS = "…[条目超限]"
_TOO_MANY_NODES = "…[结构超限]"


def sanitize_text(value: Any, max_length: int = DEFAULT_MAX_TEXT) -> str:
    """单行/多行文本清洗：剥离明文联系方式与凭据，保留合法业务内容，限长。"""
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    cleaned = strip_private_contact_text(text)
    cleaned = "" if cleaned is None else cleaned
    if max_length is not None and max_length > 0 and len(cleaned) > max_length:
        cleaned = cleaned[:max_length] + _TRUNCATED
    return cleaned


def sanitize_structure(
    value: Any,
    *,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_text: int = DEFAULT_MAX_TEXT,
    max_items: int = DEFAULT_MAX_ITEMS,
    max_nodes: int = DEFAULT_MAX_NODES,
) -> Any:
    """受控递归清洗 dict / list / str（富文本、OCR 文本、推荐依据等一视同仁）。

    数字/布尔/None 原样保留；超深/超量/超规模按标记截断，绝不递归到底。
    """
    counter = [0]

    def walk(node: Any, depth: int) -> Any:
        counter[0] += 1
        if counter[0] > max_nodes:
            return _TOO_MANY_NODES
        if isinstance(node, str):
            return sanitize_text(node, max_text)
        if isinstance(node, dict):
            if depth >= max_depth:
                return _TOO_DEEP
            out: dict[str, Any] = {}
            for key, val in node.items():
                if counter[0] >= max_nodes:
                    out["…"] = _TOO_MANY_NODES
                    break
                out[str(key)] = walk(val, depth + 1)
            return out
        if isinstance(node, (list, tuple)):
            if depth >= max_depth:
                return [_TOO_DEEP]
            items = list(node)[:max_items]
            out_list = [walk(item, depth + 1) for item in items]
            if len(node) > max_items:
                out_list.append(_TOO_MANY_ITEMS)
            return out_list
        return node

    return walk(value, 0)


def sanitize_cards(cards: Any, **limits) -> Any:
    """卡片数组清洗：整卡递归（含 contact 等嵌套块），非数组原样返回。"""
    if not isinstance(cards, list):
        return cards
    return [sanitize_structure(card, **limits) if isinstance(card, dict) else card for card in cards]
