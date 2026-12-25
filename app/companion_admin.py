"""「AI 分身」 routes of the admin portal. There is no public route: see docs/AI_COMPANION.md before adding one."""
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, create_model

from . import companion, companion_chat as chat, companion_fans as fans, companion_ratings as ratings, page as pages
from .access import audit
from .chat_model import ModelError

# Limits are companion.FIELDS, checked there so the admin reads one kind of message.
Persona = create_model("Persona", __config__=ConfigDict(extra="forbid"), **{f.name: (str, "") for f in companion.FIELDS})


class PersonaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    persona: Persona


class FanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=chat.MAX_MESSAGE)]


class RatingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vote: Literal["up", "down"]


def register(application, *, base, db, catalog, model, current_admin, collection_for, limit):
    base += "/api/companion"

    def described(con, creator_id, page):
        persona, version = companion.load(con, creator_id)
        shown = persona or companion.starter(page)
        return {"saved": persona is not None, "version": version, "persona": shown, "opening": companion.opening(shown, page),
                "model": model.name, "fields": [asdict(field) for field in companion.FIELDS], "fans": fans.names(con, creator_id)}

    def fan_for(con, fan_id):
        fan = fans.get(con, fan_id)
        if not fan:
            raise HTTPException(404, "未找到这位粉丝，可能已经被清除。")
        return fan

    def fan_state(con, fan_id):
        fan = fan_for(con, fan_id)
        return {"fan": {key: fan[key] for key in ("id", "name", "underage")}, "messages": fans.messages(con, fan_id)}

    async def talk(request, fan_id, step):
        """Run one step of a conversation that costs money and may fail."""
        session = current_admin(request, write=True)
        if not model.name:
            raise HTTPException(503, "还没有配置 AI 模型（COMPANION_API_URL、COMPANION_API_KEY、COMPANION_MODEL）。")
        with db.connection() as con:
            fan = fan_for(con, fan_id)
            persona, version = companion.load(con, fan["creator_id"])
            page = pages.load(con, catalog.get(fan["creator_id"]))
        if not persona:
            raise HTTPException(409, "请先保存人设，再开始聊天。")
        limit("companion:" + session["username"], 300, 3600)
        try:
            return await step(fan, chat.Speaker(persona, version, page))
        except ModelError as error:
            raise HTTPException(502, str(error)) from None
        except chat.Gone:
            raise HTTPException(409, "这段聊天刚刚被修改或清除，请重试。") from None

    @application.get(base, include_in_schema=False)
    def get_companion(request: Request, slug: str | None = None):
        current_admin(request)
        collection = collection_for(slug)
        with db.connection() as con:
            return described(con, collection["id"], pages.load(con, collection))

    @application.put(base, include_in_schema=False)
    def put_companion(payload: PersonaRequest, request: Request, slug: str | None = None):
        session = current_admin(request, write=True)
        collection = collection_for(slug)
        with db.transaction() as con:
            page = pages.load(con, collection)
            try:
                companion.store(con, collection["id"], companion.validate(payload.persona.model_dump(), page))
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            audit(con, "persona_edited", f"{collection['id']} by {session['username']}")
            return described(con, collection["id"], page)

    @application.post(base + "/fans", include_in_schema=False)
    def add_fan(payload: FanRequest, request: Request, slug: str | None = None):
        current_admin(request, write=True)
        collection = collection_for(slug)
        with db.transaction() as con:
            try:
                return fan_state(con, fans.add(con, collection["id"], payload.name))
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            except LookupError as error:
                raise HTTPException(409, str(error)) from None

    @application.get(base + "/fans/{fan_id}", include_in_schema=False)
    def get_fan(fan_id: str, request: Request):
        current_admin(request)
        with db.connection() as con:
            return fan_state(con, fan_id)

    @application.post(base + "/fans/{fan_id}/chat", include_in_schema=False)
    async def try_chat(fan_id: str, payload: ChatRequest, request: Request):
        return await talk(request, fan_id, lambda fan, speaker: chat.answer(db, model, speaker, fan, payload.text))

    @application.post(base + "/fans/{fan_id}/retry", include_in_schema=False)
    async def try_another(fan_id: str, request: Request):
        result = await talk(request, fan_id, lambda fan, speaker: chat.another(db, model, speaker, fan))
        if not result:
            raise HTTPException(409, "还没有可以更换的回复。")
        return result

    @application.put(base + "/messages/{message_id}/rating", include_in_schema=False)
    def rate(message_id: int, payload: RatingRequest, request: Request):
        current_admin(request, write=True)
        with db.transaction() as con:
            if not ratings.rate(con, message_id, payload.vote):
                raise HTTPException(404, "未找到这条回复。")
        return {"vote": payload.vote}

    @application.get(base + "/ratings", include_in_schema=False)
    def list_ratings(request: Request, slug: str | None = None):
        current_admin(request)
        collection = collection_for(slug)
        with db.connection() as con:
            return {"ratings": ratings.listing(con, collection["id"])}

    @application.delete(base + "/ratings/{rating_id}", include_in_schema=False)
    def delete_rating(rating_id: int, request: Request):
        current_admin(request, write=True)
        with db.transaction() as con:
            if not ratings.delete(con, rating_id):
                raise HTTPException(404, "未找到这条评分。")
        return {"ok": True}
