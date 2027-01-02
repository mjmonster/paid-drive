"""「AI 分身」 routes of the admin portal. There is no public route: see docs/AI_COMPANION.md before adding one."""
from dataclasses import asdict
import logging
from typing import Annotated, Literal

from fastapi import BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, create_model, field_validator

from . import companion_talks as talks, companion_visitors as visitors, companion_wording as wording, chat_terms, creators, companion, companion_chat as chat, companion_chooser as choosers, companion_fans as fans, companion_intro as intros, companion_look as looks, companion_memory as memory, companion_ratings as ratings, companion_ready as ready, companion_stats as stats, pack_orders, companion_rules as rules, page as pages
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


class PhraseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class FindRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: str = Field(min_length=1, max_length=254)
    audience: Literal[stats.AUDIENCES] = "customer"


class SettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(max_length=40)
    model: str = Field(max_length=200)
    key: SecretStr = Field(default=SecretStr(""), max_length=1000)   # never echoed in an error


class CorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=memory.LONGEST_SUMMARY)]


PREVIEW_FAN = "手机预览"
REFUSED = "这里面有不能记住的内容（健康、证件、住址、性、钱、联系方式或付费内容）。"


class AdminDesk(talks.Desk):
    """A logged-in admin: with pretend fans in the tab, or trying the phone preview as one visitor. Real fans' chats
    are not theirs to open."""

    def __init__(self, site, current_admin, portal):
        self.site, self.current_admin, self.portal, self.media = site, current_admin, portal, portal + "/api/page-media"

    def caller(self, request, write=False):
        return self.current_admin(request, write=write)

    def spend(self, request, caller, what):
        most, seconds = {"talk": (300, 3600), "order": (30, 3600), "refresh": (40, 60), "event": (600, 60)}[what]
        self.site.limit(f"companion-{what}:" + caller["username"], most, seconds)

    def owns(self, fan, caller):
        return not fan["visitor"]

    def known(self, con, creator_id, caller):
        return fans.named(con, creator_id, PREVIEW_FAN)

    def meet(self, con, creator_id, caller):
        return fans.add(con, creator_id, PREVIEW_FAN, on_trial=True)

    def shut(self, con, collection):
        return companion.stage(con, collection["id"]) == "off"

    def closed(self, con, collection):
        if companion.stage(con, collection["id"]) == "off":
            return "手机预览没有打开。请在后台「AI 分身」里打开。"
        missing = ready.missing(con, collection["id"], self.site.model.name)   # something may have been removed since
        return f"暂时打不开，请先在后台设置：{missing}。" if missing else None

    def extras(self, con, collection, page):
        mode = self.site.app_mode
        return {"model": self.site.model.name,
                "items": [{"id": item["id"], "title": item["title"], "url": f"{self.portal}/api/items/{collection['id']}/{collection['version']}/{item['id']}"}
                          for item in collection["items"][:collection["preview_count"]]],
                "page": pages.for_viewer(page, collection, unlocked=False, payer_count=pages.payer_count(con, collection["id"], mode), peers=creators.row(con, mode, collection["id"]))}


def register(application, *, base, site, current_admin, page_editor, collection_for, app_url):
    db, catalog, model, limit, app_mode = site.db, site.catalog, site.model, site.limit, site.app_mode
    portal, base = base, base + "/api/companion"
    shared = talks.serve(application, base, AdminDesk(site, current_admin, portal), site, collection_for)
    support = site.support

    def described(con, creator_id, page):
        persona, version = companion.load(con, creator_id)
        shown = persona or companion.starter(page)
        return {"saved": persona is not None, "version": version, "persona": shown, "opening": companion.opening(shown, page),
                "model": model.name, "stage": companion.stage(con, creator_id), "chat_on": creators.chat_on(con, creator_id), "ready": ready.checklist(con, creator_id, model.name), "missing_for_fans": site.missing_for_fans(con, catalog.get(creator_id)),
                "tuning": companion.tuning(con, creator_id), "look": looks.load(con, creator_id), "usual_look": looks.Look().model_dump(), "gradients": looks.gradients(), "intro": intros.load(con, creator_id, page), "usual_intro": intros.draft(page), "advice": (["保存过的服务协议里还写着「不退款」和「一直有效」。请打开「协议和法律文字」的「协议」，看过新的写法再保存一次。粉丝会重新同意。"] if chat_terms.refuses_refunds(con) else [])
                + ([f"保存过的隐私政策里没有写「{'」和「'.join(chat_terms.left_out(con))}」。请打开「协议和法律文字」的「协议」，看过新的写法再保存一次。粉丝会重新同意。"] if chat_terms.left_out(con) else []) + ([f"开放账号或改为订阅之前，请先更新文字：{'；'.join(behind)}。请打开「协议和法律文字」，里面已经填好新的写法，看过再保存。改了协议，粉丝会重新同意。"] if (behind := chat_terms.behind(con)) else []) + ([] if support(page)["qr"] else ["客服二维码还没有设置，顾客点「联系客服」时加不到你们。请在「编辑」里，页面最下方的客服弹窗上传。"]),
                "terms": chat_terms.load(con), "terms_fields": chat_terms.FIELDS, "fields": [asdict(field) for field in companion.FIELDS], "fans": fans.names(con, creator_id)}

    @application.get(base, include_in_schema=False)
    def get_companion(request: Request, slug: str | None = None):
        _, collection = page_editor(request, slug)
        with db.connection() as con:
            return described(con, collection["id"], pages.load(con, collection))

    @application.put(base, include_in_schema=False)
    def put_companion(payload: PersonaRequest, request: Request, slug: str | None = None):
        session, collection = page_editor(request, slug, write=True)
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
        session, collection = page_editor(request, slug, write=True)
        with db.transaction() as con:
            missing = "" if payload.stage == "off" else site.missing_for_fans(con, collection) if payload.stage == "public" else ready.missing(con, collection["id"], model.name)
            if missing:
                raise HTTPException(409, f"还不能打开，请先设置：{missing}。")
            companion.switch(con, collection["id"], payload.stage)   # off is always allowed, also when nothing is saved
            audit(con, "companion_stage", f"{collection['id']} {payload.stage} by {session['username']}")
            return described(con, collection["id"], pages.load(con, collection))

    @application.put(base + "/tuning", include_in_schema=False)
    def tune(payload: TuningRequest, request: Request, slug: str | None = None):
        session, collection = page_editor(request, slug, write=True)
        with db.transaction() as con:
            if not companion.tune(con, collection["id"], payload.model_dump()):
                raise HTTPException(409, "请先保存人设。")
            audit(con, "companion_tuned", f"{collection['id']} {payload.model_dump_json()} by {session['username']}")
            return described(con, collection["id"], pages.load(con, collection))

    @application.get(base + "/terms", include_in_schema=False)
    def get_terms(request: Request):
        current_admin(request)
        with db.connection() as con:
            return chat_terms.draft(con)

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

    @application.post(base + "/terms/find", include_in_schema=False)
    def find_phrase(payload: PhraseRequest, request: Request):
        current_admin(request, write=True)
        with db.connection() as con:
            return {"places": wording.find(con, app_mode, catalog, payload.q)}

    @application.put(base + "/look", include_in_schema=False)
    def restyle(payload: looks.Look, request: Request, slug: str | None = None):
        session, collection = page_editor(request, slug, write=True)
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
        session, collection = page_editor(request, slug, write=True)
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
        return {"chooser": choosers.load(con), "uploaders": site.roster(con)}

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
            await model.answer([{"role": "user", "content": "你好"}], kind="test")
        except ModelError as error:
            raise HTTPException(502, str(error)) from None
        return {"ok": True}

    @application.post(base + "/fans", include_in_schema=False)
    def add_fan(payload: FanRequest, request: Request, slug: str | None = None):
        _, collection = page_editor(request, slug, write=True)
        with db.transaction() as con:
            try:
                return shared.fan_state(con, fans.add(con, collection["id"], payload.name), {})
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            except LookupError as error:
                raise HTTPException(409, str(error)) from None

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

    @application.put(base + "/fans/{fan_id}/summary", include_in_schema=False)
    def correct_summary(fan_id: str, payload: CorrectionRequest, request: Request):
        current_admin(request, write=True)
        with db.transaction() as con:
            text = " ".join(payload.text.split())
            if memory.clean_summary(text, shared.page_of(con, shared.fan_for(con, fan_id, {}))) != text:
                raise HTTPException(422, REFUSED)
            fans.correct_summary(con, fan_id, text)
            return shared.fan_state(con, fan_id, {})

    @application.put(base + "/memories/{memory_id}", include_in_schema=False)
    def correct_memory(memory_id: int, payload: CorrectionRequest, request: Request):
        current_admin(request, write=True)
        with db.transaction() as con:
            found, text = shared.memory_for(con, memory_id, {}), " ".join(payload.text.split())
            if not 0 < len(text) <= memory.LONGEST:
                raise HTTPException(422, f"一条记忆需要 1 到 {memory.LONGEST} 个字。")
            if not rules.may_remember(text, shared.page_of(con, shared.fan_for(con, found["fan_id"], {}))):
                raise HTTPException(422, REFUSED)
            fans.correct_memory(con, memory_id, text)
            return shared.fan_state(con, found["fan_id"], {})

    @application.delete(base + "/fans/{fan_id}", include_in_schema=False)
    def erase_fan(fan_id: str, request: Request):
        session = current_admin(request, write=True)
        with db.transaction() as con:
            fan = shared.fan_for(con, fan_id, {})
            fans.erase(con, fan_id)
            audit(con, "companion_fan_erased", f"{fan['creator_id']} by {session['username']}")
        return {"ok": True}

    @application.get(base + "/ratings", include_in_schema=False)
    def list_ratings(request: Request, slug: str | None = None):
        _, collection = page_editor(request, slug)
        with db.connection() as con:
            return {"ratings": ratings.listing(con, collection["id"]), "from_fans": ratings.from_fans(con, collection["id"])}

    @application.delete(base + "/ratings/{rating_id}", include_in_schema=False)
    def delete_rating(rating_id: int, request: Request):
        current_admin(request, write=True)
        with db.transaction() as con:
            if not ratings.delete(con, rating_id):
                raise HTTPException(404, "未找到这条评分。")
        return {"ok": True}

    # ---- customer service, by order number: there is no login, and nothing anyone said is shown ----
    def buyer(con, reference):
        order = pack_orders.by_reference(con, reference, app_mode)
        fan = order and order["fan_id"] and fans.get(con, order["fan_id"])
        if not fan or not fan["visitor"]:
            raise HTTPException(404, "找不到这笔订单的粉丝，可能已经删除，或者是后台测试。")
        return order, fan["visitor"]

    @application.post(base + "/orders/{reference}/move", include_in_schema=False)
    def move_buyer(reference: str, request: Request):
        """A link, good for one phone and three days, that opens this buyer's chats there."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            order, visitor = buyer(con, reference)
            code = visitors.offer_link(con, visitor)
            audit(con, "companion_link", f"{reference} by {session['username']}")
        return {"url": f"{app_url}/c/{catalog.get(order['creator_id'])['slug']}/chat#move={code}", "days": visitors.LINK_SECONDS // 86400}

    @application.post(base + "/orders/{reference}/adult", include_in_schema=False)
    def confirm_adult(reference: str, request: Request):
        """They said they are under 18, and customer service found out that it was a mistake."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            _, visitor = buyer(con, reference)
            visitors.set_underage(con, visitor, 0)
            audit(con, "companion_adult_confirmed", f"{reference} by {session['username']}")
        return {"ok": True}

    @application.delete(base + "/orders/{reference}/person", include_in_schema=False)
    def erase_buyer(reference: str, request: Request):
        session = current_admin(request, write=True)
        with db.transaction() as con:
            _, visitor = buyer(con, reference)
            visitors.erase(con, visitor)
            audit(con, "companion_visitor_erased", f"{reference} by {session['username']}")
        return {"ok": True}
