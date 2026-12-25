"""「AI 分身」 routes of the admin portal. There is no public route: see docs/AI_COMPANION.md before adding one."""
from dataclasses import asdict
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, create_model, field_validator

from . import companion, companion_chat as chat, page as pages
from .access import audit
from .chat_model import ModelError

# Limits are companion.FIELDS, checked there so the admin reads one kind of message.
Persona = create_model("Persona", __config__=ConfigDict(extra="forbid"), **{f.name: (str, "") for f in companion.FIELDS})


class PersonaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    persona: Persona


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=chat.MAX_MESSAGE)


class ChatRequest(BaseModel):
    """The browser keeps the test conversation and sends the latest part of it; nothing is stored."""
    model_config = ConfigDict(extra="forbid")
    messages: list[ChatMessage] = Field(min_length=1, max_length=chat.MAX_TURNS)

    @field_validator("messages")
    @classmethod
    def fan_spoke_last(cls, messages):
        if messages[-1].role != "user":
            raise ValueError("the last message must be the fan's")
        return messages


def register(application, *, base, db, model, current_admin, collection_for, limit):
    base += "/api/companion"

    def described(persona, page, saved):
        return {"saved": saved, "persona": persona, "opening": companion.opening(persona, page), "model": model.name,
                "fields": [asdict(field) for field in companion.FIELDS]}

    @application.get(base, include_in_schema=False)
    def get_companion(request: Request, slug: str | None = None):
        current_admin(request)
        collection = collection_for(slug)
        with db.connection() as con:
            page, persona = pages.load(con, collection), companion.load(con, collection["id"])
        return described(persona or companion.starter(page), page, persona is not None)

    @application.put(base, include_in_schema=False)
    def put_companion(payload: PersonaRequest, request: Request, slug: str | None = None):
        session = current_admin(request, write=True)
        collection = collection_for(slug)
        with db.transaction() as con:
            page = pages.load(con, collection)
            try:
                clean = companion.validate(payload.persona.model_dump(), page)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            companion.store(con, collection["id"], clean)
            audit(con, "persona_edited", f"{collection['id']} by {session['username']}")
        return described(clean, page, True)

    @application.post(base + "/chat", include_in_schema=False)
    async def try_companion(payload: ChatRequest, request: Request, slug: str | None = None):
        session = current_admin(request, write=True)
        collection = collection_for(slug)
        if not model.name:
            raise HTTPException(503, "还没有配置 AI 模型（COMPANION_API_URL、COMPANION_API_KEY、COMPANION_MODEL）。")
        with db.connection() as con:
            persona, page = companion.load(con, collection["id"]), pages.load(con, collection)
        if not persona:
            raise HTTPException(409, "请先保存人设，再开始聊天。")
        limit("companion:" + session["username"], 300, 3600)   # each reply costs money
        try:
            return await chat.reply(model, persona, page, [m.model_dump() for m in payload.messages])
        except ModelError as error:
            raise HTTPException(502, str(error)) from None
