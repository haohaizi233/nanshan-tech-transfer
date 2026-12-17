"""Bounded OpenAI-compatible HTTP adapter."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from time import monotonic
from typing import TYPE_CHECKING

import anyio
import httpx

from modules.ai_runtime.security import RuntimeFailure, pinned_url

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from modules.ai_runtime.schema import Model, Provider

    # 请求密钥：既支持明文字面量，也支持异步取密钥回调（callable(key) -> await key()）
    KeySource = str | Callable[[], Awaitable[str]]

MAX_RESPONSE = 2 * 1024 * 1024
_TRANSIENT = {408, 500, 502, 503, 504}
_BLOCKED = {"content_filter", "content_policy_violation", "safety_violation", "policy_violation"}


@dataclass(frozen=True)
class Completion:
    content: str
    usage: dict
    first_token_ms: int | None = None


def classify(status: int, body: bytes, retry: str | None) -> RuntimeFailure:
    try:
        error = json.loads(body).get("error") or {}
        code = error.get("code")
        code = code.lower() if isinstance(code, str) else ""
    except (ValueError, AttributeError):
        code = ""
    if code in _BLOCKED:
        return RuntimeFailure("content_blocked")
    if status == 403:
        return RuntimeFailure("access_denied")
    if status == 401:
        return RuntimeFailure("credential_invalid")
    if code in {"insufficient_quota", "billing_hard_limit_reached", "quota_exceeded"}:
        return RuntimeFailure("quota_exhausted", retry_after=300)
    if status == 429:
        seconds = 30
        if retry and retry.isascii() and retry.isdecimal() and len(retry) <= 9:
            seconds = int(retry)
        elif retry:
            try:
                when = parsedate_to_datetime(retry)
                if when.tzinfo is not None:
                    seconds = int((when - datetime.now(UTC)).total_seconds()) + 1
            except (ValueError, TypeError, OverflowError):
                pass
        return RuntimeFailure("rate_limited", retry_after=max(1, seconds))
    if status in _TRANSIENT:
        return RuntimeFailure("upstream_unavailable")
    if status == 404:
        return RuntimeFailure("model_unavailable")
    if status in {400, 422}:
        return RuntimeFailure("invalid_parameters")
    return RuntimeFailure("upstream_rejected")


async def _body(response: httpx.Response, limit: int = MAX_RESPONSE) -> bytes:
    data = bytearray()
    async for block in response.aiter_raw():
        data.extend(block)
        if len(data) > limit:
            raise RuntimeFailure("response_too_large")
    return bytes(data)


async def _stream(response: httpx.Response, progress, started: float, secret: str) -> Completion:
    parts = []
    pending = bytearray()
    usage = {}
    size = 0
    first = None
    ended = False
    safe_length = 0
    async for block in response.aiter_raw():
        size += len(block)
        if size > MAX_RESPONSE:
            raise RuntimeFailure("response_too_large")
        pending.extend(block)
        while (newline := pending.find(b"\n")) >= 0:
            line = bytes(pending[:newline]).strip()
            del pending[: newline + 1]
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                ended = True
                break
            chunk = json.loads(data)
            if isinstance(chunk.get("usage"), dict):
                usage = chunk["usage"]
            choices = chunk.get("choices") or []
            if not choices:
                continue
            choice = choices[0]
            if choice.get("finish_reason") in _BLOCKED:
                raise RuntimeFailure("content_blocked")
            if choice.get("finish_reason") == "length":
                raise RuntimeFailure("truncated_output")
            piece = (choice.get("delta") or {}).get("content")
            if isinstance(piece, str) and piece:
                if first is None:
                    first = int((monotonic() - started) * 1000)
                parts.append(piece)
                assembled = "".join(parts)
                if secret in assembled:
                    raise RuntimeFailure("sensitive_output")
                # A credential can straddle two SSE records. Hold back any suffix
                # that could become a full credential when the next delta arrives.
                keep = min(len(secret) - 1, len(assembled))
                while keep and not secret.startswith(assembled[-keep:]):
                    keep -= 1
                safe = len(assembled) - keep
                if progress and safe > safe_length:
                    await anyio.to_thread.run_sync(progress, assembled[:safe], len(parts), abandon_on_cancel=True)
                    safe_length = safe
        if ended:
            break
    if not ended:
        raise RuntimeFailure("stream_interrupted")
    content = "".join(parts)
    if progress and len(content) > safe_length:
        await anyio.to_thread.run_sync(progress, content, len(parts), abandon_on_cancel=True)
    return Completion(content, usage, first)


class OpenAICompatible:
    async def request(self, provider: Provider, key: KeySource, resource: str, timeout: float, payload=None, progress=None):
        started = monotonic()
        try:
            with anyio.fail_after(timeout):
                url, headers, extensions = await pinned_url(provider, resource)
                if callable(key):
                    key = await key()
                headers["Authorization"] = f"Bearer {key}"
                if provider.adapter == "hermes":
                    headers["x-api-key"] = key
                headers["Accept-Encoding"] = "identity"
                async with httpx.AsyncClient(
                    trust_env=False,
                    follow_redirects=False,
                    timeout=httpx.Timeout(timeout, connect=min(timeout, 3.0)),
                ) as client:
                    method = "POST" if payload else "GET"
                    async with client.stream(
                        method, url, headers=headers, extensions=extensions, json=payload
                    ) as response:
                        if response.headers.get("Content-Encoding", "identity") != "identity":
                            raise RuntimeFailure("invalid_response")
                        if response.status_code >= 300:
                            try:
                                data = await _body(response, 8192)
                            except RuntimeFailure:
                                data = b""
                            raise classify(response.status_code, data, response.headers.get("Retry-After"))
                        if payload and payload.get("stream"):
                            return await _stream(response, progress, started, key)
                        data = await _body(response)
                        parsed = json.loads(data)
                        if key in json.dumps(parsed, ensure_ascii=False):
                            raise RuntimeFailure("sensitive_output")
                        return parsed
        except TimeoutError:
            raise RuntimeFailure("timeout") from None
        except httpx.TimeoutException:
            raise RuntimeFailure("timeout") from None
        except httpx.HTTPError:
            raise RuntimeFailure("network_error") from None
        except (ValueError, IndexError, TypeError, AttributeError):
            raise RuntimeFailure("invalid_response") from None

    async def complete(
        self,
        provider: Provider,
        model: Model,
        key: KeySource,
        messages: list[dict],
        params: dict,
        timeout: float,
        *,
        stream: bool = False,
        structured: bool = False,
        progress=None,
    ) -> Completion:
        payload = {"model": model.upstream_id, "messages": messages, "stream": stream, **params}
        if structured and provider.adapter != "hermes":
            payload["response_format"] = {"type": "json_object"}
        result = await self.request(provider, key, "chat/completions", timeout, payload, progress)
        if not stream:
            try:
                choice = result["choices"][0]
                if choice.get("finish_reason") in _BLOCKED:
                    raise RuntimeFailure("content_blocked")
                if choice.get("finish_reason") == "length":
                    raise RuntimeFailure("truncated_output")
                content = choice["message"]["content"]
                if isinstance(content, list):
                    content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
                usage = result.get("usage")
                result = Completion(content, usage if isinstance(usage, dict) else {})
            except (KeyError, ValueError, IndexError, TypeError, AttributeError):
                raise RuntimeFailure("invalid_response") from None
        if not isinstance(result.content, str) or not result.content.strip():
            raise RuntimeFailure("empty_response")
        return result

    async def discover(self, provider: Provider, key: str) -> list[str]:
        response = await self.request(provider, key, "models", 5)
        if not isinstance(response, dict) or not isinstance(response.get("data"), list):
            raise RuntimeFailure("discovery_unavailable")
        return [
            item["id"]
            for item in response["data"][:100]
            if isinstance(item, dict) and isinstance(item.get("id"), str) and 0 < len(item["id"]) <= 200
        ]


_ADAPTER = OpenAICompatible()
ADAPTERS = {"openai": _ADAPTER, "qwen_compatible": _ADAPTER, "hermes": _ADAPTER}
