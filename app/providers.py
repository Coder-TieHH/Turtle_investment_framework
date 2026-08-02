"""Provider adapters. Domain services only request schema-constrained JSON."""

from __future__ import annotations

import json
import os
import re
from abc import ABC, abstractmethod
from typing import Any

import requests

from app.schemas import ProviderSettings


def parse_model_json(content: str) -> dict[str, Any]:
    """Decode a schema response while tolerating a Markdown code fence.

    This is deliberately a transport normalization only: the caller still
    validates the decoded object against its Pydantic schema and evidence
    gate.  Explanatory prose is never treated as a fact or claim.
    """
    cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", content, flags=re.IGNORECASE)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        if start < 0:
            raise
        parsed, _ = json.JSONDecoder().raw_decode(cleaned[start:])
    if not isinstance(parsed, dict):
        raise ValueError("Model response must be a JSON object")
    return parsed


class ModelProvider(ABC):
    @abstractmethod
    def generate_json(self, *, system: str, prompt: str, schema: dict[str, Any], max_tokens: int | None = None) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def generate_text(self, *, system: str, prompt: str, max_tokens: int | None = None) -> str:
        raise NotImplementedError


class OpenAICompatibleProvider(ModelProvider):
    def __init__(self, api_base: str, api_key: str, model: str):
        self.api_base, self.api_key, self.model = api_base.rstrip("/"), api_key, model

    def generate_json(self, *, system: str, prompt: str, schema: dict[str, Any], max_tokens: int | None = None) -> dict[str, Any]:
        response = requests.post(
            f"{self.api_base}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"model": self.model, "temperature": 0,
                  "messages": [{"role": "system", "content": system},
                               {"role": "user", "content": f"{prompt}\n\nRequired JSON Schema:\n{json.dumps(schema)}"}],
                  "response_format": {"type": "json_object"},
                  **({"max_tokens": max_tokens} if max_tokens else {})}, timeout=90,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return parse_model_json(content)

    def generate_text(self, *, system: str, prompt: str, max_tokens: int | None = None) -> str:
        response = requests.post(f"{self.api_base}/chat/completions", headers={"Authorization": f"Bearer {self.api_key}"},
                                 json={"model": self.model, "temperature": 0,
                                       "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                                       **({"max_tokens": max_tokens} if max_tokens else {})}, timeout=120)
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]


class DeepSeekProvider(OpenAICompatibleProvider):
    """DeepSeek's official OpenAI-compatible chat endpoint.

    The official SDK puts ``thinking`` in ``extra_body``; with direct HTTP it
    is a top-level request member.  Research tasks need the reasoning pass,
    while the response is still required to be JSON and validated locally.
    """

    DEFAULT_BASE_URL = "https://api.deepseek.com"

    def _post(self, payload: dict[str, Any]):
        """Try the desktop VPN route, then bypass a broken HTTPS proxy."""
        url = f"{self.api_base}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=180)
            response.raise_for_status()
            return response
        except requests.RequestException:
            session = requests.Session()
            session.trust_env = False
            response = session.post(url, headers=headers, json=payload, timeout=180)
            response.raise_for_status()
            return response

    def generate_json(self, *, system: str, prompt: str, schema: dict[str, Any], max_tokens: int | None = None) -> dict[str, Any]:
        # Extraction, planning and D1--D6 are machine-validated control-plane
        # outputs.  V4 Flash's thinking mode can spend a bounded completion on
        # reasoning and occasionally leave an empty/non-JSON visible content
        # field.  Disable thinking here; narrative report generation below
        # remains in thinking mode.
        response = self._post({
                "model": self.model,
                "temperature": 0,
                "thinking": {"type": "disabled"},
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": f"{prompt}\n\nRequired JSON Schema:\n{json.dumps(schema)}"}],
                "response_format": {"type": "json_object"},
                **({"max_tokens": max_tokens} if max_tokens else {}),
            })
        return parse_model_json(response.json()["choices"][0]["message"]["content"])

    def generate_text(self, *, system: str, prompt: str, max_tokens: int | None = None) -> str:
        response = self._post({"model": self.model, "temperature": 0, "reasoning_effort": "high", "thinking": {"type": "enabled"},
                                       "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                                       **({"max_tokens": max_tokens} if max_tokens else {})})
        return response.json()["choices"][0]["message"]["content"]


class AnthropicProvider(ModelProvider):
    """Anthropic Messages API, including gateways compatible with its protocol.

    A configured ``api_base`` is a Claude-compatible service endpoint.  The
    native Messages path is appended unless the user already supplied it.
    """

    OFFICIAL_MESSAGES_URL = "https://api.anthropic.com/v1/messages"
    DEFAULT_TIMEOUT_SECONDS = 240

    def __init__(self, api_key: str, model: str, api_base: str | None = None):
        self.api_key, self.model = api_key, model
        base = api_base.rstrip("/") if api_base else None
        self.api_url = (base if base and base.endswith("/v1/messages") else f"{base}/v1/messages") if base else self.OFFICIAL_MESSAGES_URL
        self.session = requests.Session()
        # An explicitly configured Claude-compatible gateway is already the
        # final API hop.  On this desktop a system proxy terminates its TLS
        # connection, so do not route that custom endpoint through it.
        if api_base:
            self.session.trust_env = False

    def generate_json(self, *, system: str, prompt: str, schema: dict[str, Any], max_tokens: int | None = None) -> dict[str, Any]:
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        # Claude Code gateways configured through ANTHROPIC_AUTH_TOKEN commonly
        # require Bearer auth as well as the native x-api-key header.  The
        # official API continues to work with x-api-key alone.
        if self.api_url != self.OFFICIAL_MESSAGES_URL:
            headers["Authorization"] = f"Bearer {self.api_key}"
        response = self.session.post(
            self.api_url,
            headers=headers,
            json={"model": self.model, "max_tokens": max_tokens or int(os.getenv("TURTLE_MODEL_MAX_TOKENS", "12000")), "temperature": 0, "system": system,
                  "messages": [{"role": "user", "content": f"{prompt}\n\nReturn JSON only matching: {json.dumps(schema)}"}]},
            timeout=int(os.getenv("TURTLE_MODEL_TIMEOUT_SECONDS", str(self.DEFAULT_TIMEOUT_SECONDS))),
        )
        response.raise_for_status()
        return parse_model_json(response.json()["content"][0]["text"])

    def generate_text(self, *, system: str, prompt: str, max_tokens: int | None = None) -> str:
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        if self.api_url != self.OFFICIAL_MESSAGES_URL:
            headers["Authorization"] = f"Bearer {self.api_key}"
        response = self.session.post(self.api_url, headers=headers,
                                     json={"model": self.model, "max_tokens": max_tokens or int(os.getenv("TURTLE_MODEL_MAX_TOKENS", "12000")),
                                           "temperature": 0, "system": system, "messages": [{"role": "user", "content": prompt}]},
                                     timeout=int(os.getenv("TURTLE_MODEL_TIMEOUT_SECONDS", str(self.DEFAULT_TIMEOUT_SECONDS))))
        response.raise_for_status()
        return response.json()["content"][0]["text"]


def build_provider(settings: ProviderSettings, *, verifier: bool = False) -> ModelProvider:
    api_key = os.environ.get(settings.api_key_env)
    model = settings.verifier_model if verifier else settings.primary_model
    if not api_key:
        raise RuntimeError(f"模型密钥未配置：环境变量 {settings.api_key_env}")
    if not model:
        raise RuntimeError("请先设置主分析模型或复核模型")
    if settings.provider == "anthropic":
        return AnthropicProvider(api_key, model, settings.api_base)
    if settings.provider == "deepseek":
        return DeepSeekProvider(settings.api_base or DeepSeekProvider.DEFAULT_BASE_URL, api_key, model)
    return OpenAICompatibleProvider(settings.api_base or "https://api.openai.com/v1", api_key, model)
