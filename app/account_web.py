"""Accounts for customers and uploaders: the public routes behind /account.

The browser session carries the login (app/browser_sessions.py), so pictures and videos open by themselves. The AI chat has
a cookie of its own; this keeps the two on the same person.
"""
from fastapi import HTTPException, Request, Response
from fastapi.responses import FileResponse
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from . import account_words as wording, accounts, browser_sessions as sessions, companion_fans as fans, companion_visitors as visitors, creators, page as pages, phone_web, phones as numbers, subscriptions, uploaders, user_stats
from .access import audit, normalize_email
from .auth import DUMMY_HASH, hash_password, verify_password

BASE = "/api/account"
NOBODY = "用户名或密码不正确。"
NOT_THEIRS = "用户名、邮箱或密码不正确。"
GONE = "这个邀请链接已经用过或过期了，请联系管理员重新发一个。"


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginForm(Form):
    username: str = Field(max_length=100)
    password: str = Field(max_length=256)


class RegisterForm(LoginForm):
    agreement: str = Field(max_length=40)      # the id of the text that was shown
    invite: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=30)     # with the code that was sent to it, or not at all
    code: str = Field(default="", max_length=10)


class StepForm(Form):
    step: Literal["opened", "phone_seen"]                    # the page's only news; the server sees the other steps itself


class InviteForm(Form):
    invite: str = Field(min_length=20, max_length=100)


class EmailForm(Form):
    email: str = Field(max_length=254)


class PasswordForm(Form):
    old: str = Field(max_length=256)
    new: str = Field(max_length=256)


class ResetForm(PasswordForm):
    who: str = Field(max_length=254)           # a user name or an email


def register(application, *, settings, db, catalog, limit, check_csrf, chat, phones, html):
    """``chat``: the fans' desk of the AI chat (app/companion_public.py), which owns that cookie."""

    def address(request):
        return request.client.host if request.client else "unknown"

    def valid(check, value):
        try:
            return check(value)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    def user_of(request) -> str:
        if not request.state.user:
            raise HTTPException(401, "请先登录。")
        return request.state.user

    def page_of(con, creator_id) -> dict:
        collection = catalog.get(creator_id)
        return {"name": pages.load(con, collection)["profile"]["name"] or collection["title"], "slug": collection["slug"]}

    def guest(con, request) -> dict | None:
        """The chat visitor this browser is, or was before it logged in, that no account has."""
        here = visitors.get(con, sessions.get(con, request.state.sid)["guest_visitor"]) or visitors.recognise(con, request.cookies.get(chat.cookie, ""))
        return here if here and not here["user_id"] else None

    def renew(con, request, user_id, **login):
        """This browser is now ``user_id``'s, under a new session."""
        request.state.new_cookie, request.state.sid, request.state.csrf = sessions.replace(con, request.state.sid, settings.session_days, user_id=user_id, **login)
        request.state.user = user_id

    def take(con, request, response, user_id):
        """What this browser has from before the login becomes the account's."""
        accounts.take_purchases(con, user_id, request.state.sid)
        here = guest(con, request)
        if here:
            chat.keep(response, visitors.join(con, user_id, here))
            sessions.remember_guest(con, request.state.sid, None)

    def enter(con, request, response, user, refused, new_secret=None):
        """Log in as ``user``, whose password in that row was just checked, and give them a new one if there is one."""
        if user["disabled_at"]:
            raise HTTPException(403, "这个账号已停用，请联系客服。")
        now_user = accounts.get(con, user["id"])
        if now_user["password_hash"] != user["password_hash"] or now_user["disabled_at"]:   # changed while the password was checked
            raise HTTPException(401, refused)
        if new_secret:
            accounts.set_password(con, user["id"], new_secret, but=request.state.sid)
        here = guest(con, request)
        cookie = visitors.phone_for(con, user["id"])
        renew(con, request, user["id"], guest_visitor=here["id"] if here else None)
        chat.keep(response, cookie) if cookie else chat.drop(response)
        accounts.logged_in(con, user["id"])

    def described(con, request) -> dict:
        user = request.state.user and accounts.get(con, request.state.user)
        me = None
        if user:
            visitor, here = visitors.of_user(con, user["id"]), guest(con, request)
            me = {"username": user["username"], "email": user["email"], "phone": numbers.last4(con, user["id"]),
                  "purchases": [{**p, **page_of(con, p["creator_id"])} for p in accounts.purchases(con, user["id"], settings.app_mode)],
                  "subscriptions": [{**{key: s[key] for key in ("name", "starts_at", "expires_at", "daily_replies")}, "creator": page_of(con, s["creator_id"]) if s["creator_id"] else None}
                                    for s in subscriptions.of_user(con, settings.app_mode, user["id"])],
                  "chats": [{**page_of(con, fan["creator_id"]), "left": fan["paid_left"], "open": creators.chat_on(con, fan["creator_id"])} for fan in (fans.used_by(con, visitor["id"]) if visitor else [])],
                  "pages": [page_of(con, creator_id) for creator_id in uploaders.pages_of(con, user["id"])],
                  "loose": {"purchases": accounts.loose_purchases(con, request.state.sid), "chats": len(fans.used_by(con, here["id"])) if here else 0}}
        return {"csrf_token": request.state.csrf, "open": wording.is_open(con), "words": wording.load(con), "agreement": wording.agreement(con), "phone": phone_offered(con, request), "me": me}

    phone_offered, phone_proof = phone_web.register(application, settings=settings, db=db, phones=phones, limit=limit, check_csrf=check_csrf, address=address, user_of=user_of, described=described, enter=enter, valid=valid)

    @application.get(BASE, include_in_schema=False)
    def account(request: Request):
        with db.connection() as con:
            return described(con, request)

    @application.post(BASE + "/step", status_code=204, include_in_schema=False)
    def report_step(payload: StepForm, request: Request):
        """The page shows the form to register, or the fields for a phone number, for the statistics."""
        check_csrf(request)
        limit("account-step:" + address(request), 600, 60)   # many phones share an address
        with db.transaction() as con:
            user_stats.step(con, settings.app_mode, request.state.sid, payload.step)
        return Response(status_code=204)

    @application.post(BASE + "/register", include_in_schema=False)
    def sign_up(payload: RegisterForm, request: Request, response: Response):
        """Open to everyone while the admin allows it, and always with an uploader's invitation. Logs in at once."""
        check_csrf(request)
        limit("account-new:" + address(request), 20, 3600)   # many phones share an address
        if not payload.invite:   # an invited uploader is no customer
            with db.transaction() as con:   # kept also when it is refused
                user_stats.step(con, settings.app_mode, request.state.sid, "tried")
        name, password = valid(accounts.check_name, payload.username), valid(accounts.check_password, payload.password)
        proven = phone_proof(request, payload) if payload.phone else None
        secret = hash_password(password)   # slow on purpose, so not while the database is held
        with db.transaction() as con:
            if not payload.invite and not wording.is_open(con):
                raise HTTPException(403, "现在还不能注册。")
            if payload.agreement != wording.agreement(con)["id"]:
                raise HTTPException(409, "协议已经更新，请刷新页面后再看一遍。")
            try:
                user_id = accounts.create(con, name, secret, wording.keep_agreement(con))
            except accounts.Taken as error:
                raise HTTPException(409, str(error)) from None
            if payload.invite and not uploaders.accept(con, payload.invite, user_id):
                raise HTTPException(400, GONE)
            if proven:
                phones.claim(con, proven, user_id)
            renew(con, request, user_id)
            if not payload.invite:
                user_stats.step(con, settings.app_mode, request.state.sid, "done", user_id)
                if proven:
                    user_stats.step(con, settings.app_mode, request.state.sid, "phone_done")
            take(con, request, response, user_id)
            audit(con, "account_created", user_id)
            return described(con, request)

    @application.post(BASE + "/login", include_in_schema=False)
    def log_in(payload: LoginForm, request: Request, response: Response):
        """Takes nothing this browser had before: it may be someone else's phone. The account page offers it."""
        check_csrf(request)
        limit("account-login-ip:" + address(request), 100, 900)
        limit("account-login:" + payload.username.strip().casefold(), 10, 900)
        with db.connection() as con:
            user = accounts.named(con, payload.username)
        if not verify_password(payload.password, user["password_hash"] if user else DUMMY_HASH) or not user:
            raise HTTPException(401, NOBODY)
        with db.transaction() as con:
            enter(con, request, response, user, NOBODY)
            return described(con, request)

    @application.post(BASE + "/reset", include_in_schema=False)
    def reset_password(payload: ResetForm, request: Request, response: Response):
        """A new password for someone who is not logged in, by user name or email, with the old password (owner,
        2026-12-30). Logs in at once, which also tells those who came with an email their user name."""
        check_csrf(request)
        limit("account-login-ip:" + address(request), 100, 900)   # one count with the login: both try passwords
        limit("account-login:" + payload.who.strip().casefold(), 10, 900)
        valid(accounts.check_password, payload.new)
        with db.connection() as con:
            user = accounts.claimed(con, payload.who)
        if not verify_password(payload.old, user["password_hash"] if user else DUMMY_HASH) or not user:
            raise HTTPException(401, NOT_THEIRS)
        secret = hash_password(payload.new)
        with db.transaction() as con:
            enter(con, request, response, user, NOT_THEIRS, secret)
            audit(con, "account_password_changed", user["id"])
            return described(con, request)

    @application.post(BASE + "/logout", include_in_schema=False)
    def log_out(request: Request, response: Response):
        """What the browser had before the login stays; the account's things go."""
        check_csrf(request)
        with db.transaction() as con:
            if request.state.user:
                visitors.leave(con, request.cookies.get(chat.cookie, ""))
                before = visitors.get(con, sessions.get(con, request.state.sid)["guest_visitor"])
                chat.keep(response, visitors.phone_of(con, before["id"])) if before else chat.drop(response)
                sessions.log_out(con, request.state.sid)
        return {"ok": True}

    @application.post(BASE + "/merge", include_in_schema=False)
    def merge(request: Request, response: Response):
        check_csrf(request)
        with db.transaction() as con:
            take(con, request, response, user_of(request))
            return described(con, request)

    @application.put(BASE + "/email", include_in_schema=False)
    def change_email(payload: EmailForm, request: Request):
        check_csrf(request)
        user_id, email = user_of(request), normalize_email(payload.email)
        limit("account-email:" + user_id, 20, 3600)   # a refusal tells that an email is registered
        with db.transaction() as con:
            try:
                accounts.set_email(con, user_id, email)
            except accounts.Taken as error:
                raise HTTPException(409, str(error)) from None
            return described(con, request)

    @application.put(BASE + "/password", include_in_schema=False)
    def change_password(payload: PasswordForm, request: Request):
        check_csrf(request)
        user_id = user_of(request)
        limit("account-password:" + user_id, 10, 900)
        with db.connection() as con:
            user = accounts.get(con, user_id)
        if not verify_password(payload.old, user["password_hash"]):
            raise HTTPException(403, "现在的密码不正确。")
        secret = hash_password(valid(accounts.check_password, payload.new))
        with db.transaction() as con:
            accounts.set_password(con, user_id, secret, but=request.state.sid, but_chat=request.cookies.get(chat.cookie, ""))
            audit(con, "account_password_changed", user_id)
        return {"ok": True}

    @application.post(BASE + "/invite", include_in_schema=False)
    def look_at_invite(payload: InviteForm, request: Request):
        """Whose page a link is for. A POST, so the link's secret stays out of server logs."""
        check_csrf(request)
        limit("account-invite:" + address(request), 60, 3600)
        with db.connection() as con:
            creator_id = uploaders.invited_to(con, payload.invite)
            if not creator_id:
                raise HTTPException(400, GONE)
            return page_of(con, creator_id)

    @application.post(BASE + "/invite/accept", include_in_schema=False)
    def accept_invite(payload: InviteForm, request: Request):
        """For someone who already has an account."""
        check_csrf(request)
        limit("account-invite:" + address(request), 60, 3600)
        with db.transaction() as con:
            if not uploaders.accept(con, payload.invite, user_of(request)):
                raise HTTPException(400, GONE)
            return described(con, request)

    @application.get("/account", include_in_schema=False)
    def account_page(phone_test: str = ""):
        """``phone_test``: from the link the portal shows while phone numbers are a test."""
        page = FileResponse(html, media_type="text/html", headers={"X-Robots-Tag": "noindex, nofollow"})
        if phone_test:
            with db.connection() as con:
                if numbers.key_fits(con, phone_test):
                    page.set_cookie(numbers.COOKIE, phone_test, max_age=7 * 86400, secure=settings.app_mode == "live", httponly=True, samesite="lax", path="/")
        return page
