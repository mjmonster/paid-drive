"""Public routes for the phone number of an account, beside those in app/account_web.py."""
from typing import Literal

from fastapi import BackgroundTasks, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import account_words as wording, accounts, phone_codes as codes, phones as numbers, user_stats
from .access import audit
from .auth import hash_password

BASE = "/api/account/phone"


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CodeForm(Form):
    phone: str = Field(max_length=30)
    purpose: Literal[codes.PURPOSES]
    work: str = Field(max_length=200)


class PhoneForm(Form):
    phone: str = Field(max_length=30)
    code: str = Field(max_length=10)


class ForgottenForm(PhoneForm):
    new: str = Field(max_length=256)


def register(application, *, settings, db, phones, limit, check_csrf, address, user_of, described, enter, valid):
    """Returns ``offered(con, request)``: whether this browser sees anything of it, and ``proof(request, payload)``: the
    number someone registers with."""

    def offered(con, request) -> bool:
        return numbers.offered(con, request.state.user, request.cookies.get(numbers.COOKIE, ""))

    def note(con, request, step):
        user_stats.step(con, settings.app_mode, request.state.sid, step)

    def here(request):
        with db.connection() as con:
            if not offered(con, request):
                raise codes.Refused("phone_off", 403)

    @application.exception_handler(codes.Refused)
    async def refused(request: Request, error: codes.Refused):
        with db.connection() as con:
            return JSONResponse({"detail": wording.say(con, error.word, **error.blanks)}, status_code=error.status)

    @application.get(BASE + "/work", include_in_schema=False)
    def work(request: Request):
        here(request)
        return {"challenge": phones.work.challenge()}

    @application.post(BASE + "/code", include_in_schema=False)
    def send_code(payload: CodeForm, request: Request, later: BackgroundTasks):
        """The same answer whether or not the number has an account."""
        check_csrf(request)
        here(request)
        limit("phone-code:" + address(request), 30, 3600)   # many phones share an address
        phones.ask(payload.phone, payload.purpose, payload.work, later.add_task)
        with db.transaction() as con:
            note(con, request, "phone_sent" if payload.purpose == "register" else "phone_forgot")
        return {"wait": codes.BETWEEN}

    @application.put(BASE, include_in_schema=False)
    def add(payload: PhoneForm, request: Request):
        check_csrf(request)
        here(request)
        user_id = user_of(request)
        proven = phones.prove(payload.phone, "register", payload.code)
        with db.transaction() as con:
            phones.claim(con, proven, user_id)
            audit(con, "phone_added", user_id)
            note(con, request, "phone_done")
            return described(con, request)

    @application.post(BASE + "/reset", include_in_schema=False)
    def reset(payload: ForgottenForm, request: Request, response: Response):
        """A new password for who forgot it. Logs in at once and signs out every other phone."""
        check_csrf(request)
        here(request)
        limit("account-login-ip:" + address(request), 100, 900)   # one count with the login
        valid(accounts.check_password, payload.new)
        proven = phones.prove(payload.phone, "reset", payload.code)
        secret = hash_password(payload.new)
        with db.transaction() as con:
            user = accounts.get(con, phones.owner(con, proven))
            enter(con, request, response, user, "", secret)
            audit(con, "account_password_reset_by_phone", user["id"])
            note(con, request, "phone_reset")
            return described(con, request)

    def proof(request, payload):
        here(request)
        return phones.prove(payload.phone, "register", payload.code)

    return offered, proof
