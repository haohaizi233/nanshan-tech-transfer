"""关键词过滤引擎。

规则来自 content_sensitive_word 表；匹配前做 NFKC 归一 + casefold，
避免全角/大小写变体绕过。命中后只回传命中的词条、类别和处置级别，
不回传用户原文（算法备案取证只需要命中事实，不需要留存敏感正文）。
"""

from __future__ import annotations

import unicodedata

from db import get_cursor


def normalize(text) -> str:
    """统一全角/大小写与连续空白，供匹配使用。"""
    if text is None:
        return ""
    value = unicodedata.normalize("NFKC", str(text)).casefold()
    return " ".join(value.split())


def load_words(cur=None) -> list[dict]:
    """读取启用中的关键词规则；cur 为外部游标时复用调用方事务。"""
    sql = (
        "SELECT id, word, category, level FROM content_sensitive_word "
        "WHERE enabled = TRUE ORDER BY length(word) DESC, id ASC"
    )
    if cur is not None:
        cur.execute(sql)
        rows = cur.fetchall() or []
    else:
        with get_cursor() as own:
            own.execute(sql)
            rows = own.fetchall() or []
    result = []
    for row in rows:
        word = normalize(row.get("word") if isinstance(row, dict) else row["word"])
        if not word:
            continue
        result.append(
            {
                "id": row["id"],
                "word": word,
                "category": row.get("category") or "other",
                "level": row.get("level") or "REVIEW",
            }
        )
    return result


def find_matches(text, words: list[dict]) -> list[dict]:
    """返回命中词列表（去重，按词长降序）。"""
    haystack = normalize(text)
    if not haystack or not words:
        return []
    hits: dict[str, dict] = {}
    for rule in words:
        word = normalize(rule["word"])
        if word in haystack and word not in hits:
            hits[word] = {
                "wordId": rule["id"],
                "word": word,
                "category": rule["category"],
                "level": rule["level"],
            }
    return sorted(hits.values(), key=lambda item: (-len(item["word"]), item["word"]))


def decide(matches: list[dict]) -> str:
    """任一词条为 BLOCK 即拦截；仅 REVIEW 命中转人工；无命中放行。"""
    levels = {item.get("level") for item in matches}
    if "BLOCK" in levels:
        return "BLOCK"
    if "REVIEW" in levels:
        return "REVIEW"
    return "PASS"
