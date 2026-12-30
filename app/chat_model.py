"""Adapter for the Chinese model provider behind the 「AI 分身」 prototype.

DeepSeek, Tencent, Alibaba and others all accept the same "chat completions" request, so the
provider is three settings, entered in the portal (app/companion_settings.py), and switching needs no code.
"""
from urllib.parse import urlsplit

import httpx

from . import model_usage
from .companion_settings import ModelSettings


class ModelError(Exception):
    """The message is for the admin and never carries the provider's own text, which may repeat the key."""


class Filtered(ModelError):
    """The provider's own content check stopped the answer."""


class ChatModel:
    def __init__(self, settings: ModelSettings):
        self.settings = settings
        # Network seam: tests swap in httpx.MockTransport; None means real HTTP.
        self.transport = None

    @property
    def name(self) -> str | None:
        """None until a provider, a model and a readable key are saved."""
        account = self.settings.account()
        return account and account.model

    async def answer(self, messages: list, max_tokens: int = 400, temperature: float = 1.0, kind: str = "reply") -> str:
        account = self.settings.account()
        if not account:
            raise ModelError("还没有设置 AI 模型。")
        body = {"model": account.model, "messages": messages, "max_tokens": max_tokens, "stream": False}
        if temperature != 1.0:   # what every provider uses anyway, and some models accept nothing else
            body["temperature"] = temperature
        if urlsplit(account.url).hostname == "api.deepseek.com":
            # On by default there; it would spend the token limit on thinking before a one-line chat reply.
            body["thinking"] = {"type": "disabled"}
        try:
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=False, transport=self.transport) as client:
                response = await client.post(account.url + "/chat/completions", json=body,
                                             headers={"Authorization": "Bearer " + account.key})
        except httpx.HTTPError:
            raise ModelError("AI 模型暂时无法连接，请稍后再试。") from None
        if response.status_code in (401, 403):
            raise ModelError("AI 模型的密钥无效或没有权限，请在「模型设置」里检查 API 密钥。")
        if response.status_code == 402:
            raise ModelError("AI 模型账户余额不足。")
        if response.status_code == 404:
            raise ModelError("模型服务商没有找到这个模型，请检查模型名称。")
        if response.status_code == 429:
            raise ModelError("AI 模型请求太频繁，请稍后再试。")
        if response.status_code != 200:
            raise ModelError(f"AI 模型没有接受这次请求（{response.status_code}）。")
        try:
            answered = response.json()
            model_usage.record(self.settings.db, kind, answered.get("usage"))   # charged for, whatever the answer is worth
            choice = answered["choices"][0]
            text = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ModelError("AI 模型的回复无法读取。") from None
        if choice.get("finish_reason") == "content_filter":
            raise Filtered("AI 模型的内容审核拦下了这次回复。")
        if not isinstance(text, str) or not text.strip():
            raise ModelError("AI 模型没有给出回复，请重试。")
        return text.strip()
