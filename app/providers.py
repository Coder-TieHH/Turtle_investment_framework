"""模型提供商适配层；领域服务仅请求受 Schema 约束的 JSON。"""

from __future__ import annotations

import json
import os
import re
from abc import ABC, abstractmethod
from typing import Any

import requests

from app.schemas import ProviderSettings


def parse_model_json(content: str) -> dict[str, Any]:
    """解析 Schema 响应，并兼容 Markdown 代码围栏。

    这里只做传输层归一化：调用方仍须用 Pydantic Schema 和证据门禁校验解析结果；
    解释性文字绝不直接视作事实或声明。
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
    """DeepSeek 官方 OpenAI 兼容聊天端点。

    官方 SDK 将 ``thinking`` 放入 ``extra_body``；直接 HTTP 调用时它是顶层字段。
    研究任务需要推理过程，但响应仍须返回 JSON 并在本地校验。
    """

    DEFAULT_BASE_URL = "https://api.deepseek.com"

    def _post(self, payload: dict[str, Any]):
        """先尝试桌面 VPN 路由，再绕过故障的 HTTPS 代理。"""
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
        # 提取、规划和 D1–D6 属于机器校验的控制面输出。V4 Flash 的思考模式可能
        # 耗尽有限的输出额度，偶尔留下空的或非 JSON 的可见内容；此处关闭思考模式，
        # 下方叙事报告生成仍保留思考模式。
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
    """Anthropic Messages API 及兼容该协议的网关。

    配置的 ``api_base`` 是 Claude 兼容服务端点；除非用户已给出 Messages 路径，
    否则自动追加原生路径。
    """

    OFFICIAL_MESSAGES_URL = "https://api.anthropic.com/v1/messages"
    DEFAULT_TIMEOUT_SECONDS = 240

    def __init__(self, api_key: str, model: str, api_base: str | None = None):
        self.api_key, self.model = api_key, model
        base = api_base.rstrip("/") if api_base else None
        self.api_url = (base if base and base.endswith("/v1/messages") else f"{base}/v1/messages") if base else self.OFFICIAL_MESSAGES_URL
        self.session = requests.Session()
        # 显式配置的 Claude 兼容网关已是最终 API 地址。本机系统代理会中断其 TLS
        # 连接，因此该自定义端点不经过系统代理。
        if api_base:
            self.session.trust_env = False

    def generate_json(self, *, system: str, prompt: str, schema: dict[str, Any], max_tokens: int | None = None) -> dict[str, Any]:
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        # 通过 ANTHROPIC_AUTH_TOKEN 配置的 Claude Code 网关通常同时需要 Bearer
        # 认证与原生 x-api-key 请求头；官方 API 仍只需后者。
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
