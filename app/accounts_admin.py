"""Portal routes of the 「用户」 tab: accounts, uploader invitations, and the words and switch of the account pages."""
import json
import secrets

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import account_words as wording, accounts, chat_terms, creators, direct_settings, page as pages, phones as numbers, uploaders
from .access import audit
from .auth import hash_password
from .sms import masked

ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"   # none that look alike: customer service reads it out


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Switch(Form):
    on: bool


class Search(Form):
    q: str = Field(default="", max_length=254)
    offset: int = Field(default=0, ge=0)


class StageForm(Form):
    stage: str = Field(max_length=20)


class SmsForm(Form):
    secret_id: str = Field(default="", max_length=100)     # both empty: as saved
    secret_key: str = Field(default="", max_length=100)
    app_id: str = Field(max_length=20)
    sign_name: str = Field(max_length=20)
    template_id: str = Field(max_length=20)
    minutes: bool


class DailyForm(Form):
    a_day: int = Field(strict=True, ge=1, le=10000)


class Invitation(Form):
    creator_id: str = Field(max_length=100)


def register(application, *, base, settings, db, catalog, current_admin, phones):
    base += "/api/accounts"

    def phone_part(con) -> dict:
        key = numbers.test_key(con)
        return {"stage": numbers.stage(con), "a_day": numbers.a_day(con), "bound": numbers.count(con), "link": key and f"{settings.app_url}/account?phone_test={key}", "sms": phones.sender.described(con), "chat_open": direct_settings.stage(con) == "on",
                "sent": [{**one, "phone": masked(one["phone"])} for one in reversed(phones.sender.sent)]}

    def overview(con) -> dict:
        listed = [c for c in creators.listing(con, settings.app_mode) if c["status"] != "removed"]
        return {"open": wording.is_open(con), "words": wording.load(con), "fields": wording.FIELDS, **uploaders.listing(con),
                "phone": phone_part(con),
                "creators": [{"id": c["id"], "name": c["name"], "slug": c["slug"]} for c in listed],
                # Words that stop being true once there are accounts: in the AI chat, and on uploaders' pages.
                "outdated": chat_terms.behind(con), "agreement_missing": wording.missing(con, numbers.stage(con) != "off"),
                "promises": [c["name"] for c in listed if "无需注册" in json.dumps(pages.load(con, catalog.get(c["id"])), ensure_ascii=False)]}

    def change(request, event, reference, work):
        """One change in one transaction, with who made it. ``work`` answers False when there was nothing to change."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            try:
                if work(con) is False:
                    raise HTTPException(404, "没有找到，可能已经变了，请刷新。")
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            audit(con, event, f"{reference} by {session['username']}")
            return overview(con)

    @application.get(base, include_in_schema=False)
    def get_accounts(request: Request):
        current_admin(request)
        with db.connection() as con:
            return overview(con)

    @application.put(base + "/open", include_in_schema=False)
    def switch_registration(payload: Switch, request: Request):
        return change(request, "account_registration", "on" if payload.on else "off", lambda con: wording.switch(con, payload.on))

    @application.put(base + "/phone/stage", include_in_schema=False)
    def switch_phones(payload: StageForm, request: Request):
        return change(request, "phone_stage", payload.stage, lambda con: numbers.switch(con, payload.stage, phones.sender.real(con)))

    @application.put(base + "/sms", include_in_schema=False)
    def put_sms(payload: SmsForm, request: Request):
        typed = {name: value.strip() if isinstance(value, str) else value for name, value in payload.model_dump().items()}
        return change(request, "sms_settings", "", lambda con: phones.sender.save(con, **typed))

    @application.delete(base + "/sms", include_in_schema=False)
    def remove_sms(request: Request):
        def remove(con):
            if numbers.stage(con) == "on":
                raise ValueError("手机号验证已经对所有人开放。请先停止开放，再移除。")
            return phones.sender.remove(con)
        return change(request, "sms_removed", "", remove)

    @application.put(base + "/phone/limit", include_in_schema=False)
    def limit_phones(payload: DailyForm, request: Request):
        return change(request, "phone_limit", str(payload.a_day), lambda con: numbers.set_a_day(con, payload.a_day))

    @application.delete(base + "/users/{user_id}/phone", include_in_schema=False)
    def remove_phone(user_id: str, request: Request):
        """Asked for by its owner, or because the number has a new one: whoever holds it could reset the password."""
        return change(request, "phone_removed", user_id, lambda con: numbers.remove(con, user_id))

    @application.put(base + "/words", include_in_schema=False)
    def put_words(payload: wording.AccountWords, request: Request):
        return change(request, "account_words", "", lambda con: wording.store(con, payload))

    @application.post(base + "/search", include_in_schema=False)
    def search_users(payload: Search, request: Request):
        """By user name, email or a whole phone number. A POST, because an email in an address ends up in server logs."""
        current_admin(request, write=True)
        with db.connection() as con:
            return accounts.search(con, payload.q, payload.offset, phones.find(payload.q))

    @application.post(base + "/users/{user_id}/password", include_in_schema=False)
    def reset_password(user_id: str, request: Request):
        """A new password, shown once, for customer service to pass on. Every phone has to log in again."""
        session = current_admin(request, write=True)
        password = "".join(secrets.choice(ALPHABET) for _ in range(10))
        secret = hash_password(password)
        with db.transaction() as con:
            user = accounts.get(con, user_id)
            if not user:
                raise HTTPException(404, "没有找到这个用户。")
            accounts.set_password(con, user_id, secret)
            audit(con, "account_password_reset", f"{user_id} by {session['username']}")
        return {"username": user["username"], "password": password}

    @application.delete(base + "/users/{user_id}/email", include_in_schema=False)
    def free_email(user_id: str, request: Request):
        """Emails are unverified and belong to one account, so someone may have taken another person's."""
        return change(request, "account_email_removed", user_id, lambda con: accounts.set_email(con, user_id, None))

    @application.put(base + "/users/{user_id}/active", include_in_schema=False)
    def switch_user(user_id: str, payload: Switch, request: Request):
        return change(request, "account_active" if payload.on else "account_disabled", user_id, lambda con: accounts.switch(con, user_id, payload.on))

    @application.post(base + "/invites", include_in_schema=False)
    def invite_uploader(payload: Invitation, request: Request):
        session = current_admin(request, write=True)
        with db.transaction() as con:
            if creators.status(con, payload.creator_id) in (None, "removed"):
                raise HTTPException(404, "未找到这位UP主。")
            raw = uploaders.invite(con, payload.creator_id, session["username"])
            audit(con, "uploader_invited", f"{payload.creator_id} by {session['username']}")
            return {**overview(con), "url": f"{settings.app_url}/account#invite={raw}", "days": uploaders.INVITE_SECONDS // 86400}

    @application.delete(base + "/invites/{invite_id}", include_in_schema=False)
    def cancel_invite(invite_id: str, request: Request):
        return change(request, "uploader_invite_cancelled", invite_id, lambda con: uploaders.cancel(con, invite_id))

    @application.delete(base + "/uploaders/{user_id}/{creator_id}", include_in_schema=False)
    def remove_uploader(user_id: str, creator_id: str, request: Request):
        return change(request, "uploader_removed", f"{user_id} {creator_id}", lambda con: uploaders.remove(con, user_id, creator_id))
