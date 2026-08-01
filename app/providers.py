"""Provider adapters. Domain services only request schema-constrained JSON."""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from typing import Any

import requests

from app.schemas import ProviderSettings


class ModelProvider(ABC):
    @abstractmethod
    def generate_json(self, *, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError


class OpenAICompatibleProvider(ModelProvider):
    def __init__(self, api_base: str, api_key: str, model: str):
        self.api_base, self.api_key, self.model = api_base.rstrip("/"), api_key, model

    def generate_json(self, *, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        response = requests.post(
            f"{self.api_base}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"model": self.model, "temperature": 0,
                  "messages": [{"role": "system", "content": system},
                               {"role": "user", "content": f"{prompt}\n\nRequired JSON Schema:\n{json.dumps(schema)}"}],
                  "response_format": {"type": "json_object"}}, timeout=90,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return json.loads(content)


class AnthropicProvider(ModelProvider):
    def __init__(self, api_key: str, model: str):
        self.api_key, self.model = api_key, model

    def generate_json(self, *, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": self.model, "max_tokens": 4096, "temperature": 0, "system": system,
                  "messages": [{"role": "user", "content": f"{prompt}\n\nReturn JSON only matching: {json.dumps(schema)}"}]}, timeout=90,
        )
        response.raise_for_status()
        return json.loads(response.json()["content"][0]["text"])


def build_provider(settings: ProviderSettings, *, verifier: bool = False) -> ModelProvider:
    api_key = os.environ.get(settings.api_key_env)
    model = settings.verifier_model if verifier else settings.primary_model
    if not api_key:
        raise RuntimeError(f"模型密钥未配置：环境变量 {settings.api_key_env}")
    if not model:
        raise RuntimeError("请先设置主分析模型或复核模型")
    if settings.provider == "anthropic":
        return AnthropicProvider(api_key, model)
    return OpenAICompatibleProvider(settings.api_base or "https://api.openai.com/v1", api_key, model)
