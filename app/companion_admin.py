"""「AI 分身」 routes of the admin portal. There is no public route: see docs/AI_COMPANION.md before adding one."""
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, create_model, field_validator

from . import companion, companion_chat as chat, companion_fans as fans, companion_memory as memory, companion_ratings as ratings, companion_rules as rules, page as pages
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


class StageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: Literal[companion.STAGES]


def _between(name):
    _, least, most = companion.TUNING[name]
    return Field(ge=least, le=most)


class Pack(BaseModel):
    model_config = ConfigDict(extra="forbid")
    replies: int = Field(strict=True, ge=companion.PACK["replies"][0], le=companion.PACK["replies"][1])
    price_cents: int = Field(strict=True, ge=companion.PACK["price_cents"][0], le=companion.PACK["price_cents"][1])


class PackRequest(Pack):
    """The pack as the buyer saw it: refused if it is no longer on offer at that price."""
    id: str = Field(pattern=r"^[0-9a-f]{32}$")


class TuningRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    packs: list[Pack] = Field(default=[], max_length=companion.MOST_PACKS)
    free_rounds: int = _between("free_rounds")
    context: int = _between("context")
    temperature: float = _between("temperature")

    @field_validator("packs")
    @classmethod
    def each_once(cls, packs):
        if len({p.replies for p in packs}) != len(packs):
            raise ValueError("two packs with the same number of replies")
        return packs


class SettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(max_length=40)
    model: str = Field(max_length=200)
    key: SecretStr = Field(default=SecretStr(""), max_length=1000)   # never echoed in an error


class GreetingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool


class CorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=memory.LONGEST_SUMMARY)]


class RatingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vote: Literal["up", "down"]


PREVIEW_FAN = "手机预览"
REFUSED = "这里面有不能记住的内容（健康、证件、住址、性、钱、联系方式或付费内容）。"


def register(application, *, base, db, catalog, model, current_admin, collection_for, limit):
    base += "/api/companion"

    def described(con, creator_id, page):
        persona, version = companion.load(con, creator_id)
        shown = persona or companion.starter(page)
        return {"saved": persona is not None, "version": version, "persona": shown, "opening": companion.opening(shown, page),
                "model": model.name, "stage": companion.stage(con, creator_id),
                "tuning": companion.tuning(con, creator_id), "fields": [asdict(field) for field in companion.FIELDS], "fans": fans.names(con, creator_id)}

    def fan_for(con, fan_id):
        fan = fans.get(con, fan_id)
        if not fan:
            raise HTTPException(404, "未找到这位粉丝，可能已经被清除。")
        return fan

    def fan_state(con, fan_id):
        fan = fan_for(con, fan_id)
        tuning = companion.tuning(con, fan["creator_id"])
        return {"fan": {key: fan[key] for key in ("id", "name", "underage", "greetings")},
                "left": chat.left(fan, tuning), "paid": fan["paid_left"], "packs": tuning["packs"], "summary": fan["summary"],
                "messages": fans.messages(con, fan_id), "memories": fans.memories(con, fan_id)}

    def page_of(con, fan):
        return pages.load(con, catalog.get(fan["creator_id"]))

    def memory_for(con, memory_id):
        found = fans.memory(con, memory_id)
        if not found:
            raise HTTPException(404, "未找到这条记忆。")
        return found

    async def talk(request, fan_id, step):
        """Run one step of a conversation that costs money and may fail."""
        session = current_admin(request, write=True)
        if not model.name:
            raise HTTPException(503, "还没有配置 AI 模型，请先填写「模型设置」。")
        with db.connection() as con:
            fan = fan_for(con, fan_id)
            persona, version = companion.load(con, fan["creator_id"])
            page, tuning = page_of(con, fan), companion.tuning(con, fan["creator_id"])
        if not persona:
            raise HTTPException(409, "请先保存人设，再开始聊天。")
        limit("companion:" + session["username"], 300, 3600)
        try:
            return await step(fan, chat.Speaker(persona, version, page, tuning))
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

    @application.put(base + "/stage", include_in_schema=False)
    def switch_stage(payload: StageRequest, request: Request, slug: str | None = None):
        session = current_admin(request, write=True)
        collection = collection_for(slug)
        with db.transaction() as con:
            if not companion.switch(con, collection["id"], payload.stage):
                raise HTTPException(409, "请先保存人设，再打开手机预览。")
            audit(con, "companion_stage", f"{collection['id']} {payload.stage} by {session['username']}")
            return described(con, collection["id"], pages.load(con, collection))

    @application.put(base + "/tuning", include_in_schema=False)
    def tune(payload: TuningRequest, request: Request, slug: str | None = None):
        session = current_admin(request, write=True)
        collection = collection_for(slug)
        with db.transaction() as con:
            if not companion.tune(con, collection["id"], payload.model_dump()):
                raise HTTPException(409, "请先保存人设。")
            audit(con, "companion_tuned", f"{collection['id']} {payload.model_dump_json()} by {session['username']}")
            return described(con, collection["id"], pages.load(con, collection))

    @application.post(base + "/preview", include_in_schema=False)
    def open_preview(request: Request, slug: str | None = None):
        """What the phone prototype shows. It talks as its own pretend fan, who gets the free trial a customer would."""
        current_admin(request, write=True)
        collection = collection_for(slug)
        with db.transaction() as con:
            if companion.stage(con, collection["id"]) != "preview":
                raise HTTPException(409, "手机预览没有打开。请在后台「AI 分身」里打开。")
            page = pages.load(con, collection)
            fan = next((f["id"] for f in fans.names(con, collection["id"]) if f["name"] == PREVIEW_FAN), None)
            return {"name": rules.name_of(page), "avatar": page["profile"].get("avatar"),
                    **fan_state(con, fan or fans.add(con, collection["id"], PREVIEW_FAN, on_trial=True))}

    @application.get(base + "/settings", include_in_schema=False)
    def get_settings(request: Request):
        current_admin(request)
        return model.settings.described()

    @application.put(base + "/settings", include_in_schema=False)
    def put_settings(payload: SettingsRequest, request: Request):
        session = current_admin(request, write=True)
        with db.transaction() as con:
            try:
                model.settings.save(con, payload.provider, payload.model.strip(), payload.key.get_secret_value().strip())
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            audit(con, "companion_model_changed", f"{payload.provider} {payload.model.strip()} by {session['username']}")
        return model.settings.described()

    @application.delete(base + "/settings", include_in_schema=False)
    def remove_settings(request: Request):
        session = current_admin(request, write=True)
        with db.transaction() as con:
            model.settings.remove(con)
            audit(con, "companion_model_removed", f"by {session['username']}")
        return model.settings.described()

    @application.post(base + "/settings/test", include_in_schema=False)
    async def test_settings(request: Request):
        """One tiny question to the saved provider: is the key accepted and does the model exist?"""
        session = current_admin(request, write=True)
        limit("companion:" + session["username"], 300, 3600)
        try:
            await model.answer([{"role": "user", "content": "你好"}])
        except ModelError as error:
            raise HTTPException(502, str(error)) from None
        return {"ok": True}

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

    @application.post(base + "/fans/{fan_id}/open", include_in_schema=False)
    async def open_chat(fan_id: str, request: Request):
        """Her opening message or a greeting, if one is due, then the conversation. Slow when the model writes it."""
        await talk(request, fan_id, lambda fan, speaker: chat.opened(db, model, speaker, fan))
        with db.connection() as con:
            return fan_state(con, fan_id)

    @application.post(base + "/fans/{fan_id}/packs", include_in_schema=False)
    def simulate_pack(fan_id: str, payload: PackRequest, request: Request):
        """What buying a pack will feel like. Nothing is charged: real payment waits for docs/AI_COMPANION.md."""
        current_admin(request, write=True)
        with db.transaction() as con:
            fan, pack = fan_for(con, fan_id), payload.model_dump(exclude={"id"})
            if not fan["on_trial"] or fan["underage"]:
                raise HTTPException(409, "这位粉丝不能购买回复。")
            if pack not in companion.tuning(con, fan["creator_id"])["packs"]:
                raise HTTPException(409, "这个套餐已经更新，请刷新后再选。")
            fans.add_pack(con, fan_id, payload.id, pack)
            return fan_state(con, fan_id)

    @application.put(base + "/fans/{fan_id}/greetings", include_in_schema=False)
    def switch_greetings(fan_id: str, payload: GreetingsRequest, request: Request):
        current_admin(request, write=True)
        with db.transaction() as con:
            fan_for(con, fan_id)
            fans.allow_greetings(con, fan_id, payload.on)
            return fan_state(con, fan_id)

    @application.post(base + "/fans/{fan_id}/chat", include_in_schema=False)
    async def try_chat(fan_id: str, payload: ChatRequest, request: Request, later: BackgroundTasks):
        async def step(fan, speaker):
            result = await chat.answer(db, model, speaker, fan, payload.text)
            if not result["guard"]:
                later.add_task(memory.learn, db, model, speaker.page, fan_id)
            with db.connection() as con:
                fan = fans.get(con, fan_id) or fan
            return {**result, "left": chat.left(fan, speaker.tuning), "paid": fan["paid_left"]}
        return await talk(request, fan_id, step)

    @application.post(base + "/fans/{fan_id}/retry", include_in_schema=False)
    async def try_another(fan_id: str, request: Request):
        result = await talk(request, fan_id, lambda fan, speaker: chat.another(db, model, speaker, fan))
        if not result:
            raise HTTPException(409, "还没有可以更换的回复。")
        return result

    @application.put(base + "/fans/{fan_id}/summary", include_in_schema=False)
    def correct_summary(fan_id: str, payload: CorrectionRequest, request: Request):
        current_admin(request, write=True)
        with db.transaction() as con:
            text = " ".join(payload.text.split())
            if memory.clean_summary(text, page_of(con, fan_for(con, fan_id))) != text:
                raise HTTPException(422, REFUSED)
            fans.correct_summary(con, fan_id, text)
            return fan_state(con, fan_id)

    @application.put(base + "/memories/{memory_id}", include_in_schema=False)
    def correct_memory(memory_id: int, payload: CorrectionRequest, request: Request):
        current_admin(request, write=True)
        with db.transaction() as con:
            found, text = memory_for(con, memory_id), " ".join(payload.text.split())
            if not 0 < len(text) <= memory.LONGEST:
                raise HTTPException(422, f"一条记忆需要 1 到 {memory.LONGEST} 个字。")
            if not rules.may_remember(text, page_of(con, fan_for(con, found["fan_id"]))):
                raise HTTPException(422, REFUSED)
            fans.correct_memory(con, memory_id, text)
            return fan_state(con, found["fan_id"])

    @application.delete(base + "/memories/{memory_id}", include_in_schema=False)
    def delete_memory(memory_id: int, request: Request):
        current_admin(request, write=True)
        with db.transaction() as con:
            found = memory_for(con, memory_id)
            fans.delete_memory(con, memory_id)
            return fan_state(con, found["fan_id"])

    @application.delete(base + "/fans/{fan_id}/messages", include_in_schema=False)
    def clear_messages(fan_id: str, request: Request):
        """Only the conversation: what was learnt from it stays."""
        current_admin(request, write=True)
        with db.transaction() as con:
            fan_for(con, fan_id)
            fans.clear_messages(con, fan_id)
            return fan_state(con, fan_id)

    @application.delete(base + "/fans/{fan_id}", include_in_schema=False)
    def erase_fan(fan_id: str, request: Request):
        session = current_admin(request, write=True)
        with db.transaction() as con:
            fan = fan_for(con, fan_id)
            fans.erase(con, fan_id)
            audit(con, "companion_fan_erased", f"{fan['creator_id']} by {session['username']}")
        return {"ok": True}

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
