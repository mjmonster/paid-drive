"""Routes of the chat with a person, for both sides.

A fan names the uploader, never a conversation, so there is no number to guess: it is always the conversation of whoever is
logged in. An uploader account names a conversation, and only those of the pages it looks after exist for it.
"""
from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from . import accounts, creators, direct_access as access, direct_messages as messages, direct_settings as chat, nicknames, subscriptions
from .access import now
from .social_uploaders import days_left

BASE = "/api/direct"


class MessageForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: str = Field(pattern=r"^[0-9a-f]{32}$")   # chosen by the phone, the same one for every try
    text: str = Field(max_length=10000)                 # the real limit is the portal's, said in words


def waiting(con, user_id) -> int | None:
    """How many fans wait in this account's inbox; None when it has none."""
    pages = access.answers_for(con, user_id)
    return messages.waiting(con, pages) if pages else None


def register(application, *, settings, db, check_csrf):
    def user_of(request) -> str:
        if not request.state.user:
            raise HTTPException(401, "请先登录。")
        return request.state.user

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
    def window(slug: str, request: Request, before: int | None = Query(default=None, ge=1)):
        """Everything the window shows: both people, and the latest messages or those before one. Only reads."""
        with db.connection() as con:
            her, me = fan_of(con, request, slug), accounts.get(con, request.state.user)
            return {"other": card(her), "me": {"username": me["username"], "nickname": nicknames.shown(me)},
                    "longest": chat.limits(con).longest, **messages.read(con, messages.of_fan(con, me["id"], her["id"]), "fan", before)}

    @application.post(BASE + "/to/{slug}", include_in_schema=False)
    def write_to_her(slug: str, payload: MessageForm, request: Request):
        """Sending. The answer is the message as it was saved, also when it had been saved before."""
        check_csrf(request)
        with db.transaction() as con:
            her = fan_of(con, request, slug)
            return write(con, messages.begin(con, request.state.user, her["id"]), "fan", payload, request)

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
        with db.connection() as con:
            pages = access.answers_for(con, user_of(request))
            if not pages:
                raise HTTPException(403, "只有UP主账号有收件箱。")
            found, known = messages.inbox(con, pages, offset), hers(con)
            return {**found, "now": now(), "waiting": messages.waiting(con, pages), "conversations": [
                {"id": c["id"], "her": card(known[c["creator_id"]]), "fan": fan(con, c["user_id"]), "last": c["text"], "mine": c["side"] == "uploader", "at": c["created_at"], "waiting_since": c["waiting_since"]}
                for c in found["conversations"]]}

    @application.get(BASE + "/{conversation_id}/messages", include_in_schema=False)
    def desk(conversation_id: str, request: Request, before: int | None = Query(default=None, ge=1)):
        """The same window with the sides swapped, and how long the fan's subscription still lasts."""
        with db.connection() as con:
            pair = desk_of(con, request, conversation_id)
            running = subscriptions.active(con, settings.app_mode, pair["user_id"], pair["creator_id"])
            return {"me": card(hers(con)[pair["creator_id"]]), "other": {**fan(con, pair["user_id"]), "days_left": max(map(days_left, running), default=None)},
                    "longest": chat.limits(con).longest, **messages.read(con, conversation_id, "uploader", before)}

    @application.post(BASE + "/{conversation_id}/messages", include_in_schema=False)
    def answer(conversation_id: str, payload: MessageForm, request: Request):
        check_csrf(request)
        with db.transaction() as con:
            desk_of(con, request, conversation_id)
            return write(con, conversation_id, "uploader", payload, request)
