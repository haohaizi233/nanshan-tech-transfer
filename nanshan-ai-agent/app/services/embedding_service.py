"""语义向量生成与索引生命周期管理（Phase P6 / D02-D03）。

提供：
- 规范化文本拼接与 SHA-256 content_hash 计算；
- 可插拔 EmbeddingProvider（离线确定性哈希向量器 + HTTP OpenAI 兼容向量接口，含超时/重试/维度校验）；
- 幂等索引同步状态机（unchanged / ready / failed）。
"""

from __future__ import annotations

import hashlib
import json
import math
import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from typing import Any, Protocol


def canonical_entity_text(entity_type: str, item: dict[str, Any]) -> str:
    """将成果或需求的核心事实字段拼接为稳定文本，用于哈希校验与向量化。"""
    if entity_type == "achievement":
        fields = [
            str(item.get("title") or "").strip(),
            str(item.get("source_org_name") or "").strip(),
            str(item.get("tech_intro") or "").strip(),
            " ".join(str(x) for x in (item.get("application_fields") or []) if x),
            " ".join(str(x) for x in (item.get("innovation_points") or []) if x),
            str(item.get("maturity_level") or "").strip(),
        ]
    else:
        fields = [
            str(item.get("title") or "").strip(),
            str(item.get("org_name") or "").strip(),
            str(item.get("description") or "").strip(),
            str(item.get("region") or "").strip(),
            " ".join(str(x) for x in (item.get("coop_mode") or []) if x),
        ]
    return "\n".join(part for part in fields if part)


def compute_content_hash(entity_type: str, item: dict[str, Any]) -> str:
    canonical = f"{entity_type}\n{canonical_entity_text(entity_type, item)}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if len(vec_a) != len(vec_b):
        raise ValueError(f"Embedding dimension mismatch: {len(vec_a)} != {len(vec_b)}")
    if not vec_a:
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


class EmbeddingProvider(Protocol):
    model_version: str
    dims: int

    def embed(self, text: str) -> list[float]: ...


class DeterministicHashEmbeddingProvider:
    """确定性字符 n-gram 哈希向量器（用于离线评测、本地回归及远端不可用时降级）。"""

    def __init__(self, *, dims: int = 64, model_version: str = "hash-ngram-v1") -> None:
        if dims <= 0:
            raise ValueError("dims must be positive")
        self.dims = dims
        self.model_version = model_version

    def embed(self, text: str) -> list[float]:
        cleaned = str(text or "").strip().lower()
        vec = [0.0] * self.dims
        if not cleaned:
            return vec
        tokens = [cleaned[i : i + 2] for i in range(max(1, len(cleaned) - 1))]
        if len(cleaned) >= 3:
            tokens.extend(cleaned[i : i + 3] for i in range(len(cleaned) - 2))
        for tok in tokens:
            salted = f"{self.model_version}:{tok}"
            digest = hashlib.blake2b(salted.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dims
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            return vec
        return [round(v / norm, 6) for v in vec]


class HttpEmbeddingProvider:
    """OpenAI 兼容 `/embeddings` HTTP 客户端，带显式超时、重试与维度校验。"""

    def __init__(
        self,
        *,
        endpoint: str,
        api_key: str,
        model: str,
        dims: int,
        timeout_seconds: float = 5.0,
        max_retries: int = 1,
    ) -> None:
        cleaned_ep = endpoint.rstrip("/")
        if not cleaned_ep.startswith(("https://", "http://")):
            raise ValueError("Embedding endpoint must use http:// or https:// scheme")
        self.endpoint = cleaned_ep
        self.api_key = api_key
        self.model_version = model
        self.dims = dims
        self.timeout_seconds = max(0.5, float(timeout_seconds))
        self.max_retries = max(0, int(max_retries))

    def embed(self, text: str) -> list[float]:
        payload = json.dumps({"model": self.model_version, "input": text}, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        last_err: Exception | None = None
        for _ in range(self.max_retries + 1):
            req = urllib.request.Request(self.endpoint, data=payload, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                data = body.get("data") or []
                vec = [float(x) for x in (data[0].get("embedding") or [])]
                if len(vec) != self.dims:
                    raise ValueError(f"Expected {self.dims} dims, got {len(vec)}")
                return vec
            except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError, json.JSONDecodeError) as exc:
                last_err = exc
        raise RuntimeError(f"Embedding HTTP request failed: {last_err}")


@dataclass(frozen=True)
class EmbeddingIndexRecord:
    entity_type: str
    entity_id: int
    content_hash: str
    model_version: str
    dims: int
    embedding: tuple[float, ...]
    status: str  # pending | ready | failed
    error_message: str | None = None


def sync_embedding_record(
    existing: EmbeddingIndexRecord | None,
    entity_type: str,
    item: dict[str, Any],
    provider: EmbeddingProvider,
) -> tuple[EmbeddingIndexRecord, str]:
    """幂等同步单条实体向量：内容未变且模型一致时跳过重建。返回 (record, action)。"""
    entity_id = int(item["id"])
    content_hash = compute_content_hash(entity_type, item)
    if (
        existing is not None
        and existing.status == "ready"
        and existing.content_hash == content_hash
        and existing.model_version == provider.model_version
        and len(existing.embedding) == provider.dims
    ):
        return existing, "unchanged"

    text = canonical_entity_text(entity_type, item)
    try:
        vec = provider.embed(text)
        if len(vec) != provider.dims:
            raise ValueError(f"Embedding dimension mismatch: expected {provider.dims}, got {len(vec)}")
        rec = EmbeddingIndexRecord(
            entity_type=entity_type,
            entity_id=entity_id,
            content_hash=content_hash,
            model_version=provider.model_version,
            dims=provider.dims,
            embedding=tuple(vec),
            status="ready",
            error_message=None,
        )
        return rec, "updated"
    except Exception as exc:
        base_dims = provider.dims
        failed_rec = (
            replace(
                existing,
                content_hash=content_hash,
                model_version=provider.model_version,
                dims=base_dims,
                status="failed",
                error_message=str(exc)[:300],
            )
            if existing is not None
            else EmbeddingIndexRecord(
                entity_type=entity_type,
                entity_id=entity_id,
                content_hash=content_hash,
                model_version=provider.model_version,
                dims=base_dims,
                embedding=(),
                status="failed",
                error_message=str(exc)[:300],
            )
        )
        return failed_rec, "failed"
