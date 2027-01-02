"""The admin portal: login and the inline page editor.

Every route lives under ``settings.admin_path`` (an unguessable segment from
.env); with no ADMIN_PATH nothing here is registered and the portal does not
exist. The admin cookie is scoped to that path, so browsers never send it to
the public site, and buyer sessions grant nothing here.
"""
import asyncio
from datetime import date
import hmac
from pathlib import Path
from typing import Literal
import uuid

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from . import accounts_admin, auth, bpage, companion_admin, creators, direct_admin, earnings, experiments, orders, page as pages, social_admin, social_stats, social_words, sources, stats, subscriptions, subscriptions_admin, user_stats, videos as video_rules
from .access import audit, now
from .variants import Size
from .videos import VideoError

ADMIN_STATIC = Path(__file__).resolve().parent / "admin_static"
STATIC = Path(__file__).resolve().parent / "static"
COOKIE = "paiddrive_admin"
NOINDEX = {"X-Robots-Tag": "noindex, nofollow, noarchive"}
SANDBOX = "sandbox; default-src 'none'; style-src 'unsafe-inline'"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class PageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: dict
    known_posts: list[str] | None = None   # the posts the editor was opened with


class AbRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    experiment: dict
    content: dict


class CreatorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)
    slug: str = Field(max_length=200)


class CreatorChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str | None = Field(default=None, max_length=200)
    status: str | None = Field(default=None, max_length=20)
    chat: bool | None = None


class CoverSwitch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    show: bool


class PayoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    creator_id: str = Field(max_length=100)
    amount_cents: int = Field(strict=True, gt=0, le=10**11)
    note: str = Field(default="", max_length=200)


class SourceNote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(max_length=100)
    note: str = Field(max_length=60)


class OrderSearch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: str = Field(default="", max_length=254)
    feature: Literal[orders.FEATURES] | None = None
    status: Literal["paid", "pending"] | None = None
    creator_id: str | None = Field(default=None, max_length=100)
    since: date | None = None   # first and last day the order was placed, Beijing time
    until: date | None = None
    offset: int = Field(default=0, ge=0)


class CreatorOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str]


def register(application, *, settings, db, catalog, variants, videos, converted_video, poster_response,
             limit, check_origin, chat_site, check_order, phones):
    base = settings.admin_path
    if not base:
        return

    def client_ip(request):
        return request.client.host if request.client else "unknown"

    def current_admin(request, write=False):
        session = auth.session_for(db, request.cookies.get(COOKIE, ""))
        if not session:
            raise HTTPException(401, "请先登录。")
        if write:
            supplied = request.headers.get("x-csrf-token", "")
            if not supplied or not hmac.compare_digest(supplied, session["csrf_token"]):
                raise HTTPException(403, "请刷新页面后重试。")
            check_origin(request)
        return session

    def collection_for(slug):
        collection = catalog.for_slug(slug)
        if not collection:
            raise HTTPException(404, "未找到这个合集。")
        return collection

    def page_editor(request, slug, write=False):
        """(session, page) for whoever may work on this page: today the admin, on every page. The one place to
        ask, so an uploader who may edit only her own needs a rule here and nowhere else."""
        return current_admin(request, write=write), collection_for(slug)

    def choices():
        """Creators to pick from, by the name on their page (removed ones are managed in the 「UP主」 tab)."""
        with db.connection() as con:
            return [{"id": c["id"], "slug": c["slug"], "title": c["title"], "name": c["name"]}
                    for c in creators.listing(con, settings.app_mode) if c["status"] != "removed"]

    def static(name, media_type):
        return FileResponse(ADMIN_STATIC / name, media_type=media_type, headers=NOINDEX)

    portal_html = (ADMIN_STATIC / "admin.html").read_text("utf-8").replace("__BASE__", base)

    @application.get(base, include_in_schema=False)
    def portal():
        return HTMLResponse(portal_html, headers=NOINDEX)

    @application.get(base + "/editor.js", include_in_schema=False)
    def editor_js():
        return static("editor.js", "text/javascript")

    @application.get(base + "/ab.js", include_in_schema=False)
    def ab_js():
        return static("ab.js", "text/javascript")

    @application.get(base + "/creators.js", include_in_schema=False)
    def creators_js():
        return static("creators.js", "text/javascript")

    @application.get(base + "/users.js", include_in_schema=False)
    def users_js():
        return static("users.js", "text/javascript")

    @application.get(base + "/direct.js", include_in_schema=False)
    def direct_script():
        return static("direct.js", "text/javascript")

    @application.get(base + "/social.js", include_in_schema=False)
    def social_script():
        return static("social.js", "text/javascript")

    @application.get(base + "/plans.js", include_in_schema=False)
    def plans_js():
        return static("plans.js", "text/javascript")

    @application.get(base + "/settlements.js", include_in_schema=False)
    def settlements_js():
        return static("settlements.js", "text/javascript")

    @application.get(base + "/orders.js", include_in_schema=False)
    def orders_js():
        return static("orders.js", "text/javascript")

    @application.get(base + "/stats.js", include_in_schema=False)
    def stats_js():
        return static("stats.js", "text/javascript")

    @application.get(base + "/companion.js", include_in_schema=False)
    def companion_js():
        return static("companion.js", "text/javascript")

    @application.get(base + "/companion-preview/{slug}", include_in_schema=False)
    def companion_preview(slug: str):
        """The fans' own chat page. Under this address it asks the admin routes, which want a logged-in admin."""
        return FileResponse(STATIC / "companion_chat.html", media_type="text/html", headers=NOINDEX)

    @application.get(base + "/companion-look-editor.js", include_in_schema=False)
    def companion_look_editor_js():
        return static("companion_look_editor.js", "text/javascript")

    @application.get(base + "/companion-choose-editor.js", include_in_schema=False)
    def companion_choose_editor_js():
        return static("companion_choose_editor.js", "text/javascript")

    @application.get(base + "/chat-terms-editor.js", include_in_schema=False)
    def chat_terms_editor_js():
        return static("chat_terms_editor.js", "text/javascript")

    @application.get(base + "/companion-stats.js", include_in_schema=False)
    def companion_stats_js():
        return static("companion_stats.js", "text/javascript")

    @application.get(base + "/editor.css", include_in_schema=False)
    def editor_css():
        return static("editor.css", "text/css")

    @application.post(base + "/api/login", include_in_schema=False)
    def login(payload: LoginRequest, request: Request):
        check_origin(request)
        limit("admin-login-ip:" + client_ip(request), 30, 900)
        limit("admin-login-user:" + payload.username.lower(), 10, 900)
        admin = auth.authenticate(db, payload.username, payload.password)
        if not admin:
            raise HTTPException(401, "用户名或密码不正确。")
        raw, csrf = auth.open_session(db, admin["id"])
        with db.transaction() as con:
            audit(con, "admin_login", admin["username"])
        response = JSONResponse({"username": admin["username"], "csrf_token": csrf}, headers=NOINDEX)
        response.set_cookie(COOKIE, raw, max_age=auth.SESSION_SECONDS, path=base, httponly=True,
                            secure=settings.app_mode == "live", samesite="strict")
        return response

    @application.post(base + "/api/logout", include_in_schema=False)
    def logout(request: Request):
        current_admin(request, write=True)
        auth.close_session(db, request.cookies.get(COOKIE, ""))
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE, path=base)
        return response

    @application.get(base + "/api/me", include_in_schema=False)
    def me(request: Request):
        session = current_admin(request)
        return {"username": session["username"], "csrf_token": session["csrf_token"]}

    @application.get(base + "/api/page", include_in_schema=False)
    def get_page(request: Request, slug: str | None = None):
        _, collection = page_editor(request, slug)
        with db.connection() as con:
            content = pages.load(con, collection)
            count = pages.payer_count(con, collection["id"], settings.app_mode)
            peers = creators.row(con, settings.app_mode, collection["id"])
            offered = subscriptions.offered(con, settings.app_mode, None, collection["id"])
            words = social_words.load(con, social_words.PORTAL_TEXTS)
        items = [{"id": item["id"], "title": item["title"], "width": item["width"], "height": item["height"],
                  "is_preview": index < collection["preview_count"],
                  "url": f"{base}/api/items/{collection['id']}/{collection['version']}/{item['id']}"}
                 for index, item in enumerate(collection["items"])]
        return {"content": content, "words": {name: words[name] for name in ("hide_button", "show_button", "hidden_badge", "hide_save")}, "payer_count": count, "mode": settings.app_mode, "peers": peers, "subscribe": {"on": offered["on"], "plans": offered["plans"]},
                "collection": {"id": collection["id"], "slug": collection["slug"], "version": collection["version"],
                               "status": collection["status"], "public": creators.visible(collection["status"], settings.app_mode),
                               "title": collection["title"], "currency": collection["currency"],
                               "preview_count": collection["preview_count"], "items": items},
                "videos": video_states(collection["id"]), "video_limits": video_rules.LIMITS, "collections": choices()}

    def listed_creators(con) -> list:
        return [{**c, "nothing_to_sell": subscriptions.nothing_to_sell(con, c["id"])} for c in creators.listing(con, settings.app_mode)]

    @application.get(base + "/api/creators", include_in_schema=False)
    def list_creators(request: Request):
        current_admin(request)
        with db.connection() as con:
            return {"creators": listed_creators(con), "mode": settings.app_mode}

    @application.post(base + "/api/creators", include_in_schema=False)
    def create_creator(payload: CreatorRequest, request: Request):
        session = current_admin(request, write=True)
        with db.transaction() as con:
            try:
                creator_id = creators.create(con, payload.name, payload.slug)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            audit(con, "creator_created", f"{creator_id} by {session['username']}")
            created = next(c for c in creators.listing(con, settings.app_mode) if c["id"] == creator_id)
        return {"creator": created}

    @application.put(base + "/api/creators/order", include_in_schema=False)
    def order_creators(payload: CreatorOrder, request: Request):
        session = current_admin(request, write=True)
        with db.transaction() as con:
            if not creators.reorder(con, payload.ids):
                raise HTTPException(409, "列表已有变化，请刷新后再调整顺序。")
            audit(con, "creators_reordered", f"by {session['username']}")
            return {"creators": listed_creators(con)}

    @application.patch(base + "/api/creators/{creator_id}", include_in_schema=False)
    def change_creator(creator_id: str, payload: CreatorChange, request: Request):
        session = current_admin(request, write=True)
        collection = catalog.get(creator_id)
        if not collection:
            raise HTTPException(404, "未找到这位UP主。")
        with db.transaction() as con:
            try:
                if payload.slug is not None:
                    creators.change_slug(con, creator_id, payload.slug)
                if payload.status is not None:
                    creators.change_status(con, collection, payload.status)
                if payload.chat is not None:
                    creators.switch_chat(con, creator_id, payload.chat)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            audit(con, "creator_changed", f"{creator_id} {payload.status or ''} {payload.slug or ''} {'' if payload.chat is None else 'chat on' if payload.chat else 'chat off'} by {session['username']}")
            return {"creators": listed_creators(con)}

    @application.get(base + "/api/stats", include_in_schema=False)
    def get_stats(request: Request, days: int = 7, page: str | None = None):
        """Visitors, buyers and revenue for one page, or the whole site."""
        current_admin(request)
        listed = catalog.all_current()
        if page is not None and page not in {c["id"] for c in listed}:
            raise HTTPException(404, "未找到这个主页。")
        with db.connection() as con:
            # Name each page by its persona (profile name) when it has one.
            choices = [{"id": c["id"], "slug": c["slug"], "title": pages.load(con, c)["profile"].get("name") or c["title"]} for c in listed]
            return {"mode": settings.app_mode, "pages": choices, **stats.report(con, settings.app_mode, days, page),
                    "source_notes": sources.notes(con),
                    "app": social_stats.report(con, catalog, settings.app_mode, days, page),
                    "users": None if page else user_stats.report(con, settings.app_mode, days)}

    @application.put(base + "/api/sources/note", include_in_schema=False)
    def note_source(payload: SourceNote, request: Request):
        """What a channel stands for, such as the tag in ?src=01. An empty note removes it."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            try:
                source = sources.write_note(con, payload.source, payload.note)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            audit(con, "source_noted", f"{source} by {session['username']}")
            return {"source_notes": sources.notes(con)}

    @application.post(base + "/api/orders/search", include_in_schema=False)
    def search_orders(payload: OrderSearch, request: Request):
        """A POST, because an email in an address ends up in server logs."""
        current_admin(request, write=True)
        with db.connection() as con:
            return orders.search(con, settings.app_mode, **payload.model_dump())

    @application.get(base + "/api/orders/{reference}", include_in_schema=False)
    def one_order(reference: str, request: Request):
        current_admin(request)
        with db.connection() as con:
            found = orders.detail(con, settings.app_mode, reference)
        if not found:
            raise HTTPException(404, "未找到这笔订单。")
        return found

    @application.post(base + "/api/orders/{reference}/check", include_in_schema=False)
    async def check_payment(reference: str, request: Request):
        """Customer service asks ZPay about an order whose payment we never heard of. Only ZPay's yes opens anything."""
        session = current_admin(request, write=True)
        outcome, reason = await check_order(reference)
        if not outcome:
            raise HTTPException(404, "未找到这笔订单。")
        with db.transaction() as con:
            audit(con, "payment_checked", f"{reference} {outcome} by {session['username']}")
            return {"outcome": outcome, "reason": reason, "order": orders.detail(con, settings.app_mode, reference)}

    @application.get(base + "/api/earnings", include_in_schema=False)
    def get_earnings(request: Request):
        """What every creator has earned, been paid, and is still owed."""
        current_admin(request)
        with db.connection() as con:
            return {"creators": earnings.report(con, settings.app_mode)}

    def settlement(con, creator_id):
        """One creator's history with everyone's balances: the answer to every change."""
        return {"creators": earnings.report(con, settings.app_mode), **earnings.history(con, settings.app_mode, creator_id)}

    @application.get(base + "/api/earnings/{creator_id}", include_in_schema=False)
    def get_settlement(creator_id: str, request: Request):
        current_admin(request)
        with db.connection() as con:
            if creators.status(con, creator_id) is None:
                raise HTTPException(404, "未找到这位UP主。")
            return settlement(con, creator_id)

    @application.post(base + "/api/payouts", include_in_schema=False)
    def record_payout(payload: PayoutRequest, request: Request):
        """Records money already paid outside the site; nothing is transferred here."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            if creators.status(con, payload.creator_id) is None:
                raise HTTPException(404, "未找到这位UP主。")
            try:
                added = earnings.pay(con, settings.app_mode, payload.id, payload.creator_id, payload.amount_cents,
                                     payload.note, session["username"])
            except earnings.Conflict as error:
                raise HTTPException(409, str(error)) from None
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            if added:
                audit(con, "payout_recorded", f"{payload.id} {payload.creator_id} {payload.amount_cents} by {session['username']}")
            return settlement(con, payload.creator_id)

    @application.post(base + "/api/payouts/{payout_id}/cancel", include_in_schema=False)
    def cancel_payout(payout_id: str, request: Request):
        session = current_admin(request, write=True)
        with db.transaction() as con:
            creator_id = earnings.cancel(con, settings.app_mode, payout_id)
            if creator_id is None:
                raise HTTPException(404, "未找到这笔打款。")
            audit(con, "payout_cancelled", f"{payout_id} by {session['username']}")
            return settlement(con, creator_id)

    accounts_admin.register(application, base=base, settings=settings, db=db, catalog=catalog, current_admin=current_admin, phones=phones)
    direct_admin.register(application, base=base, settings=settings, db=db, current_admin=current_admin)
    social_admin.register(application, base=base, mode=settings.app_mode, db=db, catalog=catalog, current_admin=current_admin, limit=limit)
    subscriptions_admin.register(application, base=base, settings=settings, db=db, current_admin=current_admin)
    companion_admin.register(application, base=base, site=chat_site, current_admin=current_admin, page_editor=page_editor, collection_for=collection_for, app_url=settings.app_url)

    @application.put(base + "/api/page", include_in_schema=False)
    def put_page(payload: PageRequest, request: Request, slug: str | None = None):
        session, collection = page_editor(request, slug, write=True)
        with db.transaction() as con:
            before = pages.load(con, collection)["posts"]
            try:
                clean = pages.validate(pages.with_unseen(payload.content, payload.known_posts, before), collection, pages.media_kinds(con, collection["id"]),
                                       videos.kinds(con, collection["id"]))
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            if clean["price_cents"] is None and creators.status(con, collection["id"]) == "active":
                raise HTTPException(422, "已启用的主页必须有价格。要清空价格，请先在「UP主」里停用。")
            clean["posts"] = pages.settled(clean["posts"], before)
            pages.store(con, collection["id"], clean)
            audit(con, "page_edited", f"{collection['id']} by {session['username']}")
        return {"content": clean}

    @application.get(base + "/api/ab", include_in_schema=False)
    def get_ab(request: Request, slug: str | None = None):
        """The page's A/B test settings and its page B (seeded on first open)."""
        _, collection = page_editor(request, slug)
        with db.connection() as con:
            content = bpage.load(con, collection, pages.price_cents(con, collection))
            experiment = experiments.settings(con, settings.app_mode, collection["id"])
        return {"experiment": experiment, "content": content, "mode": settings.app_mode,
                "collection": {"id": collection["id"], "slug": collection["slug"], "title": collection["title"]},
                "collections": choices()}

    @application.put(base + "/api/ab", include_in_schema=False)
    def put_ab(payload: AbRequest, request: Request, slug: str | None = None):
        session, collection = page_editor(request, slug, write=True)
        with db.transaction() as con:
            try:
                clean = bpage.validate(payload.content, {c["id"] for c in catalog.all_current(removed=False)},
                                       pages.media_kinds(con, collection["id"]))
                experiments.configure(con, settings.app_mode, collection["id"],
                                      status=payload.experiment.get("status"), b_percent=payload.experiment.get("b_percent"))
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            bpage.store(con, collection["id"], clean)
            audit(con, "ab_edited", f"{collection['id']} by {session['username']}")
            experiment = experiments.settings(con, settings.app_mode, collection["id"])
        return {"experiment": experiment, "content": clean}

    @application.get(base + "/api/ab/stats", include_in_schema=False)
    def get_ab_stats(request: Request, slug: str | None = None, days: int = 7):
        """Page A vs page B for this page's test, plus each B price button."""
        _, collection = page_editor(request, slug)
        with db.connection() as con:
            offers = bpage.load(con, collection, pages.price_cents(con, collection))["offers"]
            report = stats.ab_report(con, settings.app_mode, collection["id"], offers, days)
            experiment = experiments.settings(con, settings.app_mode, collection["id"])
        return {"mode": settings.app_mode, "experiment": experiment, **report}

    @application.post(base + "/api/uploads", include_in_schema=False)
    async def upload(request: Request, slug: str | None = None, kind: str = "public"):
        _, collection = page_editor(request, slug, write=True)
        limit("admin-upload:" + client_ip(request), 120, 3600)
        if kind not in {"public", "private"}:
            raise HTTPException(422, "图片类型不正确。")
        media_id = await asyncio.to_thread(pages.keep_picture, db, collection["id"], kind, await request.body())
        return {"id": media_id, "kind": kind, "url": f"{base}/api/page-media/{media_id}"}

    @application.post(base + "/api/videos", include_in_schema=False)
    async def upload_video(request: Request, slug: str | None = None, kind: str = "public"):
        """Streams to disk (never held in memory), then queues the conversion."""
        _, collection = page_editor(request, slug, write=True)
        limit("admin-video:" + client_ip(request), 60, 3600)
        if kind not in {"public", "private"}:
            raise HTTPException(422, "视频类型不正确。")
        announced = request.headers.get("content-length", "")
        try:
            videos.check_room(int(announced) if announced.isdigit() else 0)
            with videos.incoming() as upload:
                received = 0
                async for chunk in request.stream():
                    received += len(chunk)
                    if received > video_rules.MAX_BYTES:   # sent without a length, or lied about it
                        videos.check_room(received)
                    upload.write(chunk)
                video_id = await asyncio.to_thread(videos.add, upload, collection["id"], kind)
        except VideoError as error:
            raise HTTPException(error.status, str(error)) from None
        return {"id": video_id, "kind": kind}

    def video_states(collection_id):
        with db.connection() as con:
            return {v["id"]: {"status": v["status"], "seconds": v["seconds"], "cover": video_rules.cover_number(v)} for v in videos.for_collection(con, collection_id)}

    @application.get(base + "/api/videos", include_in_schema=False)
    def list_videos(request: Request, slug: str | None = None):
        _, collection = page_editor(request, slug)
        return {"videos": video_states(collection["id"])}

    @application.post(base + "/api/videos/{video_id}/retry", include_in_schema=False)
    def retry_video(video_id: str, request: Request):
        current_admin(request, write=True)
        if not videos.retry(video_id):
            raise HTTPException(409, "这个视频不需要重试。")
        return {"ok": True}

    @application.get(base + "/api/videos/{video_id}", include_in_schema=False)
    def admin_video(video_id: str, request: Request):
        current_admin(request)
        converted_video(video_id)
        return FileResponse(videos.file(video_id), media_type="video/mp4")

    @application.put(base + "/api/videos/{video_id}/cover", include_in_schema=False)
    def switch_cover(video_id: str, payload: CoverSwitch, request: Request):
        """Show the video's thumbnail, or only a blur. Live at once, like a new cover."""
        current_admin(request, write=True)
        converted_video(video_id)
        return {"cover": videos.switch_cover(video_id, payload.show)}

    @application.post(base + "/api/videos/{video_id}/poster", include_in_schema=False)
    async def replace_poster(video_id: str, request: Request):
        """The admin's own cover instead of the frame at one second. Live at once, without a page save."""
        current_admin(request, write=True)
        limit("admin-upload:" + client_ip(request), 120, 3600)
        converted_video(video_id)
        data = await request.body()
        if len(data) > pages.MAX_UPLOAD_BYTES:
            raise HTTPException(413, "图片不能超过 5 MB。")
        try:
            return {"cover": await asyncio.to_thread(videos.set_poster, video_id, data)}
        except VideoError as error:
            raise HTTPException(error.status, str(error)) from None

    @application.get(base + "/api/videos/{video_id}/poster", include_in_schema=False)
    def admin_poster(video_id: str, request: Request, size: Size | None = None):
        current_admin(request)
        return poster_response(converted_video(video_id), size, {})

    @application.get(base + "/api/page-media/{media_id}", include_in_schema=False)
    def admin_media(media_id: str, request: Request, size: Size | None = None):
        current_admin(request)
        with db.connection() as con:
            picture = pages.picture(con, media_id)
        if not picture:
            raise HTTPException(404, "未找到这张图片。")
        copy = variants.get("page-" + media_id, size, lambda: picture[0]) if size else None   # same key as the public page
        if copy:
            return FileResponse(copy, media_type="image/webp")
        return Response(picture[0], media_type=picture[1], headers={"Content-Security-Policy": SANDBOX})

    @application.get(base + "/api/items/{collection_id}/{version}/{item_id}", include_in_schema=False)
    def admin_item(collection_id: str, version: str, item_id: str, request: Request):
        current_admin(request)
        collection = catalog.get(collection_id, version)
        item = next((i for i in (collection or {}).get("items", []) if i["id"] == item_id), None)
        if not item:
            raise HTTPException(404, "未找到这张图片。")
        try:
            path = catalog.checked_file(item)
        except (FileNotFoundError, ValueError):
            raise HTTPException(410, "图片暂不可用。") from None
        return FileResponse(path, headers={"Content-Security-Policy": SANDBOX})
