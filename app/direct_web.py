"""Routes of the chat with a person, for both sides.

A fan names the uploader, never a conversation, so there is no number to guess: it is always the conversation of whoever is
logged in. An uploader account names a conversation, and only those of the pages it looks after exist for it.
"""
from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from . import accounts, creators, direct_access as access, direct_messages as messages, direct_settings as chat, nicknames, subscriptions
from .access import now
from .meter import Meter
from .social_uploaders import days_left

BASE = "/api/direct"
QUESTIONS = (120, 60)   # one person, in so many seconds: an open window asks 20 times a minute


class MessageForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: str = Field(pattern=r"^[0-9a-f]{32}$")   # chosen by the phone, the same one for every try
    text: str = Field(max_length=10000)                 # the real limit is the portal's, said in words


class ReadForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to: int = Field(ge=1, lt=2**63)


def talks(con, mode, user_id) -> dict:
    """{uploader: {last, unread}}: the conversations this fan can open now. The list and the red number both come from
    here, so the number is always the sum of the rows."""
    found = messages.talks_of(con, user_id) if user_id else {}
    return {c["id"]: found[c["id"]] for c in creators.public(con, mode) if c["id"] in found and access.may_chat(con, user_id, c["id"])} if found else {}


def waiting(con, user_id) -> int | None:
    """How many fans wait in this account's inbox; None when it has none."""
    pages = access.answers_for(con, user_id)
    return messages.waiting(con, pages) if pages else None


def register(application, *, settings, db, check_csrf):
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

    def write(con, conversation_id, side, payload, request) -> dict:
        try:
            return messages.write(con, conversation_id, side, request.state.user, payload.client_id, payload.text, chat.limits(con))
        except messages.TooMany as error:
            raise HTTPException(429, str(error)) from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    # ---- the fan's side -----------------------------------------------------------------------
    def fan_of(con, request, slug) -> dict:
        """The uploader, when whoever asks may chat with her."""
        user_id = user_of(request)
        her = next((c for c in creators.public(con, settings.app_mode) if c["slug"] == slug), None)
        if not her:
            raise HTTPException(404, "未找到这位UP主。")
        if not access.may_chat(con, user_id, her["id"]):
            raise HTTPException(403, "现在还不能和她聊天。")
        return her

    @application.get(BASE + "/to/{slug}", include_in_schema=False)
    def window(slug: str, request: Request, before: int | None = Query(default=None, ge=1), after: int | None = Query(default=None, ge=0)):
        """Everything the window shows; with ``after``, which an open window asks every few seconds, only what is new."""
        asking(request)
        with db.connection() as con:
            her = fan_of(con, request, slug)
            found = said(con, messages.of_fan(con, request.state.user, her["id"]), "fan", before, after)
            if after is not None:
                return found
            me = accounts.get(con, request.state.user)
            return {"other": card(her), "me": {"username": me["username"], "nickname": nicknames.shown(me)},
                    "longest": chat.limits(con).longest, **found}

    @application.post(BASE + "/to/{slug}", include_in_schema=False)
    def write_to_her(slug: str, payload: MessageForm, request: Request):
        """Sending. The answer is the message as it was saved, also when it had been saved before."""
        check_csrf(request)
        with db.transaction() as con:
            her = fan_of(con, request, slug)
            return write(con, messages.begin(con, request.state.user, her["id"]), "fan", payload, request)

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
                {"id": c["id"], "her": card(known[c["creator_id"]]), "fan": fan(con, c["user_id"]), "last": c["text"], "mine": c["side"] == "uploader", "unread": c["unread"], "at": c["created_at"], "waiting_since": c["waiting_since"]}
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
            running = subscriptions.active(con, settings.app_mode, pair["user_id"], pair["creator_id"])
            return {"me": card(hers(con)[pair["creator_id"]]), "other": {**fan(con, pair["user_id"]), "days_left": max(map(days_left, running), default=None)},
                    "longest": chat.limits(con).longest, **found}

    @application.post(BASE + "/{conversation_id}/messages", include_in_schema=False)
    def answer(conversation_id: str, payload: MessageForm, request: Request):
        check_csrf(request)
        with db.transaction() as con:
            desk_of(con, request, conversation_id)
            return write(con, conversation_id, "uploader", payload, request)

    @application.post(BASE + "/{conversation_id}/read", include_in_schema=False)
    def read_by_uploader(conversation_id: str, payload: ReadForm, request: Request):
        """For everyone who answers on this page: what one of them saw, the others need not look for."""
        def find(con):
            desk_of(con, request, conversation_id)
            return conversation_id
        seen(request, find, "uploader", payload.to)
        return {}
