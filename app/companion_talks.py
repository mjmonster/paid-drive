"""「AI 分身」: the conversation itself, from choosing an uploader to paying and talking.

The same routes serve the admin's phone preview and the public page, so what is tested is what a fan gets. What differs
is who is asking, and that is a ``Desk`` (Strategy): app/companion_admin.py has the admin's, app/companion_public.py the
fans'. A route never decides by itself whose chat may be opened.
"""
from dataclasses import dataclass
import logging
from types import SimpleNamespace
from typing import Annotated, Any, Callable, Literal

from fastapi import BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from . import chat_terms, creators, companion, companion_chat as chat, companion_chooser as choosers, companion_fans as fans, companion_intro as intros, companion_look as looks, companion_memory as memory, companion_ratings as ratings, companion_ready as ready, companion_rules as rules, companion_stats as stats, companion_visitors as visitors, order_clients, pack_orders, page as pages, subscriptions
from .access import normalize_email
from .chat_model import ModelError

RESTING = "AI 分身在休息，晚点再来吧。"
MISSED = "她刚才没接上话，请再发一次。这条不算次数。"
log = logging.getLogger("paiddrive.companion")


class OrderRequest(BaseModel):
    """The pack, or the unlocking, as the buyer saw it: refused if it is no longer on offer at that price."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["pack", "unlock"] = "pack"
    replies: int = Field(strict=True, ge=1)
    price_cents: int = Field(strict=True, ge=0)
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    email: str | None = Field(None, max_length=254)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=chat.MAX_MESSAGE)]


class EventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal[stats.REPORTED]


class GreetingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool


class RatingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vote: Literal["up", "down"]


@dataclass(frozen=True)
class Site:
    """What the chat needs from the rest of the site."""
    db: Any
    catalog: Any
    model: Any
    app_mode: str
    gateway: Any
    settle_if_paid: Callable
    limit: Callable
    support_qr: bool          # the site has a customer-service QR code of its own

    def support(self, page, media="") -> dict:
        """Where a buyer is sent with an order number, so never empty: her own words, else the site's."""
        own = page.get("support") or {}     # pages saved before this window existed have none
        qr = own.get("qr")
        return {"title": own.get("title") or "联系客服", "text": own.get("text") or pages.SUPPORT_TEXT,
                "qr": f"{media}/{qr}?size=display" if qr else "/support-qr" if self.support_qr else None}

    def missing_for_fans(self, con, collection) -> str:
        """What still keeps an uploader from being opened to fans; empty when nothing does."""
        gaps = [ready.missing(con, collection["id"], self.model.name)]
        if not self.support(pages.load(con, collection))["qr"]:
            gaps.append("客服二维码")
        if not creators.visible(collection["status"], self.app_mode):
            gaps.append("公开主页")
        return "、".join(filter(None, gaps))

    def open_to_fans(self, con, collection) -> bool:
        return creators.chat_on(con, collection["id"]) and companion.stage(con, collection["id"]) == "public" and not self.missing_for_fans(con, collection)

    def roster(self, con) -> list:
        """The choosing page's uploaders, each with whether fans can reach her now."""
        return [{**row, "live": self.open_to_fans(con, self.catalog.get(row["id"]))} for row in choosers.roster(con, self.app_mode, self.model.name, self.catalog)]


class Desk:
    """Who is asking, and what is theirs."""
    media = ""                                    # where this side's pictures are
    for_fans = False

    def caller(self, request: Request, write=False) -> dict:
        """The person behind the request, or an error. A write also needs the page's own token."""
        raise NotImplementedError

    def arrive(self, request: Request, response: Response) -> dict:
        """Like ``caller``, for the first request of a page: it may be someone new."""
        return self.caller(request, write=True)

    def spend(self, request: Request, caller, what):
        """Raise when this caller asks too often for something that costs."""
        raise NotImplementedError

    def owns(self, fan, caller) -> bool:
        raise NotImplementedError

    def known(self, con, creator_id, caller) -> dict | None:
        """The fan this caller is to that uploader, if they have met."""
        raise NotImplementedError

    def meet(self, con, creator_id, caller) -> str:
        raise NotImplementedError

    def account(self, caller) -> str | None:
        """The account that may have a subscription."""
        return None

    def closed(self, con, collection) -> str | None:
        """Why this side cannot open her now."""
        raise NotImplementedError

    def shut(self, con, collection) -> bool:
        """Whether the admin closed her: ends what is going on too. Less than ``closed``: someone who paid keeps
        talking when only a pack or a text is missing."""
        raise NotImplementedError

    def agreed(self, con, caller) -> bool | None:
        """Whether today's terms were accepted; None where the page keeps that itself."""
        return None

    def underage(self, con, fan):
        """They said they are under 18."""

    def extras(self, con, collection, page) -> dict:
        """More for the first answer of the page."""
        return {}


def serve(application, base, desk: Desk, site: Site, collection_for):
    db, catalog, model, app_mode, gateway = site.db, site.catalog, site.model, site.app_mode, site.gateway

    def fan_for(con, fan_id, caller):
        fan = fans.get(con, fan_id)
        if not fan or not desk.owns(fan, caller):
            raise HTTPException(404, "未找到这位粉丝，可能已经被清除。")
        return fan

    def shown_order(order):
        """What the page needs of an order; the signed cashier address only while there is something to pay."""
        if not order:
            return None
        pending = order["status"] == "pending"
        return {**{key: order[key] for key in ("id", "kind", "reference", "status", "replies", "amount_cents")},
                "pay_url": gateway.pay_url(order["reference"], order["amount_cents"], "解锁 AI 聊天" if order["kind"] == "unlock" else f"聊天回复 {order['replies']} 条", "/payment/done") if pending and app_mode == "live" else None}

    def fan_state(con, fan_id, caller):
        fan = fan_for(con, fan_id, caller)
        tuning, held = companion.tuning(con, fan["creator_id"]), chat.pass_of(con, app_mode, fan)
        return {"fan": {key: fan[key] for key in ("id", "name", "underage", "greetings")},
                "left": chat.left(fan, tuning, held), "unlocked": bool(fan["unlocked"]) or held.subscribed, "today": {"limit": held.limit, "left": held.left} if held.subscribed else None, "unlock": companion.unlocking(tuning), "trial_rounds": tuning["trial_rounds"], "paid": fan["paid_left"], "packs": tuning["packs"], "summary": fan["summary"],
                "order": shown_order(pack_orders.waiting(con, fan_id, app_mode)), "simulated": app_mode != "live", "agreed": desk.agreed(con, caller),
                "messages": fans.messages(con, fan_id), "memories": fans.memories(con, fan_id)}

    def by_subscription(con, collection, caller) -> dict | None:
        """The plans that open her chat, with her page's words for them. None while the chat is sold by itself."""
        found = subscriptions.offered(con, app_mode, desk.account(caller), collection["id"]) if desk.for_fans else {"plans": []}
        plans = [plan for plan in found["plans"] if "companion" in plan["features"]]
        return {**pages.load(con, collection)["subscribe"], "plans": plans, "mine": found["mine"]} if plans else None

    def page_of(con, fan):
        return pages.load(con, catalog.get(fan["creator_id"]))

    def memory_for(con, memory_id, caller):
        found = fans.memory(con, memory_id)
        if not found or not desk.owns(fans.get(con, found["fan_id"]), caller):
            raise HTTPException(404, "未找到这条记忆。")
        return found

    def check_open(con, fan):
        """The uploader's switch, asked on every message and purchase: off closes a page that is already open too.
        The admin's own pretend fans are for working on her, so they go on."""
        if fan["on_trial"] and desk.shut(con, catalog.get(fan["creator_id"])):
            raise HTTPException(409, "AI 分身已关闭。之前的聊天和没用完的回复都会保留。")

    def check_agreed(con, caller):
        if desk.agreed(con, caller) is False:
            raise HTTPException(409, "请先阅读并同意 18+ 提示和协议。请刷新页面。")

    async def talk(request, fan_id, step, said=""):
        """Run one step of a conversation that costs money and may fail."""
        caller = desk.caller(request, write=True)
        with db.connection() as con:
            fan = fan_for(con, fan_id, caller)
            if not rules.CRISIS.search(said):   # someone in danger is answered whatever they accepted
                check_agreed(con, caller)
        if not model.name:
            raise HTTPException(503, RESTING if fan["on_trial"] else "还没有配置 AI 模型，请先填写「模型设置」。")
        with db.connection() as con:
            persona, version = companion.load(con, fan["creator_id"])
            page, tuning = page_of(con, fan), companion.tuning(con, fan["creator_id"])
        if not persona:
            raise HTTPException(409, "请先保存人设，再开始聊天。")
        with db.connection() as con:
            check_open(con, fan)
        desk.spend(request, caller, "talk")
        try:
            return await step(fan, chat.Speaker(persona, version, page, tuning, app_mode))
        except ModelError as error:
            # What is wrong with the key or the balance is the admin's business: in the log and in the test chat.
            log.warning("model failed: %s", error)
            raise HTTPException(502, MISSED if fan["on_trial"] else str(error)) from None
        except chat.Gone:
            raise HTTPException(409, "这段聊天刚刚被修改或清除，请重试。") from None

    @application.post(base + "/choose", include_in_schema=False)
    def choose(request: Request, slug: str | None = None):
        """Whom this visitor can talk to."""
        caller = desk.caller(request, write=True)
        collection = collection_for(slug)
        with db.connection() as con:
            shown = choosers.load(con)
            return {"chooser": {key: shown[key] for key in ("on", "title", "text")},
                    "cards": choosers.cards(con, site.roster(con), collection["id"], lambda creator_id: desk.known(con, creator_id, caller), desk.for_fans, lambda creator_id: subscriptions.chat_pass(con, app_mode, desk.account(caller), creator_id),
                                           lambda creator_id: (by_subscription(con, catalog.get(creator_id), caller) or {}).get("chat_button"))}

    @application.post(base + "/enter", include_in_schema=False)
    def enter(request: Request, response: Response, slug: str | None = None):
        """Everything the page shows about her, and where this visitor stands with her."""
        caller = desk.arrive(request, response)
        collection = collection_for(slug)
        with db.transaction() as con:
            closed = desk.closed(con, collection)
            if closed:
                raise HTTPException(409, closed)
            page = pages.load(con, collection)
            fan = desk.known(con, collection["id"], caller)
            return {"name": rules.name_of(page), "avatar": page["profile"].get("avatar"), "cover": page["cover"].get("image"),
                    "look": looks.load(con, collection["id"]), "gradients": looks.gradients(), "terms": chat_terms.load(con), "support": site.support(page, desk.media),
                    "slug": collection["slug"], "intro": intros.load(con, collection["id"], page), "terms_version": chat_terms.confirmed(con),
                    "subscribe": by_subscription(con, collection, caller), **desk.extras(con, collection, page), **fan_state(con, fan["id"] if fan else desk.meet(con, collection["id"], caller), caller)}

    @application.get(base + "/fans/{fan_id}", include_in_schema=False)
    def get_fan(fan_id: str, request: Request):
        caller = desk.caller(request)
        with db.connection() as con:
            return fan_state(con, fan_id, caller)

    @application.post(base + "/fans/{fan_id}/open", include_in_schema=False)
    async def open_chat(fan_id: str, request: Request):
        """Her opening message or a greeting, if one is due, then the conversation. Slow when the model writes it."""
        caller = desk.caller(request, write=True)
        with db.connection() as con:
            fan = fan_for(con, fan_id, caller)
            if not chat.may_enter(fan, companion.tuning(con, fan["creator_id"]), chat.pass_of(con, app_mode, fan), talked=bool(fans.messages(con, fan_id, 1))):
                raise HTTPException(409, "解锁以后才能和她聊天。")
        await talk(request, fan_id, lambda fan, speaker: chat.opened(db, model, speaker, fan))
        with db.connection() as con:
            return fan_state(con, fan_id, caller)

    @application.post(base + "/fans/{fan_id}/orders", include_in_schema=False)
    async def order(fan_id: str, payload: OrderRequest, request: Request):
        """Unlock her, or buy a pack. Live: a ZPay order, paid in Alipay; the replies come when ZPay confirms. Demo: paid at once, no money."""
        caller = desk.caller(request, write=True)
        desk.spend(request, caller, "order")
        email = normalize_email(payload.email)
        with db.transaction() as con:
            fan, pack = fan_for(con, fan_id, caller), payload.model_dump(exclude={"id", "email", "kind"})
            check_open(con, fan)
            check_agreed(con, caller)
            if not fan["on_trial"] or fan["underage"]:
                raise HTTPException(409, "这位粉丝不能购买回复。")
            tuning, unlocking = companion.tuning(con, fan["creator_id"]), payload.kind == "unlock"
            open_to_them = fan["unlocked"] or chat.pass_of(con, app_mode, fan).subscribed
            if unlocking and open_to_them and not pack_orders.get(con, payload.id):
                raise HTTPException(409, "已经解锁过了，请刷新页面。")
            if unlocking and by_subscription(con, catalog.get(fan["creator_id"]), caller) and not pack_orders.get(con, payload.id):
                raise HTTPException(409, "现在改为订阅了，请刷新页面。")
            if not unlocking and not open_to_them:
                raise HTTPException(409, "请先解锁，再购买回复。")
            if pack not in ([companion.unlocking(tuning)] if unlocking else tuning["packs"]):
                raise HTTPException(409, "价格已经更新，请刷新后再选。")
            if unlocking and not pack["price_cents"]:   # nothing to pay, so no order
                fans.unlock(con, fan_id)
                fans.add_replies(con, fan_id, pack["replies"])
                stats.record(con, app_mode, fan, "unlocked")
                return {**fan_state(con, fan_id, caller), "order": None}
            asked_before = pack_orders.waiting(con, fan_id, app_mode)
            order = pack_orders.place(con, app_mode, fan, payload.id, payload.kind, pack, email)
            order_clients.remember(con, app_mode, order["reference"], request)
        if app_mode != "live":
            pack_orders.settle(db, order["id"], "demo-" + order["id"])
        elif asked_before and asked_before["id"] == order["id"]:
            await site.settle_if_paid(order)   # it may have been paid before the news reached us
        return order_state(order["id"], fan_id, caller)

    def order_state(order_id, fan_id, caller):
        with db.connection() as con:
            return {**fan_state(con, fan_id, caller), "order": shown_order(pack_orders.get(con, order_id))}

    @application.post(base + "/orders/{order_id}/refresh", include_in_schema=False)
    async def refresh_pack_order(order_id: str, request: Request):
        caller = desk.caller(request, write=True)
        desk.spend(request, caller, "refresh")
        with db.connection() as con:
            order = pack_orders.get(con, order_id)
            if not order or not order["fan_id"]:
                raise HTTPException(404, "未找到这笔订单。")
            fan_for(con, order["fan_id"], caller)
        if order["status"] == "pending" and order["mode"] == "live":
            await site.settle_if_paid(order)
        return order_state(order_id, order["fan_id"], caller)

    def did(fan_id, caller, *kinds):
        with db.transaction() as con:
            fan = fan_for(con, fan_id, caller)
            for kind in kinds:
                stats.record(con, app_mode, fan, kind)

    @application.post(base + "/fans/{fan_id}/events", include_in_schema=False, status_code=204)
    def fan_event(fan_id: str, payload: EventRequest, request: Request):
        caller = desk.caller(request, write=True)
        desk.spend(request, caller, "event")
        did(fan_id, caller, payload.kind)
        return Response(status_code=204)

    @application.put(base + "/fans/{fan_id}/greetings", include_in_schema=False)
    def switch_greetings(fan_id: str, payload: GreetingsRequest, request: Request):
        caller = desk.caller(request, write=True)
        with db.transaction() as con:
            fan_for(con, fan_id, caller)
            fans.allow_greetings(con, fan_id, payload.on)
            return fan_state(con, fan_id, caller)

    @application.post(base + "/fans/{fan_id}/chat", include_in_schema=False)
    async def try_chat(fan_id: str, payload: ChatRequest, request: Request, later: BackgroundTasks):
        async def step(fan, speaker):
            result = await chat.answer(db, model, speaker, fan, payload.text)
            if result["guard"] == "minor":
                with db.transaction() as con:
                    desk.underage(con, fan)
            if not result["guard"]:
                later.add_task(memory.learn, db, model, speaker.page, fan_id, app_mode)
            with db.connection() as con:
                fan = fans.get(con, fan_id) or fan
                held = chat.pass_of(con, app_mode, fan)
            left, unlocked = chat.left(fan, speaker.tuning, held), fan["unlocked"] or held.subscribed
            if result["id"]:
                did(fan_id, desk.caller(request), "chatted", *([] if unlocked else ["tried"]), *(["ended"] if unlocked and left == 0 else []))
            return {**result, "left": left, "paid": fan["paid_left"], "today": {"limit": held.limit, "left": held.left} if held.subscribed else None}
        return await talk(request, fan_id, step, payload.text)

    @application.post(base + "/fans/{fan_id}/retry", include_in_schema=False)
    async def try_another(fan_id: str, request: Request):
        result = await talk(request, fan_id, lambda fan, speaker: chat.another(db, model, speaker, fan))
        if not result:
            raise HTTPException(409, "还没有可以更换的回复。")
        return result

    @application.delete(base + "/memories/{memory_id}", include_in_schema=False)
    def delete_memory(memory_id: int, request: Request):
        caller = desk.caller(request, write=True)
        with db.transaction() as con:
            found = memory_for(con, memory_id, caller)
            fans.delete_memory(con, memory_id)
            return fan_state(con, found["fan_id"], caller)

    @application.delete(base + "/fans/{fan_id}/messages", include_in_schema=False)
    def clear_messages(fan_id: str, request: Request):
        """Only the conversation: what was learnt from it stays."""
        caller = desk.caller(request, write=True)
        with db.transaction() as con:
            fan_for(con, fan_id, caller)
            fans.clear_messages(con, fan_id)
            return fan_state(con, fan_id, caller)

    @application.put(base + "/messages/{message_id}/rating", include_in_schema=False)
    def rate(message_id: int, payload: RatingRequest, request: Request):
        caller = desk.caller(request, write=True)
        with db.transaction() as con:
            fan_for(con, ratings.whose(con, message_id), caller)
            if not ratings.rate(con, message_id, payload.vote):
                raise HTTPException(404, "未找到这条回复。")
        return {"vote": payload.vote}

    return SimpleNamespace(fan_for=fan_for, fan_state=fan_state, page_of=page_of, memory_for=memory_for)
