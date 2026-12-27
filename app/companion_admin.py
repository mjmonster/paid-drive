"""「AI 分身」 routes of the admin portal. There is no public route: see docs/AI_COMPANION.md before adding one."""
from dataclasses import asdict
import logging
from typing import Annotated, Literal

from fastapi import BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, create_model, field_validator

from . import chat_terms, creators, companion, companion_chat as chat, companion_chooser as choosers, companion_fans as fans, companion_intro as intros, companion_look as looks, companion_memory as memory, companion_ratings as ratings, companion_ready as ready, companion_stats as stats, pack_orders, companion_rules as rules, page as pages
from .access import audit, normalize_email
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


class OrderRequest(BaseModel):
    """The pack, or the unlocking, as the buyer saw it: refused if it is no longer on offer at that price."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["pack", "unlock"] = "pack"
    replies: int = Field(strict=True, ge=1)
    price_cents: int = Field(strict=True, ge=0)
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    email: str | None = Field(None, max_length=254)


class TuningRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    packs: list[Pack] = Field(default=[], max_length=companion.MOST_PACKS)
    unlock_cents: int = _between("unlock_cents")
    unlock_replies: int = _between("unlock_replies")
    trial_rounds: int = _between("trial_rounds")
    context: int = _between("context")
    temperature: float = _between("temperature")

    @field_validator("packs")
    @classmethod
    def each_once(cls, packs):
        if len({p.replies for p in packs}) != len(packs):
            raise ValueError("two packs with the same number of replies")
        return packs


class FindRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: str = Field(min_length=1, max_length=254)
    audience: Literal[stats.AUDIENCES] = "customer"


class EventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal[stats.REPORTED]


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
RESTING = "AI 分身在休息，晚点再来吧。"
MISSED = "她刚才没接上话，请再发一次。这条不算次数。"
log = logging.getLogger("paiddrive.companion")
REFUSED = "这里面有不能记住的内容（健康、证件、住址、性、钱、联系方式或付费内容）。"


def register(application, *, base, db, catalog, model, current_admin, collection_for, limit, app_mode, gateway, settle_if_paid, site_support_qr):
    portal, base = base, base + "/api/companion"

    def described(con, creator_id, page):
        persona, version = companion.load(con, creator_id)
        shown = persona or companion.starter(page)
        return {"saved": persona is not None, "version": version, "persona": shown, "opening": companion.opening(shown, page),
                "model": model.name, "stage": companion.stage(con, creator_id), "ready": ready.checklist(con, creator_id, model.name),
                "tuning": companion.tuning(con, creator_id), "look": looks.load(con, creator_id), "usual_look": looks.Look().model_dump(), "gradients": looks.gradients(), "intro": intros.load(con, creator_id, page), "usual_intro": intros.draft(page), "advice": [] if support(page)["qr"] else ["客服二维码还没有设置，顾客点「联系客服」时加不到你们。请在「编辑」里，页面最下方的客服弹窗上传。"],
                "fields": [asdict(field) for field in companion.FIELDS], "fans": fans.names(con, creator_id)}

    def fan_for(con, fan_id):
        fan = fans.get(con, fan_id)
        if not fan:
            raise HTTPException(404, "未找到这位粉丝，可能已经被清除。")
        return fan

    def support(page) -> dict:
        """Where a buyer is sent with an order number, so never empty: her own words, else the site's."""
        own = page.get("support") or {}     # pages saved before this window existed have none
        qr = own.get("qr")
        return {"title": own.get("title") or "联系客服", "text": own.get("text") or pages.SUPPORT_TEXT,
                "qr": f"{portal}/api/page-media/{qr}?size=display" if qr else "/support-qr" if site_support_qr else None}

    def shown_order(order):
        """What the page needs of an order; the signed cashier address only while there is something to pay."""
        if not order:
            return None
        pending = order["status"] == "pending"
        return {**{key: order[key] for key in ("id", "kind", "reference", "status", "replies", "amount_cents")},
                "pay_url": gateway.pay_url(order["reference"], order["amount_cents"], "解锁 AI 聊天" if order["kind"] == "unlock" else f"聊天回复 {order['replies']} 条", "/payment/done") if pending and app_mode == "live" else None}

    def fan_state(con, fan_id):
        fan = fan_for(con, fan_id)
        tuning = companion.tuning(con, fan["creator_id"])
        return {"fan": {key: fan[key] for key in ("id", "name", "underage", "greetings")},
                "left": chat.left(fan, tuning), "unlocked": bool(fan["unlocked"]), "unlock": companion.unlocking(tuning), "trial_rounds": tuning["trial_rounds"], "paid": fan["paid_left"], "packs": tuning["packs"], "summary": fan["summary"],
                "order": shown_order(pack_orders.waiting(con, fan_id, app_mode)), "simulated": app_mode != "live",
                "messages": fans.messages(con, fan_id), "memories": fans.memories(con, fan_id)}

    def page_of(con, fan):
        return pages.load(con, catalog.get(fan["creator_id"]))

    def memory_for(con, memory_id):
        found = fans.memory(con, memory_id)
        if not found:
            raise HTTPException(404, "未找到这条记忆。")
        return found

    def check_open(con, fan):
        """The uploader's switch, asked on every message and purchase: off closes a page that is already open too.
        The admin's own pretend fans are for working on her, so they go on."""
        if fan["on_trial"] and companion.stage(con, fan["creator_id"]) == "off":
            raise HTTPException(409, "AI 分身已关闭。之前的聊天和没用完的回复都会保留。")

    async def talk(request, fan_id, step):
        """Run one step of a conversation that costs money and may fail."""
        session = current_admin(request, write=True)
        if not model.name:
            with db.connection() as con:
                raise HTTPException(503, RESTING if fan_for(con, fan_id)["on_trial"] else "还没有配置 AI 模型，请先填写「模型设置」。")
        with db.connection() as con:
            fan = fan_for(con, fan_id)
            persona, version = companion.load(con, fan["creator_id"])
            page, tuning = page_of(con, fan), companion.tuning(con, fan["creator_id"])
        if not persona:
            raise HTTPException(409, "请先保存人设，再开始聊天。")
        with db.connection() as con:
            check_open(con, fan)
        limit("companion:" + session["username"], 300, 3600)
        try:
            return await step(fan, chat.Speaker(persona, version, page, tuning))
        except ModelError as error:
            # What is wrong with the key or the balance is the admin's business: in the log and in the test chat.
            log.warning("model failed: %s", error)
            raise HTTPException(502, MISSED if fan["on_trial"] else str(error)) from None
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
            missing = payload.stage != "off" and ready.missing(con, collection["id"], model.name)
            if missing:
                raise HTTPException(409, f"还不能打开，请先设置：{missing}。")
            companion.switch(con, collection["id"], payload.stage)   # off is always allowed, also when nothing is saved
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

    @application.get(base + "/terms", include_in_schema=False)
    def get_terms(request: Request):
        current_admin(request)
        with db.connection() as con:
            return chat_terms.load(con)

    @application.put(base + "/terms", include_in_schema=False)
    def put_terms(payload: chat_terms.ChatTerms, request: Request):
        """The same for every uploader."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            try:
                chat_terms.store(con, payload)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            audit(con, "chat_terms", f"by {session['username']}")
            return chat_terms.load(con)

    @application.put(base + "/look", include_in_schema=False)
    def restyle(payload: looks.Look, request: Request, slug: str | None = None):
        session = current_admin(request, write=True)
        collection = collection_for(slug)
        with db.transaction() as con:
            page = pages.load(con, collection)
            try:
                look = looks.clean(payload, page, pages.media_kinds(con, collection["id"]))
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            if not looks.store(con, collection["id"], look):
                raise HTTPException(409, "请先保存人设。")
            audit(con, "companion_look", f"{collection['id']} by {session['username']}")
            return described(con, collection["id"], page)

    @application.put(base + "/intro", include_in_schema=False)
    def introduce(payload: intros.Intro, request: Request, slug: str | None = None):
        session = current_admin(request, write=True)
        collection = collection_for(slug)
        with db.transaction() as con:
            page = pages.load(con, collection)
            try:
                intro = intros.clean(payload, page, pages.media_kinds(con, collection["id"]))
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            if not intros.store(con, collection["id"], intro):
                raise HTTPException(409, "请先保存人设。")
            audit(con, "companion_intro", f"{collection['id']} by {session['username']}")
            return described(con, collection["id"], page)

    def chooser_state(con):
        return {"chooser": choosers.load(con), "uploaders": choosers.roster(con, app_mode, model.name, catalog)}

    @application.get(base + "/chooser", include_in_schema=False)
    def get_chooser(request: Request):
        current_admin(request)
        with db.connection() as con:
            return chooser_state(con)

    @application.put(base + "/chooser", include_in_schema=False)
    def put_chooser(payload: choosers.Chooser, request: Request):
        """The same page for everyone, whoever's page they come from."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            choosers.store(con, payload)
            audit(con, "companion_chooser", f"by {session['username']}")
            return chooser_state(con)

    @application.post(base + "/choose", include_in_schema=False)
    def choose(request: Request, slug: str | None = None):
        """Whom the visitor of the phone preview can talk to."""
        current_admin(request, write=True)
        collection = collection_for(slug)
        with db.connection() as con:
            shown = choosers.load(con)
            return {"chooser": {key: shown[key] for key in ("on", "title", "text")},
                    "cards": choosers.cards(con, app_mode, model.name, catalog, collection["id"], PREVIEW_FAN)}

    @application.post(base + "/preview", include_in_schema=False)
    def open_preview(request: Request, slug: str | None = None):
        """What the phone prototype shows. It talks as its own pretend fan, who gets the free trial a customer would."""
        current_admin(request, write=True)
        collection = collection_for(slug)
        with db.transaction() as con:
            if companion.stage(con, collection["id"]) != "preview":
                raise HTTPException(409, "手机预览没有打开。请在后台「AI 分身」里打开。")
            missing = ready.missing(con, collection["id"], model.name)   # something may have been removed since
            if missing:
                raise HTTPException(409, f"暂时打不开，请先在后台设置：{missing}。")
            page = pages.load(con, collection)
            fan = fans.named(con, collection["id"], PREVIEW_FAN)
            return {"name": rules.name_of(page), "avatar": page["profile"].get("avatar"), "cover": page["cover"].get("image"),
                    "look": looks.load(con, collection["id"]), "gradients": looks.gradients(), "terms": chat_terms.load(con), "support": support(page), "model": model.name,
                    "slug": collection["slug"], "intro": intros.load(con, collection["id"], page), "terms_version": chat_terms.confirmed(con),
                    "items": [{"id": item["id"], "title": item["title"], "url": f"{portal}/api/items/{collection['id']}/{collection['version']}/{item['id']}"}
                              for item in collection["items"][:collection["preview_count"]]],
                    "page": pages.for_viewer(page, collection, unlocked=False, payer_count=pages.payer_count(con, collection["id"], app_mode),
                                             peers=creators.row(con, app_mode, collection["id"])),
                    **fan_state(con, fan["id"] if fan else fans.add(con, collection["id"], PREVIEW_FAN, on_trial=True))}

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
        current_admin(request, write=True)
        with db.connection() as con:
            fan = fan_for(con, fan_id)
            if not chat.may_enter(fan, companion.tuning(con, fan["creator_id"])):
                raise HTTPException(409, "解锁以后才能和她聊天。")
        await talk(request, fan_id, lambda fan, speaker: chat.opened(db, model, speaker, fan))
        with db.connection() as con:
            return fan_state(con, fan_id)

    @application.post(base + "/fans/{fan_id}/orders", include_in_schema=False)
    async def order(fan_id: str, payload: OrderRequest, request: Request):
        """Unlock her, or buy a pack. Live: a ZPay order, paid in Alipay; the replies come when ZPay confirms. Demo: paid at once, no money."""
        session = current_admin(request, write=True)
        limit("pack-order:" + session["username"], 30, 3600)
        email = normalize_email(payload.email)
        with db.transaction() as con:
            fan, pack = fan_for(con, fan_id), payload.model_dump(exclude={"id", "email", "kind"})
            check_open(con, fan)
            if not fan["on_trial"] or fan["underage"]:
                raise HTTPException(409, "这位粉丝不能购买回复。")
            tuning, unlocking = companion.tuning(con, fan["creator_id"]), payload.kind == "unlock"
            if unlocking and fan["unlocked"] and not pack_orders.get(con, payload.id):
                raise HTTPException(409, "已经解锁过了，请刷新页面。")
            if not unlocking and not fan["unlocked"]:
                raise HTTPException(409, "请先解锁，再购买回复。")
            if pack not in ([companion.unlocking(tuning)] if unlocking else tuning["packs"]):
                raise HTTPException(409, "价格已经更新，请刷新后再选。")
            if unlocking and not pack["price_cents"]:   # nothing to pay, so no order
                fans.unlock(con, fan_id)
                fans.add_replies(con, fan_id, pack["replies"])
                stats.record(con, app_mode, fan, "unlocked")
                return {**fan_state(con, fan_id), "order": None}
            asked_before = pack_orders.waiting(con, fan_id, app_mode)
            order = pack_orders.place(con, app_mode, fan, payload.id, payload.kind, pack, email)
        if app_mode != "live":
            pack_orders.settle(db, order["id"], "demo-" + order["id"])
        elif asked_before and asked_before["id"] == order["id"]:
            await settle_if_paid(order)   # it may have been paid before the news reached us
        return order_state(order["id"], fan_id)

    def order_state(order_id, fan_id):
        with db.connection() as con:
            return {**fan_state(con, fan_id), "order": shown_order(pack_orders.get(con, order_id))}

    @application.post(base + "/orders/{order_id}/refresh", include_in_schema=False)
    async def refresh_pack_order(order_id: str, request: Request):
        session = current_admin(request, write=True)
        limit("pack-refresh:" + session["username"], 40, 60)
        with db.connection() as con:
            order = pack_orders.get(con, order_id)
        if not order or not order["fan_id"]:
            raise HTTPException(404, "未找到这笔订单。")
        if order["status"] == "pending" and order["mode"] == "live":
            await settle_if_paid(order)
        return order_state(order_id, order["fan_id"])

    def did(fan_id, *kinds):
        with db.transaction() as con:
            fan = fan_for(con, fan_id)
            for kind in kinds:
                stats.record(con, app_mode, fan, kind)

    @application.post(base + "/fans/{fan_id}/events", include_in_schema=False, status_code=204)
    def fan_event(fan_id: str, payload: EventRequest, request: Request):
        current_admin(request, write=True)
        did(fan_id, payload.kind)
        return Response(status_code=204)

    @application.post(base + "/orders/find", include_in_schema=False)
    def find_orders(payload: FindRequest, request: Request):
        """By order number or email. A POST, because an address ends up in server logs."""
        current_admin(request, write=True)
        with db.connection() as con:
            return {"orders": pack_orders.recent(con, app_mode, payload.audience, q=payload.q)}

    @application.get(base + "/stats", include_in_schema=False)
    def get_companion_stats(request: Request, days: int = 30, audience: Literal[stats.AUDIENCES] = "customer", slug: str | None = None):
        """How the AI chat is used, for one uploader or all of them."""
        current_admin(request)
        creator_id = collection_for(slug)["id"] if slug else None
        with db.connection() as con:
            return {"mode": app_mode, "audience": audience, **stats.report(con, app_mode, audience, days, creator_id),
                    "orders": pack_orders.recent(con, app_mode, audience, creator_id)}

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
            left = chat.left(fan, speaker.tuning)
            if result["id"]:
                did(fan_id, "chatted", *([] if fan["unlocked"] else ["tried"]), *(["ended"] if fan["unlocked"] and left == 0 else []))
            return {**result, "left": left, "paid": fan["paid_left"]}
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
