"""Routes of the chat with a person, for fans. A fan names the uploader, never a conversation, so there is no number to guess:
the conversation is always the one of whoever is logged in."""
from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from . import accounts, creators, direct_access as access, direct_messages as messages, direct_settings as chat, nicknames

BASE = "/api/direct"


class MessageForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: str = Field(pattern=r"^[0-9a-f]{32}$")   # chosen by the phone, the same one for every try
    text: str = Field(max_length=10000)                 # the real limit is the portal's, said in words


def register(application, *, settings, db, check_csrf):
    def fan_of(con, request, slug) -> dict:
        """The uploader, when whoever asks may chat with her."""
        if not request.state.user:
            raise HTTPException(401, "请先登录。")
        her = next((c for c in creators.public(con, settings.app_mode) if c["slug"] == slug), None)
        if not her:
            raise HTTPException(404, "未找到这位UP主。")
        if not access.may_chat(con, request.state.user, her["id"]):
            raise HTTPException(403, "现在还不能和她聊天。")
        return her

    @application.get(BASE + "/to/{slug}", include_in_schema=False)
    def window(slug: str, request: Request, before: int | None = Query(default=None, ge=1)):
        """Everything the window shows: her, the one who looks, and the latest messages or those before one. Only reads."""
        with db.connection() as con:
            her, me = fan_of(con, request, slug), accounts.get(con, request.state.user)
            return {"her": {key: her[key] for key in ("name", "slug", "avatar")}, "me": {"username": me["username"], "nickname": nicknames.shown(me)},
                    "longest": chat.limits(con).longest, **messages.read(con, messages.of_fan(con, me["id"], her["id"]), "fan", before)}

    @application.post(BASE + "/to/{slug}", include_in_schema=False)
    def write(slug: str, payload: MessageForm, request: Request):
        """Sending. The answer is the message as it was saved, also when it had been saved before."""
        check_csrf(request)
        with db.transaction() as con:
            her = fan_of(con, request, slug)
            try:
                return messages.write_as_fan(con, request.state.user, her["id"], payload.client_id, payload.text, chat.limits(con))
            except messages.TooMany as error:
                raise HTTPException(429, str(error)) from None
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
