"""Versioned schema for the AI configuration control plane."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from types import MappingProxyType
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

SCHEMA_VERSION = 1
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Capability = Literal["text", "json", "stream", "reasoning", "tools", "vision", "embedding"]
SceneCode = Literal["intent_routing", "recommendation_rerank", "achievement_evaluation", "graph_analysis"]


@dataclass(frozen=True)
class Scene:
    label: str
    capabilities: frozenset[str]
    output_limit: int
    budget: float
    internal_only: bool = False


SCENES = MappingProxyType(
    {
        "intent_routing": Scene("智能对话 · 意图识别", frozenset({"text", "json"}), 2048, 20),
        "recommendation_rerank": Scene("科技成果匹配", frozenset({"text", "json"}), 4096, 30),
        "achievement_evaluation": Scene("成果智能评估", frozenset({"text", "json", "stream"}), 8192, 180, True),
        "graph_analysis": Scene("知识图谱分析", frozenset({"text", "json"}), 450, 15, True),
    }
)


class FrozenSchema(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False, hide_input_in_errors=True)


class Parameters(FrozenSchema):
    temperature: float | None = Field(default=None, strict=True, ge=0, le=2)
    top_p: float | None = Field(default=None, strict=True, gt=0, le=1)
    max_output_tokens: int | None = Field(default=None, strict=True, ge=1, le=8192)
    presence_penalty: float | None = Field(default=None, strict=True, ge=-2, le=2)
    frequency_penalty: float | None = Field(default=None, strict=True, ge=-2, le=2)
    reasoning_effort: Literal["low", "medium", "high"] | None = None
    thinking_enabled: bool | None = Field(default=None, strict=True)
    timeout_seconds: float | None = Field(default=None, strict=True, ge=0.25, le=180)
    max_concurrency: int | None = Field(default=None, strict=True, ge=1, le=64)


class Provider(FrozenSchema):
    id: Slug
    name: Label
    url: Annotated[str, StringConstraints(max_length=512)]
    adapter: Literal["openai", "hermes", "qwen_compatible"] = "openai"
    boundary: Literal["internal", "approved_external"] = "internal"
    enabled: bool = Field(default=True, strict=True)


class Model(FrozenSchema):
    id: Slug
    name: Label
    provider_id: Slug
    upstream_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    kind: Literal["generation", "embedding"] = "generation"
    capabilities: tuple[Capability, ...] = Field(default=("text",), max_length=7)
    credential_ids: tuple[UUID, ...] = Field(default=(), max_length=4)
    parameters: Parameters = Parameters()
    context_window: int | None = Field(default=None, strict=True, ge=256, le=4_194_304)
    output_limit: int | None = Field(default=None, strict=True, ge=1, le=8192)
    enabled: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def validate_model(self):
        if len(set(self.credential_ids)) != len(self.credential_ids):
            raise ValueError("duplicate credential")
        if (self.kind == "embedding") != ("embedding" in self.capabilities):
            raise ValueError("model kind and capabilities disagree")
        if self.output_limit and self.context_window and self.output_limit >= self.context_window:
            raise ValueError("output must fit the context window")
        return self


class SceneRoute(FrozenSchema):
    scene: SceneCode
    targets: tuple[Slug, ...] = Field(min_length=1, max_length=4)
    parameters: Parameters = Parameters()
    automatic_failover: bool = Field(default=True, strict=True)
    failure_threshold: int = Field(default=3, strict=True, ge=1, le=10)
    cooldown_seconds: int = Field(default=15, strict=True, ge=1, le=300)
    failure_window: int = Field(default=8, strict=True, ge=3, le=32)
    minimum_samples: int = Field(default=5, strict=True, ge=3, le=32)
    failure_rate_threshold: float = Field(default=0.7, strict=True, gt=0, le=1)
    recovery_successes: int = Field(default=1, strict=True, ge=1, le=5)

    @model_validator(mode="after")
    def sample_size(self):
        if self.minimum_samples > self.failure_window:
            raise ValueError("minimum samples exceed the failure window")
        return self


class Configuration(FrozenSchema):
    providers: tuple[Provider, ...] = Field(default=(), max_length=50)
    models: tuple[Model, ...] = Field(default=(), max_length=100)
    routes: tuple[SceneRoute, ...] = Field(default=(), max_length=len(SCENES))

    @model_validator(mode="after")
    def validate_references(self):
        providers = {provider.id: provider for provider in self.providers}
        models = {model.id: model for model in self.models}
        if len(providers) != len(self.providers) or len(models) != len(self.models):
            raise ValueError("duplicate provider or model")
        if len({route.scene for route in self.routes}) != len(self.routes):
            raise ValueError("duplicate scene")
        for model in self.models:
            provider = providers.get(model.provider_id)
            if not provider:
                raise ValueError("unknown provider")
            validate_parameters(model, provider, model.parameters)
        for route in self.routes:
            if len(set(route.targets)) != len(route.targets):
                raise ValueError("duplicate route target")
            scene = SCENES[route.scene]
            for target in route.targets:
                model = models.get(target)
                if not model or model.kind != "generation" or not scene.capabilities <= set(model.capabilities):
                    raise ValueError("model does not satisfy scene capabilities")
                provider = providers[model.provider_id]
                if (
                    not model.enabled
                    or not provider.enabled
                    or (scene.internal_only and provider.boundary != "internal")
                ):
                    raise ValueError("model does not satisfy scene policy")
                if route.parameters.max_concurrency is not None:
                    raise ValueError("concurrency limit belongs to the model")
                validate_parameters(model, provider, route.parameters)
        return self


def validate_parameters(model: Model, provider: Provider, params: Parameters) -> None:
    if params.reasoning_effort is not None or params.thinking_enabled is not None:
        if "reasoning" not in model.capabilities:
            raise ValueError("reasoning capability is required")
        if params.thinking_enabled is not None and provider.adapter != "qwen_compatible":
            raise ValueError("thinking switch is unsupported by this adapter")
        if params.reasoning_effort is not None and (provider.adapter != "openai" or params.thinking_enabled is False):
            raise ValueError("reasoning effort is unsupported for these settings")


def content_hash(content: dict) -> str:
    data = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()
