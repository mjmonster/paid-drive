"""Public routes of the new app (动态 / 聊天 / 我的). Every one of them asks `opened` first (Guard)."""
import asyncio
import hmac
from typing import Literal

from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from pydantic import BaseModel, ConfigDict, Field

from . import accounts, backgrounds, nicknames, page as pages, social_stats, social_words as words, sources, stats, uploaders
from .access import audit
from .social_posts import NOBODY, Feed
from .social_uploaders import Directory

BASE = "/api/social"
COOKIE = "paiddrive_preview"


class NicknameForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nickname: str = Field(max_length=100)


class SeenForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step: Literal[social_stats.STEPS]
    slug: str | None = Field(default=None, max_length=80)
    post: str | None = Field(default=None, max_length=80)
    src: str | None = Field(default=None, max_length=500)        # as in main.StatsEvent: unusable is ignored, never refused
    referrer: str | None = Field(default=None, max_length=500)


class StayForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str | None = Field(default=None, max_length=80)
    seconds: int = Field(ge=1, le=60)


def register(application, *, settings, db, catalog, videos, static, check_csrf, limit, chat_open, talk_open, talks, inbox):
    """``inbox``: how many fans wait for an answer of this account, None when it answers for nobody.
    ``talks``: this account's conversations with people, {uploader: {last, unread}}.
    Returns (``home(request)``: the new app's page for whoever may open it, else None; ``is_open(con, request)``)."""

    feed = Feed(db, catalog, videos, settings.app_mode)
    directory = Directory(catalog, settings.app_mode, feed, chat_open, talks, talk_open)

    def is_open(con, request, key="") -> bool:
        stage = words.stage(con)
        wanted = words.preview_key(con)
        return stage == "on" or bool(wanted) and hmac.compare_digest((key or request.cookies.get(COOKIE, "")).encode(), wanted.encode())

    def opened(con, request):
        if not is_open(con, request):
            raise HTTPException(404, "页面不存在。")

    def home(request: Request, key=""):
        with db.connection() as con:
            if not is_open(con, request, key):
                return None
            previewing = words.stage(con) == "preview"
        page = FileResponse(static / "social.html", media_type="text/html")
        if key and previewing:
            page.set_cookie(COOKIE, key, max_age=7 * 86400, secure=settings.app_mode == "live", httponly=True, samesite="lax", path="/")
        return page

    @application.get(BASE, include_in_schema=False)
    def state(request: Request):
        with db.connection() as con:
            opened(con, request)
            mine = talks(con, request.state.user)
            return {"csrf_token": request.state.csrf, "words": words.load(con), "demo": settings.app_mode == "demo",
                    "unread": sum(talk["unread"] for talk in mine.values()), "asks": bool(mine)}   # asks: whether the number can change

    @application.get(BASE + "/posts", include_in_schema=False)
    def posts(request: Request, after: str | None = Query(default=None, max_length=400)):
        limit("browse:" + (request.client.host if request.client else "unknown"), 600, 60)
        with db.connection() as con:
            opened(con, request)
            try:
                return feed.page(con, request.state.sid, after)
            except ValueError:
                raise HTTPException(422, "请刷新页面。") from None

    @application.get(BASE + "/posts/{slug}/{post_id}", include_in_schema=False)
    def one_post(slug: str, post_id: str, request: Request):
        with db.connection() as con:
            opened(con, request)
            found = feed.one(con, request.state.sid, slug, post_id)
        if not found:
            raise HTTPException(404, "这条动态已经不在了。")
        return found

    def user_of(con, request) -> dict | None:
        return accounts.get(con, request.state.user) if request.state.user else None

    def described(user) -> dict:
        return {"username": user["username"], "nickname": nicknames.shown(user), "email": user["email"]}

    @application.get(BASE + "/me", include_in_schema=False)
    def me(request: Request):
        with db.connection() as con:
            opened(con, request)
            user = user_of(con, request)
            return {"user": user and described(user), **(directory.mine(con, user["id"]) if user else {"subscriptions": [], "pages": []}), "inbox": inbox(con, user["id"]) if user else None}

    @application.put(BASE + "/nickname", include_in_schema=False)
    def put_nickname(payload: NicknameForm, request: Request):
        check_csrf(request)
        with db.transaction() as con:
            opened(con, request)
            user = user_of(con, request)
            if not user:
                raise HTTPException(401, "请先登录。")
            try:
                nicknames.change(con, user, payload.nickname)
            except nicknames.TooOften as error:
                raise HTTPException(429, str(error)) from None
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            return {"user": described(user_of(con, request))}

    @application.get(BASE + "/uploaders", include_in_schema=False)
    def all_uploaders(request: Request):
        with db.connection() as con:
            opened(con, request)
            return directory.listing(con, request.state.sid, request.state.user)

    @application.get(BASE + "/uploaders/{slug}", include_in_schema=False)
    def one_uploader(slug: str, request: Request):
        with db.connection() as con:
            opened(con, request)
            found = directory.one(con, request.state.sid, request.state.user, slug)
        if not found:
            raise HTTPException(404, "未找到这位UP主。")
        return found

    @application.post(BASE + "/uploaders/{slug}/background", include_in_schema=False)
    async def send_background(slug: str, request: Request):
        """An uploader changes her own page's background. The first thing she may edit herself."""
        check_csrf(request)
        collection = catalog.for_slug(slug)
        with db.connection() as con:
            opened(con, request)
            if not request.state.user:
                raise HTTPException(401, "请先登录。")
            if not collection or collection["id"] not in uploaders.pages_of(con, request.state.user):
                raise HTTPException(403, "只能修改自己的主页。")
        limit("background:" + request.state.user, 10, 86400)
        picture = await asyncio.to_thread(pages.keep_picture, db, collection["id"], "private", await request.body())
        with db.transaction() as con:
            backgrounds.send(con, collection["id"], picture, request.state.user)
            audit(con, "background_sent", collection["id"])
        return {"waiting": True}

    # ---- statistics (app/social_stats.py) ---------------------------------------------
    def whose(slug):
        """The uploader of this address, None for the site itself."""
        if slug in (None, "", NOBODY):
            return None
        return catalog.for_slug(slug) or _refuse()

    def _refuse():
        raise HTTPException(422, "未找到。")

    @application.post(BASE + "/seen", include_in_schema=False, status_code=204)
    def seen(payload: SeenForm, request: Request):
        check_csrf(request)
        limit("stats:" + (request.client.host if request.client else "unknown"), 600, 60)
        with db.transaction() as con:
            opened(con, request)
            collection = whose(payload.slug)
            if payload.step in social_stats.HERS and not collection or payload.step == "post" and not payload.post:
                _refuse()
            if payload.post and not social_stats.known_post(con, collection, payload.post):
                _refuse()
            social_stats.record(con, settings.app_mode, request.state.sid, payload.step, collection["id"] if collection else social_stats.SITE, payload.post or "",
                                sources.classify(payload.src, payload.referrer, request.headers.get("user-agent", "")))
        return Response(status_code=204)

    @application.post(BASE + "/stay", include_in_schema=False, status_code=204)
    def stay(payload: StayForm, request: Request):
        check_csrf(request)
        limit("stay:" + (request.client.host if request.client else "unknown"), 600, 60)
        with db.transaction() as con:
            opened(con, request)
            collection = whose(payload.slug)
            stats.add_stay(con, settings.app_mode, collection["id"] if collection else social_stats.SITE, request.state.sid, payload.seconds)
        return Response(status_code=204)

    @application.get("/chat", include_in_schema=False)
    @application.get("/chat/{slug}", include_in_schema=False)
    @application.get("/inbox", include_in_schema=False)
    @application.get("/inbox/{conversation_id}", include_in_schema=False)
    @application.get("/me", include_in_schema=False)
    @application.get("/u/{slug}", include_in_schema=False)
    @application.get("/p/{slug}/{post_id}", include_in_schema=False)
    def inside(request: Request):
        """Every page of the app is the same file; its script reads the address."""
        return home(request) or RedirectResponse("/")

    return home, is_open
