"""Routes of the chat with a person, for both sides.

A fan names the uploader, never a conversation, so there is no number to guess: it is always the conversation of whoever is
logged in. An uploader account names a conversation, and only those of the pages it looks after exist for it.
"""
from typing import Annotated

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from . import account_words, accounts, creators, direct_access as access, direct_cases as cases, direct_messages as messages, direct_people as people, direct_refusals as refusals, direct_rules as rules, direct_settings as chat, direct_terms as terms, nicknames, page as pages, social_words, subscriptions
from .access import now
from .meter import Meter
from .social_uploaders import days_left

BASE = "/api/direct"
EARLIER = 6              # messages that tell what a short answer is about
QUESTIONS = (120, 60)   # one person, in so many seconds: an open window asks 20 times a minute


class MessageForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: str = Field(pattern=r"^[0-9a-f]{32}$")   # chosen by the phone, the same one for every try
    text: str = Field(max_length=10000)                 # the real limit is the portal's, said in words


class AgreeForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(max_length=64)


class ReportForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: int = Field(ge=1, lt=2**63)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


class ReadForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to: int = Field(ge=1, lt=2**63)


def talks(con, mode, user_id) -> dict:
    """{uploader: {last, unread}}: the conversations this fan can open now. The list and the red number both come from
    here, so the number is always the sum of the rows."""
    found = messages.talks_of(con, user_id) if user_id else {}
    return {c["id"]: found[c["id"]] for c in creators.public(con, mode) if c["id"] in found and access.may_chat(con, mode, user_id, c["id"])} if found else {}


def waiting(con, user_id) -> int | None:
    """How many fans wait in this account's inbox; None when it has none."""
    pages = access.answers_for(con, user_id)
    return messages.waiting(con, pages) if pages else None


class Refused(Exception):
    """Not sent. ``help``: and yet they may be in danger. ``why``: what was wrong with the words (app/direct_rules.py)."""
    def __init__(self, status, detail, help=False, why=None):
        self.status, self.detail, self.help, self.why = status, detail, help, why


def register(application, *, settings, db, catalog, check_csrf):
    questions = Meter(*QUESTIONS)

    def user_of(request) -> str:
        if not request.state.user:
            raise HTTPException(401, "请先登录。")
        return request.state.user

    def asking(request):
        """Every read: counted in memory, because asking must never wait for the database's one writer."""
        if not questions.allows(user_of(request)):
            raise HTTPException(429, "操作有点频繁，请稍后再试。")

    def said(con, conversation_id, side, before, after) -> dict:
        """After a bookmark: only what is new. Otherwise the latest messages, or those before one."""
        found = messages.read(con, conversation_id, side, before) if after is None else messages.news(con, conversation_id, side, after)
        return {**found, "revision": messages.revision(con, conversation_id), **({"read_to": messages.read_to(con, conversation_id, side)} if after is None else {})}

    def card(creator) -> dict:
        return {key: creator[key] for key in ("name", "slug", "avatar")}

    @application.exception_handler(Refused)
    async def refused(request: Request, error: Refused):
        return JSONResponse({"detail": error.detail, **({"help": True} if error.help else {})}, status_code=error.status)

    def write(con, conversation_id, side, payload, request, page=None, help=False) -> dict:
        if not messages.saved_before(con, conversation_id, request.state.user, payload.client_id) and not help:
            why = rules.refusal(payload.text, chat.banned(con), page)
            if why:
                raise Refused(422, social_words.load(con)[why], why=why)
        try:
            return messages.write(con, conversation_id, side, request.state.user, payload.client_id, payload.text, chat.limits(con), whatever_was_sent=help)
        except messages.TooMany as error:
            raise Refused(429, str(error), help) from None
        except ValueError as error:
            raise Refused(422, str(error), help) from None

    def counted_refusal(error, request, side, creator_id):
        """After the transaction that the refusal undid. Too many or too long is no attempt to do what is not allowed."""
        if error.why:
            with db.transaction() as con:
                refusals.note(con, request.state.user, side, creator_id, error.why)

    # ---- the fan's side -----------------------------------------------------------------------
    def fan_of(con, request, slug) -> dict:
        """The uploader, when whoever asks may chat with her."""
        user_id = user_of(request)
        her = creators.at(con, settings.app_mode, slug)
        if not her:
            raise HTTPException(404, "未找到这位UP主。")
        stands = access.standing(con, settings.app_mode, user_id, her["id"])
        if stands == access.NONE:
            raise HTTPException(403, "现在还不能和她聊天。")
        return {**her, "stands": stands}

    def ready(her):
        """For what an open window does. 428: the window has to be opened again, which shows what comes first."""
        if her["stands"] in access.FIRST:
            raise HTTPException(428, "请重新打开聊天。")

    @application.post(BASE + "/agree", include_in_schema=False)
    def agree(payload: AgreeForm, request: Request):
        """To the words as they stand now, and to no others."""
        check_csrf(request)
        user_id = user_of(request)
        with db.transaction() as con:
            current = terms.load(con)
            if payload.version != terms.fingerprint(current):
                raise HTTPException(409, "协议刚刚更新了，请重新阅读。")
            terms.keep(con, current)
            people.agree(con, user_id, payload.version)
            return {}

    @application.get(BASE + "/to/{slug}", include_in_schema=False)
    def window(slug: str, request: Request, before: int | None = Query(default=None, ge=1), after: int | None = Query(default=None, ge=0)):
        """Everything the window shows; with ``after``, which an open window asks every few seconds, only what is new."""
        asking(request)
        with db.connection() as con:
            her, me = fan_of(con, request, slug), accounts.get(con, request.state.user)
            if after is not None:
                ready(her)
                return said(con, messages.of_fan(con, me["id"], her["id"]), "fan", before, after)
            shown = {"other": card(her), "me": {"username": me["username"], "nickname": nicknames.shown(me)}, "longest": chat.limits(con).longest}
            if her["stands"] == access.MINOR:
                return {**shown, "closed": True}
            if her["stands"] == access.OFFER:
                return {**shown, "offer": True}
            if her["stands"] == access.NOTICE:
                return {**shown, "notice": terms.shown(terms.load(con))}
            return {**shown, **said(con, messages.of_fan(con, me["id"], her["id"]), "fan", before, after),
                    **{access.MUTED: {"muted": people.muted(con, me["id"])}, access.ENDED: {"ended": True, "renew": access.for_sale(con, me["id"], her["id"])}, access.OFF: {"off": True}, access.PHONE: {"phone": account_words.for_phone(con)}}.get(her["stands"], {})}

    @application.post(BASE + "/to/{slug}", include_in_schema=False)
    def write_to_her(slug: str, payload: MessageForm, request: Request):
        """Sending. The answer is the message as it was saved, also when it had been saved before."""
        check_csrf(request)
        found = None
        try:
            with db.transaction() as con:
                her = fan_of(con, request, slug)
                ready(her)
                user_id, conversation_id = request.state.user, messages.begin(con, request.state.user, her["id"])
                found = rules.guard(payload.text, messages.latest(con, conversation_id, EARLIER))
                help = found == rules.CRISIS
                if her["stands"] != access.OPEN:
                    why = {access.MUTED: "refused_muted", access.ENDED: "refused_ended", access.OFF: "refused_off"}.get(her["stands"])
                    raise Refused(403, account_words.say(con, "phone_chat_write") if her["stands"] == access.PHONE else social_words.load(con)[why].replace("{原因}", people.muted(con, user_id) or ""), help)
                sent = write(con, conversation_id, "fan", payload, request, help=help)
                if found:   # delivered, and someone has to look
                    cases.open_for(con, cases.CRISIS if help else cases.MINOR, sent["id"])
                if found == rules.MINOR:
                    people.set_minor(con, user_id, True)
                return {**sent, **({"help": True} if help else {"closed": True} if found else {})}
        except Refused as error:
            counted_refusal(error, request, "fan", her["id"])
            if found != rules.MINOR:
                raise
            with db.transaction() as con:   # a new one: the refusal undid the first. Not delivered, but what they said counts
                people.set_minor(con, request.state.user, True)
            return {"closed": True}

    def counted(con, user_id) -> dict:
        mine, slugs = talks(con, settings.app_mode, user_id), {c["id"]: c["slug"] for c in creators.names(con)}
        return {"unread": sum(t["unread"] for t in mine.values()), "by": {slugs[key]: t for key, t in mine.items()}}

    def seen(request, find, side, to):
        """``find(con)``: the conversation, when they may. Writes only when something is new to them."""
        check_csrf(request)
        with db.connection() as con:
            conversation_id = find(con)
            to = messages.reach(con, conversation_id, to)
            old = messages.read_to(con, conversation_id, side) >= to
        if not old:
            with db.transaction() as con:
                messages.mark_read(con, conversation_id, side, to)

    def report(request, find, side, payload):
        """What the other side wrote, and only in one's own conversation."""
        check_csrf(request)
        with db.transaction() as con:
            conversation_id = find(con)
            if not messages.holds(con, conversation_id, payload.message_id, "uploader" if side == "fan" else "fan"):
                raise HTTPException(404, "没有找到这条消息。")
            cases.open_for(con, cases.REPORT, payload.message_id, side, request.state.user, payload.reason)
            return {}

    @application.post(BASE + "/to/{slug}/report", include_in_schema=False)
    def report_by_fan(slug: str, payload: ReportForm, request: Request):
        return report(request, lambda con: messages.of_fan(con, user_of(request), fan_of(con, request, slug)["id"]), "fan", payload)

    @application.post(BASE + "/to/{slug}/read", include_in_schema=False)
    def read_by_fan(slug: str, payload: ReadForm, request: Request):
        """The fan saw everything up to this message. The answer is the red number as it is now."""
        seen(request, lambda con: messages.of_fan(con, user_of(request), fan_of(con, request, slug)["id"]), "fan", payload.to)
        with db.connection() as con:
            return counted(con, request.state.user)

    @application.get(BASE + "/unread", include_in_schema=False)
    def unread(request: Request):
        asking(request)
        with db.connection() as con:
            return counted(con, request.state.user)

    # ---- the uploader's side ------------------------------------------------------------------
    def hers(con) -> dict:
        return {c["id"]: c for c in creators.names(con)}

    def fan(con, user_id) -> dict:
        """What she may know of a fan: never the user name, which is half of the login."""
        return {"nickname": nicknames.shown(accounts.get(con, user_id))}

    def desk_of(con, request, conversation_id) -> dict:
        found = messages.pair(con, conversation_id, access.answers_for(con, user_of(request)))
        if not found:
            raise HTTPException(404, "没有找到这个对话。")
        return found

    @application.get(BASE + "/inbox", include_in_schema=False)
    def inbox(request: Request, offset: int = Query(default=0, ge=0)):
        asking(request)
        with db.connection() as con:
            pages = access.answers_for(con, user_of(request))
            if not pages:
                raise HTTPException(403, "只有UP主账号有收件箱。")
            found, known = messages.inbox(con, pages, offset), hers(con)
            return {**found, "now": now(), "waiting": messages.waiting(con, pages), "conversations": [
                {"id": c["id"], "her": card(known[c["creator_id"]]), "fan": fan(con, c["user_id"]), "last": c["text"], "mine": c["side"] == "uploader", "unread": c["unread"], "urgent": bool(c["urgent"]), "at": c["created_at"], "waiting_since": c["waiting_since"]}
                for c in found["conversations"]]}

    @application.get(BASE + "/{conversation_id}/messages", include_in_schema=False)
    def desk(conversation_id: str, request: Request, before: int | None = Query(default=None, ge=1), after: int | None = Query(default=None, ge=0)):
        """The same window with the sides swapped, and how long the fan's subscription still lasts."""
        asking(request)
        with db.connection() as con:
            pair = desk_of(con, request, conversation_id)
            found = said(con, conversation_id, "uploader", before, after)
            if after is not None:
                return found
            closed = {"closed": True} if people.is_minor(con, pair["user_id"]) else {}
            running = [s for s in subscriptions.active(con, settings.app_mode, pair["user_id"], pair["creator_id"]) if subscriptions.PERSON in s["features"]]
            return {"me": card(hers(con)[pair["creator_id"]]), "other": {**fan(con, pair["user_id"]), "days_left": max(map(days_left, running), default=None)},
                    "longest": chat.limits(con).longest, **found, **closed}

    @application.post(BASE + "/{conversation_id}/messages", include_in_schema=False)
    def answer(conversation_id: str, payload: MessageForm, request: Request):
        check_csrf(request)
        try:
            with db.transaction() as con:
                pair = desk_of(con, request, conversation_id)
                if people.is_minor(con, pair["user_id"]):
                    raise Refused(403, social_words.load(con)["refused_minor"])
                return write(con, conversation_id, "uploader", payload, request, page=pages.load(con, catalog.get(pair["creator_id"])))
        except Refused as error:
            counted_refusal(error, request, "uploader", pair["creator_id"])
            raise

    @application.post(BASE + "/{conversation_id}/read", include_in_schema=False)
    def read_by_uploader(conversation_id: str, payload: ReadForm, request: Request):
        """For everyone who answers on this page: what one of them saw, the others need not look for."""
        seen(request, lambda con: on_desk(con, request, conversation_id), "uploader", payload.to)
        return {}

    def on_desk(con, request, conversation_id) -> str:
        desk_of(con, request, conversation_id)
        return conversation_id

    @application.post(BASE + "/{conversation_id}/report", include_in_schema=False)
    def report_by_uploader(conversation_id: str, payload: ReportForm, request: Request):
        return report(request, lambda con: on_desk(con, request, conversation_id), "uploader", payload)
