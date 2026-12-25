"""Adapter for the Chinese model provider behind the 「AI 分身」 prototype.

DeepSeek, Tencent, Alibaba and others all accept the same "chat completions" request, so the
provider is three settings (COMPANION_API_URL, _API_KEY, _MODEL) and switching needs no code.
"""
from urllib.parse import urlsplit

import httpx

from .config import Settings


class ModelError(Exception):
    """The message is for the admin and never carries the provider's own text, which may repeat the key."""


class Filtered(ModelError):
    """The provider's own content check stopped the answer."""


class ChatModel:
    def __init__(self, settings: Settings):
        self.settings = settings
        # Network seam: tests swap in httpx.MockTransport; None means real HTTP.
        self.transport = None

    @property
    def name(self) -> str | None:
        return self.settings.companion_model or None

    async def answer(self, messages: list, max_tokens: int = 400) -> str:
        body = {"model": self.name, "messages": messages, "max_tokens": max_tokens, "stream": False}
        if urlsplit(self.settings.companion_api_url).hostname == "api.deepseek.com":
            # On by default there; it would spend the token limit on thinking before a one-line chat reply.
            body["thinking"] = {"type": "disabled"}
        try:
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=False, transport=self.transport) as client:
                response = await client.post(self.settings.companion_api_url + "/chat/completions", json=body,
                                             headers={"Authorization": "Bearer " + self.settings.companion_api_key})
        except httpx.HTTPError:
            raise ModelError("AI 模型暂时无法连接，请稍后再试。") from None
        if response.status_code in (401, 403):
            raise ModelError("AI 模型的密钥无效或没有权限，请检查 COMPANION_API_KEY。")
        if response.status_code == 402:
            raise ModelError("AI 模型账户余额不足。")
        if response.status_code == 429:
            raise ModelError("AI 模型请求太频繁，请稍后再试。")
        if response.status_code != 200:
            raise ModelError(f"AI 模型没有接受这次请求（{response.status_code}）。")
        try:
            choice = response.json()["choices"][0]
            text = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise ModelError("AI 模型的回复无法读取。") from None
        if choice.get("finish_reason") == "content_filter":
            raise Filtered("AI 模型的内容审核拦下了这次回复。")
        if not isinstance(text, str) or not text.strip():
            raise ModelError("AI 模型没有给出回复，请重试。")
        return text.strip()
