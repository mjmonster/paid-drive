import asyncio
from contextlib import asynccontextmanager, suppress
import hmac
import json
import logging
import mimetypes
from pathlib import Path
from typing import Literal
import secrets
import tempfile
from urllib.parse import parse_qsl
import uuid
import zipfile

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.background import BackgroundTask

from . import account_web, account_words, accounts, admin_web, auth, bpage, browser_sessions as sessions, chat_terms, companion_public, companion_talks, creators, direct_access, direct_messages, direct_refusals, direct_terms, direct_web, experiments, import_web, order_clients, pack_orders, page as pages, social_web, social_words, sources, stats, subscription_web, subscriptions, user_stats
from .access import (MY_ORDER, audit, email_hint, enqueue_link, fulfil_order, issue_video_link, normalize_email,
                     now, order_payload, session_purchase, token_hash, video_link_valid)
from .catalog import Catalog
from .chat_model import ChatModel
from .companion_settings import ModelSettings
from .config import BASE_DIR, Settings
from .db import Database
from .mail import process_mail_jobs
from .payment_log import PaymentLog
from .phones import Phones
from .payments import PaymentError, ZPay, money_text, new_reference
from .secret_box import SecretBox
from .sms import Messages
from .unlocks import SELLS, unlocked
from .variants import ImageVariants, Size
from .videos import Videos, cover_number

STATIC = BASE_DIR / "app/static"
VIDEO_LINK_SECONDS = 30 * 60


def cache_for_a_year(public: bool) -> dict:
    """Image URLs name fixed bytes, so browsers may keep them. "private" keeps a
    paid image in the buyer's own browser and out of any shared cache or CDN."""
    return {"Cache-Control": f"{'public' if public else 'private'}, max-age=31536000, immutable"}


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrderRequest(Payload):
    collection_id: str = Field(max_length=80)
    offer_id: str | None = Field(default=None, max_length=40)  # a page-B price button on collection_id's page
    tier: Literal["content", "wechat"] | None = None  # page A's price level; a page-B button sets its own
    email: str | None = Field(default=None, max_length=254)


class StatsEvent(Payload):
    collection_id: str = Field(max_length=80)
    kind: Literal["view", "pay_tap"]
    # Where the visitor came from (app/sources.py); anything unusable is ignored, never refused.
    src: str | None = Field(default=None, max_length=500)
    referrer: str | None = Field(default=None, max_length=500)


class StayReport(Payload):
    collection_id: str = Field(max_length=80)
    seconds: int = Field(ge=1, le=60)   # since the last report; the page sends one every 30


class EmailRequest(Payload):
    email: str = Field(max_length=254)


class AttachRequest(EmailRequest):
    purchase_id: str = Field(max_length=64)


class RedeemRequest(Payload):
    token: str = Field(min_length=20, max_length=128)


def create_app(settings: Settings | None = None):
    settings = settings or Settings.from_env()
    settings.validate()
    # Originals must never be reachable through the public /assets mount,
    # including when an operator configures either directory via a symlink.
    private_root, public_root = settings.content_root.resolve(), STATIC.resolve()
    if private_root.is_relative_to(public_root) or public_root.is_relative_to(private_root):
        raise ValueError("CONTENT_ROOT 必须与公开静态资源目录分开，不能互相包含。")
    db = Database(settings.database_path)
    if settings.admin_username:
        auth.ensure_admin(db, settings.admin_username, settings.admin_password)
    catalog = Catalog(settings.content_root, db)
    # A disposable cache: it lives beside the database, outside backups and content.
    variants = ImageVariants(settings.database_path.parent / "variants")
    videos = Videos(settings.database_path.parent / "videos", db)
    with db.transaction() as con:
        chat_terms.update_saved(con)
    for collection in catalog.all_current():
        try:
            pages.import_seed(db, collection, settings.content_root)
        except ValueError as error:
            raise ValueError(f"content/pages/{collection['id']}.json: {error}") from None
    gateway = ZPay(settings)
    box = SecretBox(settings.database_path.parent / "secret.key")
    companion_settings = ModelSettings(db, box)
    sms = Messages(db, box, live=settings.app_mode == "live")
    phones = Phones(db, box, sms)
    companion_model = ChatModel(companion_settings)
    payment_log = PaymentLog(db)
    cookie_name = "paiddrive_live" if settings.app_mode == "live" else "paiddrive_demo"

    async def mail_worker():
        while True:
            await asyncio.to_thread(process_mail_jobs, db, settings)
            await asyncio.sleep(3)

    async def video_worker():
        while True:
            try:
                worked = await asyncio.to_thread(videos.convert_next)
            except Exception:   # e.g. a locked database: the queue must outlive one bad moment
                logging.getLogger("paiddrive.videos").exception("video worker")
                worked = False
            if not worked:
                await asyncio.sleep(2)

    async def post_worker():
        """Scheduled posts: a look at the start, for what came due while the site was down, then every half hour."""
        while True:
            try:
                await asyncio.to_thread(pages.publish_due, db)
                wait = pages.until_next_look()
            except Exception:   # e.g. a locked database: soon again, not half an hour later
                logging.getLogger("paiddrive.posts").exception("post worker")
                wait = 60
            await asyncio.sleep(wait)

    def forget_old_chats():
        with db.transaction() as con:
            direct_messages.delete_old(con, direct_terms.load(con).keep_days)
            direct_refusals.forget_old(con)

    async def chat_worker():
        """Conversations with people that are older than the agreement says: at the start, then every six hours."""
        while True:
            try:
                await asyncio.to_thread(forget_old_chats)
            except Exception:   # e.g. a locked database: the next look is soon enough
                logging.getLogger("paiddrive.chat").exception("chat worker")
            await asyncio.sleep(6 * 3600)

    @asynccontextmanager
    async def lifespan(application):
        workers = []
        if settings.run_background_jobs:
            workers.append(asyncio.create_task(video_worker()))
            workers.append(asyncio.create_task(post_worker()))
            workers.append(asyncio.create_task(chat_worker()))
            if settings.email_enabled:
                workers.append(asyncio.create_task(mail_worker()))
        try:
            yield
        finally:
            videos.stop()
            for worker in workers:
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker

    application = FastAPI(title="PaidDrive", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    application.state.settings = settings
    application.state.db = db
    application.state.catalog = catalog
    application.state.gateway = gateway
    application.state.companion_model = companion_model
    application.state.videos = videos
    application.state.sms = sms
    application.state.phones = phones

    def renew_session(session):
        """A visit gives the session its full time again, at most once a day. True when it did."""
        full = now() + settings.session_days * 86400
        if session["expires_at"] > full - 86400:
            return False
        with db.transaction() as con:
            # Only from the time that was read: of several requests at once one renews, and a session `redeem` ended stays ended.
            return con.execute("UPDATE sessions SET expires_at=? WHERE id=? AND expires_at=?", (full, session["id"], session["expires_at"])).rowcount > 0

    def limit(bucket, maximum, seconds):
        # Persisted so changing cookies and app restarts do not erase limits.
        bucket = token_hash(bucket)
        stamp = now()
        with db.transaction() as con:
            row = con.execute("SELECT * FROM rate_limits WHERE bucket=?", (bucket,)).fetchone()
            if not row or stamp - row["window_start"] >= seconds:
                con.execute("INSERT INTO rate_limits(bucket,window_start,hits) VALUES(?,?,1) ON CONFLICT(bucket) DO UPDATE SET window_start=excluded.window_start,hits=1", (bucket, stamp))
            elif row["hits"] >= maximum:
                raise HTTPException(429, "操作有点频繁，请稍后再试。", headers={"Retry-After": str(seconds)})
            else:
                con.execute("UPDATE rate_limits SET hits=hits+1 WHERE bucket=?", (bucket,))

    def check_csrf(request):
        supplied = request.headers.get("x-csrf-token", "")
        if not supplied or not hmac.compare_digest(supplied, request.state.csrf):
            raise HTTPException(403, "请刷新页面后重试。")
        check_origin(request)

    def check_origin(request):
        origin = request.headers.get("origin")
        allowed = {settings.app_url}
        if settings.app_mode == "demo":
            allowed.add(str(request.base_url).rstrip("/"))
        if origin and origin.rstrip("/") not in allowed:
            raise HTTPException(403, "请求来源无效，请在本站重新操作。")

    def owned_order(order_id, sid):
        with db.connection() as con:
            row = con.execute(f"SELECT * FROM orders WHERE id=? AND {MY_ORDER} AND mode=?", (order_id, sid, sid, settings.app_mode)).fetchone()
        if not row:
            raise HTTPException(404, "当前浏览器找不到这笔订单，请通过邮箱恢复访问，或联系微信客服。")
        return row

    def public_order(order):
        pay_url = None
        if order["mode"] == "live" and order["status"] == "pending":
            collection = catalog.get(order["collection_id"], order["version"])
            pay_url = gateway.pay_url(order["reference"], order["amount_cents"], collection["title"] if collection else "PaidDrive")
        return order_payload(order, catalog, pay_url)

    def live_order(reference):
        """(order, how to settle it) for our order number: an unlock, a message pack or a subscription. (None, None) if not ours."""
        with db.connection() as con:
            unlock = con.execute("SELECT * FROM orders WHERE reference=? AND mode='live'", (reference,)).fetchone()
            pack = None if unlock else pack_orders.by_reference(con, reference, "live")
            plan = None if unlock or pack else subscriptions.by_reference(con, reference, "live")
        if unlock:
            return unlock, lambda trade_no: fulfil_order(db, settings, unlock["id"], trade_no)
        if pack:
            return pack, lambda trade_no: pack_orders.settle(db, pack["id"], trade_no)
        return (plan, lambda trade_no: subscriptions.settle(db, plan["id"], trade_no)) if plan else (None, None)

    async def ask_zpay(order) -> tuple:
        """Ask ZPay about a pending order; settle it if paid. (outcome, reason), as in the payment trail. Fail-soft:
        gateway trouble leaves it pending."""
        reference = order["reference"]

        def log(outcome, reason=None, **details):
            payment_log.record("check", outcome, reference, reason, **details)
            return outcome, reason

        try:
            status = await gateway.query(reference)
        except PaymentError as error:
            return log("failed", error.reason)
        # Same bar as the notify path: our order, our amount, a provider trade number.
        if status.foreign:
            return log("rejected", "other_merchant", trade_no=status.trade_no)
        if not status.paid:
            return log("pending", "unpaid")
        if status.reference != reference:
            return log("rejected", "reference_mismatch", trade_no=status.trade_no, reply_ref=status.reference)
        if status.cents != order["amount_cents"]:
            return log("rejected", "amount_mismatch", trade_no=status.trade_no,
                       paid=money_text(status.cents) if status.cents is not None else None,
                       expected=money_text(order["amount_cents"]))
        if not status.trade_no:
            return log("rejected", "no_trade_no")
        try:
            live_order(reference)[1](status.trade_no)
        except HTTPException:
            log("rejected", "trade_conflict", trade_no=status.trade_no)
            raise
        return log("accepted", trade_no=status.trade_no)

    async def settle_if_paid(order) -> bool:
        """For the buyer's browser, which simply asks again."""
        return (await ask_zpay(order))[0] == "accepted"

    async def check_order(reference) -> tuple:
        """For customer service: (outcome, reason) for one of our orders, or (None, None). One already paid is not asked about again."""
        order, _ = live_order(reference)
        if not order:
            return None, None
        if order["status"] == "paid":
            return "accepted", "already_paid"
        try:
            return await ask_zpay(order)
        except HTTPException:
            return "rejected", "trade_conflict"

    chat_site = companion_talks.Site(db=db, catalog=catalog, model=companion_model, app_mode=settings.app_mode, gateway=gateway,
                                     settle_if_paid=settle_if_paid, limit=limit, support_qr=settings.support_qr_path is not None)

    social_home, social_open = social_web.register(application, settings=settings, db=db, catalog=catalog, videos=videos, static=STATIC, check_csrf=check_csrf, limit=limit, chat_open=chat_site.open_to_fans, talk_open=lambda con, user_id, creator_id: direct_access.may_chat(con, settings.app_mode, user_id, creator_id),
                                                  talks=lambda con, user_id: direct_web.talks(con, settings.app_mode, user_id), inbox=direct_web.waiting)

    import_web.register(application, mode=settings.app_mode, db=db, catalog=catalog, limit=limit)
    direct_web.register(application, settings=settings, db=db, catalog=catalog, check_csrf=check_csrf)

    def mine(request, collection_id):
        with db.connection() as con:
            return unlocked(con, request.state.sid, collection_id, settings.app_mode)

    activity = user_stats.Activity(db)

    @application.middleware("http")
    async def browser_session(request, call_next):
        # Public CSS/JS and the provider callback need no browser session.
        path = request.url.path
        in_admin = bool(settings.admin_path) and (path == settings.admin_path or path.startswith(settings.admin_path + "/"))
        needs_session = not in_admin and not path.startswith(("/assets/", import_web.BASE + "/")) and path not in {"/health", "/favicon.ico", "/api/payments/zpay/notify", "/support-qr"}
        if needs_session:
            raw = request.cookies.get(cookie_name, "")
            sid = token_hash(raw) if raw else ""
            with db.connection() as con:
                session = con.execute("SELECT * FROM sessions WHERE id=? AND expires_at>?", (sid, now())).fetchone()
            if not session:
                with db.transaction() as con:
                    raw, sid, csrf = sessions.start(con, settings.session_days)
                request.state.new_cookie = raw
            else:
                csrf = session["csrf_token"]
            request.state.sid, request.state.csrf, request.state.user = sid, csrf, session["user_id"] if session else None
        # Limit large request bodies before JSON/form processing.
        body_limit = 16384
        if in_admin and (path.endswith(("/api/uploads", "/api/social/pictures", "/poster"))):
            body_limit = pages.MAX_UPLOAD_BYTES
        elif path == import_web.BASE + "/pictures" or path.startswith(social_web.BASE + "/uploaders/") and path.endswith("/background"):
            body_limit = pages.MAX_UPLOAD_BYTES
        elif in_admin and path.endswith("/api/videos"):
            body_limit = float("inf")   # the route checks the login first, then counts the bytes as they arrive
        elif in_admin and request.method == "PUT":
            body_limit = pages.MAX_PAGE_BYTES   # page saves: posts may hold any number of pictures
        if request.headers.get("content-length", "0").isdigit() and int(request.headers.get("content-length", "0")) > body_limit:
            response = JSONResponse({"detail": "请求内容过大。"}, status_code=413)
        else:
            response = await call_next(request)
        # Read after the answer: logging in and registering count too.
        user = getattr(request.state, "user", None) if needs_session else None
        if user and activity.is_use(request.method, response.status_code, response.headers.get("Content-Type", "")):
            activity.note(user)
        # Never with a public answer: a shared cache could keep the cookie and hand this buyer's access to others.
        if (needs_session and session and not getattr(request.state, "new_cookie", None)
                and "public" not in response.headers.get("Cache-Control", "") and renew_session(session)):
            request.state.new_cookie = raw
        if getattr(request.state, "new_cookie", None):
            response.set_cookie(cookie_name, request.state.new_cookie, max_age=settings.session_days * 86400,
                                secure=settings.app_mode == "live", httponly=True, samesite="lax", path="/")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if settings.app_mode == "live":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers.setdefault("Content-Security-Policy", "default-src 'self'; script-src 'self' sdk.51.la 'sha256-Pg0NPevH4KohtqrZK3iz7boHOpnaPxRh5yL18bDsX+Y='; style-src 'self'; img-src 'self' data: *.51.la; media-src 'self' blob:; font-src 'self'; connect-src 'self' *.51.la; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if not path.startswith("/assets/"):
            # Routes that serve fixed images set their own policy; errors never do.
            response.headers.setdefault("Cache-Control", "private, no-store")
        else:
            # Page scripts and styles change with each deploy and keep their names, so
            # browsers must ask every time; unchanged files answer 304 via their ETag.
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    @application.get("/health")
    def health():
        with db.connection() as con:
            con.execute("SELECT 1")
        return {"status": "ok", "mode": settings.app_mode}

    @application.get("/api/bootstrap")
    def bootstrap(request: Request, slug: str | None = None, order_id: str | None = None, order_reference: str | None = None):
        limit("browse:" + (request.client.host if request.client else "unknown"), 600, 60)
        selected_order = None
        if order_id or order_reference:
            # A payment return parameter selects the original browser's order;
            # it is never proof of payment or a transferable access credential.
            column, value = ("id", order_id) if order_id else ("reference", order_reference)
            with db.connection() as con:
                selected_order = con.execute(f"SELECT * FROM orders WHERE {column}=? AND {MY_ORDER} AND mode=?", (value, request.state.sid, request.state.sid, settings.app_mode)).fetchone()
            if not selected_order:
                raise HTTPException(404, "这笔订单不属于当前浏览器，请回到付款时的浏览器，或通过邮箱、微信客服恢复访问。")
            current = catalog.get(selected_order["collection_id"], selected_order["version"])
        else:
            current = catalog.for_slug(slug)
        if not current:
            raise HTTPException(404, "未找到这个合集。")
        everything = mine(request, current["id"])
        held = everything.of(current["version"]) if selected_order else everything
        purchase, opened = held.purchase, held.posts
        # Bought, or by a subscription, which may be for her WeChat alone.
        has_something = bool(purchase or opened or held.wechat)
        if not (has_something or selected_order or creators.visible(current["status"], settings.app_mode)):
            raise HTTPException(404, "未找到这个合集。")   # draft or removed; buyers and payment returns still get in
        collection = catalog.get(current["id"], held.version) if opened else current
        with db.connection() as con:
            marked, _ = pages.previews(pages.load(con, current))
        items = []
        for index, item in enumerate(collection["items"]):
            preview = index < collection["preview_count"]
            allowed = opened or preview or item["id"] in marked   # marked: previews in locked posts
            items.append({"id": item["id"], "title": item["title"], "width": item["width"], "height": item["height"],
                          "is_preview": preview, "unlocked": allowed,
                          "url": f"/media/{collection['id']}/{collection['version']}/{item['id']}" if allowed else None})
        with db.connection() as con:
            latest = selected_order or con.execute(f"SELECT * FROM orders WHERE {MY_ORDER} AND collection_id=? AND mode=? ORDER BY created_at DESC,rowid DESC LIMIT 1", (request.state.sid, request.state.sid, current["id"], settings.app_mode)).fetchone()
        with db.connection() as con:
            content = pages.load(con, current)
            payers = pages.payer_count(con, current["id"], settings.app_mode)
            level = everything.level if has_something else None
            peers = creators.row(con, settings.app_mode, current["id"])
            ready_videos = videos.ready(con, current["id"])
            chat = companion_public.entrance(chat_site, con, current)
            subscribe = subscriptions.offered(con, settings.app_mode, request.state.user, current["id"])
            social = {"back": social_words.load(con)["back"]} if social_open(con, request) else None
            user, words = request.state.user and accounts.get(con, request.state.user), account_words.load(con)
            account = {"name": user["username"] if user else None, "open": account_words.is_open(con), "required": account_words.login_required(con, request.state.user), **{key: words[key] for key in ("entry", "mine", "top_entry", "top_mine", "save_prompt", "kept")}}
        for_sale = creators.for_sale(current, content)
        # A/B test: buyers and payment returns always get page A (their unlocked content).
        variant, b_view = "a", None
        if for_sale and not has_something and not selected_order:
            with db.transaction() as con:
                b_page = bpage.load(con, current, content["price_cents"])
                buttons = bpage.on_offer(b_page, subscribe["on"], lambda creator_id: subscriptions.subscribing(con, creator_id), lambda creator_id: subscriptions.wechat_alone(con, creator_id))
                variant = "a" if buttons is None else experiments.assign(con, settings.app_mode, current["id"], request.state.sid)
                if variant == "b":
                    on_sale = {c["id"] for c in catalog.all_current() if c["status"] == "active"}
                    b_view = {**b_page, "offers": [o for o in buttons if o["unlock"] in on_sale]}
        public = {k: collection[k] for k in ("id", "slug", "version", "title", "subtitle", "description", "creator", "currency", "preview_count")}
        public["price_cents"] = content["price_cents"]
        public.update({"total_count": len(items), "items": items, "size_bytes": sum(i["size_bytes"] for i in collection["items"]),
                       "download_url": f"/files/{collection['id']}/{collection['version']}/download" if opened and items else None})
        return {
            "site": {"name": "PaidDrive", "mode": settings.app_mode, "support_qr_url": "/support-qr",
                     "support_is_placeholder": settings.support_qr_path is None,
                     "email_enabled": settings.email_enabled, "mail_mode": settings.mail_mode, "social": social},
            "csrf_token": request.state.csrf, "collection": public,
            "access": {"unlocked": opened, "purchase_id": purchase["id"] if purchase else None,
                       "order_reference": purchase["reference"] if purchase else None,
                       "email_hint": email_hint(purchase["verified_email"]) if purchase else None,
                       "email_verified": bool(purchase and purchase["verified_email"]),
                       "level": level},
            "latest_order": public_order(latest) if latest else None,
            "page": pages.for_viewer(content, collection, unlocked=opened, payer_count=payers, wechat=level == "wechat",
                                     peers=peers, for_sale=for_sale, videos=ready_videos, subscribe=subscribe),
            "account": account, "variant": variant, "bpage": b_view, "companion": None if variant == "b" else chat,
        }

    @application.post("/api/stats/event", status_code=204)
    def stats_event(payload: StatsEvent, request: Request):
        """The public page reports a view or a pay-button tap (one row per browser and day)."""
        check_csrf(request)
        limit("stats:" + (request.client.host if request.client else "unknown"), 600, 60)
        if not catalog.get(payload.collection_id):
            raise HTTPException(422, "未找到这个合集。")
        with db.transaction() as con:
            stats.record(con, settings.app_mode, payload.collection_id, request.state.sid, payload.kind,
                         source=sources.classify(payload.src, payload.referrer, request.headers.get("user-agent", "")))
        return Response(status_code=204)

    @application.post("/api/stats/stay", status_code=204)
    def stats_stay(payload: StayReport, request: Request):
        """The public page reports how long it has been in use since its last report."""
        check_csrf(request)
        # Its own limit: these repeat, and must never use up the allowance for views and pay taps.
        limit("stay:" + (request.client.host if request.client else "unknown"), 600, 60)
        with db.transaction() as con:
            stats.add_stay(con, settings.app_mode, payload.collection_id, request.state.sid, payload.seconds)
        return Response(status_code=204)

    def shown_variant(con, page, sid):
        """The page of her A/B test this browser sees. None outside a test, and while everyone sees page A whatever they were given before."""
        buttons = bpage.on_offer(bpage.load(con, page, pages.price_cents(con, page)), subscriptions.subscribing(con, page["id"]), lambda creator_id: subscriptions.subscribing(con, creator_id), lambda creator_id: subscriptions.wechat_alone(con, creator_id))
        return None if buttons is None else experiments.assigned(con, settings.app_mode, page["id"], sid)

    @application.post("/api/orders")
    async def create_order(payload: OrderRequest, request: Request):
        """Demo: the click that creates the order also pays it.
        Live: like soccer-match-analyzer's createForMatch: reuse this browser's open
        order (after asking ZPay whether it is already paid), else mint a new one,
        and hand back the signed cashier URL."""
        check_csrf(request)
        with db.connection() as con:
            if account_words.login_required(con, request.state.user):
                raise HTTPException(401, "请先登录，再购买。")
        limit("orders:" + (request.client.host if request.client else "unknown"), 30, 3600)
        page = catalog.get(payload.collection_id)
        if not page:
            raise HTTPException(404, "未找到这个合集。")
        sid = request.state.sid
        with db.connection() as con:
            content = pages.load(con, page)
            price = content["price_cents"]
            variant = shown_variant(con, page, sid)
            button = None
            if payload.offer_id is not None:
                # Amount, level and unlocked collection come from the saved button, never the browser.
                button = bpage.offer(bpage.load(con, page, price), payload.offer_id)
                if not button:
                    raise HTTPException(404, "这个价格选项已下架，请刷新页面。")
        collection = catalog.get(button["unlock"]) if button else page
        if not collection:
            raise HTTPException(404, "未找到这个合集。")
        if not creators.for_sale(page, content) or collection["status"] != "active":
            raise HTTPException(409, "这个主页暂未开放购买。")
        if button:
            price, tier = button["amount_cents"], button.get("tier", "wechat")
        else:
            tier = payload.tier or "wechat"
            if tier == "content":
                price = content.get("content_price_cents")
                if not price:
                    raise HTTPException(422, "这个价格选项暂未开放，请刷新页面。")
        with db.connection() as con:
            if tier == "plans" or subscriptions.subscribing(con, collection["id"]):
                if tier != "wechat" or not subscriptions.subscribing(con, page["id"]):
                    raise HTTPException(409, "现在改为订阅了，请刷新页面。")
                if not subscriptions.wechat_alone(con, collection["id"]):
                    raise HTTPException(409, "微信现在不单独出售了，请刷新页面。")
                tier = "contact"   # posts come with a subscription, so this is WeChat alone
        email = normalize_email(payload.email)   # kept for customer service even when the site sends no mail
        with db.connection() as con:
            # Refuse only what this browser already has: a content buyer may still buy WeChat (full price).
            if SELLS[tier] <= unlocked(con, sid, collection["id"], settings.app_mode).of(collection["version"]).features:
                raise HTTPException(409, "当前浏览器已购买这个合集，请刷新页面查看。")
            existing = None if settings.app_mode == "demo" else con.execute(
                f"SELECT * FROM orders WHERE {MY_ORDER} AND collection_id=? AND version=? AND amount_cents=? AND offer_id IS ? AND tier IS ? AND mode='live' AND status='pending' ORDER BY created_at DESC,rowid DESC LIMIT 1",
                (sid, sid, collection["id"], collection["version"], price, payload.offer_id, tier)).fetchone()
        if existing:
            # The buyer may have paid before the notify reached us: settle instead of re-billing.
            if not await settle_if_paid(existing) and email:   # asked again without one: the one given before stays
                with db.transaction() as con:
                    con.execute("UPDATE orders SET email=? WHERE id=? AND status='pending'", (email, existing["id"]))
            return public_order(owned_order(existing["id"], sid))
        order_id = uuid.uuid4().hex
        reference = new_reference()
        method = "demo" if settings.app_mode == "demo" else settings.zpay_pay_type
        with db.transaction() as con:
            con.execute("INSERT INTO orders(id,reference,session_id,collection_id,version,amount_cents,currency,email,payment_method,mode,created_at,ab_page,variant,offer_id,tier,user_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (order_id, reference, sid, collection["id"], collection["version"], price, "CNY", email, method, settings.app_mode, now(),
                         page["id"] if variant else None, variant, payload.offer_id, tier, request.state.user))
            order_clients.remember(con, settings.app_mode, reference, request)
            audit(con, "order_created", reference)
        if settings.app_mode == "demo":
            fulfil_order(db, settings, order_id, "demo-" + order_id)
        return public_order(owned_order(order_id, sid))

    @application.get("/api/orders/{order_id}")
    def get_order(order_id: str, request: Request):
        return public_order(owned_order(order_id, request.state.sid))

    @application.post("/api/orders/{order_id}/refresh")
    async def refresh_order(order_id: str, request: Request):
        """Poll path, like soccer-match-analyzer's PaymentService.verify.

        Runs in parallel with the notify path; whichever sees payment first settles
        the order and the other finds it already paid.
        """
        check_csrf(request)
        limit("refresh:" + request.state.sid, 40, 60)
        order = owned_order(order_id, request.state.sid)
        if order["status"] == "pending" and order["mode"] == "live":
            await settle_if_paid(order)
        return public_order(owned_order(order_id, request.state.sid))

    @application.get("/api/payments/zpay/notify")
    def payment_notification(request: Request):
        """ZPay async notify, settled like soccer-match-analyzer's handleZPayCallback.

        Trusted only after the MD5 signature verifies AND the money equals our order.
        Reply ``success`` for anything genuine (including duplicates and non-success
        statuses) so ZPay stops retrying; ``fail`` makes ZPay retry later.
        """
        if settings.app_mode != "live":
            return PlainTextResponse("fail", status_code=404)
        log = lambda outcome, reference=None, reason=None, **details: payment_log.record(
            "notify", outcome, reference, reason, **details)
        raw = request.url.query
        try:
            pairs = parse_qsl(raw, keep_blank_values=True, max_num_fields=32) if len(raw) <= 8192 else None
        except ValueError:
            pairs = None
        if pairs is None or len({key for key, value in pairs}) != len(pairs):
            log("rejected", reason="bad_request")
            return PlainTextResponse("fail", status_code=400)
        notice = gateway.parse_notify(dict(pairs))
        if not notice.valid:
            log("rejected", notice.reference, "bad_signature")
            return PlainTextResponse("fail", status_code=400)
        if not notice.success:
            log("ignored", notice.reference, "not_paid", status=dict(pairs).get("trade_status"))
            return PlainTextResponse("success")
        order, settle = live_order(notice.reference)
        if not order:
            log("rejected", notice.reference, "unknown_order", trade_no=notice.trade_no)
            return PlainTextResponse("fail", status_code=400)
        if order["status"] == "paid":
            log("ignored", notice.reference, "already_paid", trade_no=notice.trade_no)
            return PlainTextResponse("success")
        if notice.cents is None or notice.cents != order["amount_cents"]:
            log("rejected", notice.reference, "amount_mismatch", trade_no=notice.trade_no,
                paid=money_text(notice.cents) if notice.cents is not None else None,
                expected=money_text(order["amount_cents"]))
            return PlainTextResponse("fail", status_code=400)
        try:
            settle(notice.trade_no)
        except HTTPException:
            # e.g. this gateway trade number already paid for another order
            log("rejected", notice.reference, "trade_conflict", trade_no=notice.trade_no)
            return PlainTextResponse("fail", status_code=409)
        log("accepted", notice.reference, trade_no=notice.trade_no)
        return PlainTextResponse("success")

    @application.post("/api/email/attach")
    def attach_email(payload: AttachRequest, request: Request):
        check_csrf(request)
        if not settings.email_enabled:
            raise HTTPException(503, "邮箱恢复暂不可用。")
        email = normalize_email(payload.email)
        if not email:
            raise HTTPException(422, "请输入邮箱地址。")
        limit("attach:" + request.state.sid, 8, 3600)
        limit("mailbox:" + email, 12, 3600)
        with db.transaction() as con:
            purchase = session_purchase(con, request.state.sid, payload.purchase_id, settings.app_mode)
            if not purchase:
                raise HTTPException(403, "请先在已购买的浏览器中打开合集，再添加邮箱。")
            enqueue_link(con, settings, purpose="verify", purchase_id=purchase["id"], email=email, ttl=1800)
        return {"message": "请查收验证邮件。验证期间，当前浏览器仍可查看已购买的内容。"}

    @application.post("/api/access/request")
    def request_access(payload: EmailRequest, request: Request):
        check_csrf(request)
        if not settings.email_enabled:
            raise HTTPException(503, "邮箱恢复暂不可用，请联系微信客服。")
        email = normalize_email(payload.email)
        if not email:
            raise HTTPException(422, "请输入邮箱地址。")
        limit("restore:" + (request.client.host if request.client else "unknown"), 20, 3600)
        limit("mailbox:" + email, 12, 3600)
        with db.transaction() as con:
            existing = con.execute("SELECT p.id FROM purchases p JOIN orders o ON o.id=p.order_id WHERE p.verified_email=? AND p.revoked_at IS NULL AND o.status='paid' AND o.mode=? LIMIT 1", (email, settings.app_mode)).fetchone()
            if existing:
                enqueue_link(con, settings, purpose="restore", email=email)
        return {"message": "如果这个邮箱关联了已验证的购买记录，我们会发送恢复链接，请检查收件箱和垃圾邮件。"}

    @application.post("/api/access/redeem")
    def redeem(payload: RedeemRequest, request: Request):
        check_csrf(request)
        limit("redeem:" + (request.client.host if request.client else "unknown"), 40, 3600)
        with db.transaction() as con:
            token = con.execute("SELECT * FROM recovery_tokens WHERE token_hash=? AND mode=? AND used_at IS NULL AND expires_at>?", (token_hash(payload.token), settings.app_mode, now())).fetchone()
            if not token:
                raise HTTPException(400, "链接已过期或已使用，请重新获取链接，或联系微信客服。")
            if token["purpose"] in {"verify", "manual"}:
                rows = con.execute("SELECT p.* FROM purchases p JOIN orders o ON o.id=p.order_id WHERE p.id=? AND p.revoked_at IS NULL AND o.status='paid' AND o.mode=?", (token["purchase_id"], settings.app_mode)).fetchall()
                if token["purpose"] == "verify" and rows:
                    con.execute("UPDATE purchases SET verified_email=? WHERE id=?", (token["email"], token["purchase_id"]))
            elif token["purpose"] == "restore":
                rows = con.execute("SELECT p.* FROM purchases p JOIN orders o ON o.id=p.order_id WHERE p.verified_email=? AND p.revoked_at IS NULL AND o.status='paid' AND o.mode=? ORDER BY p.created_at DESC", (token["email"], settings.app_mode)).fetchall()
            else:
                raise HTTPException(400, "访问链接无效。")
            if not rows:
                raise HTTPException(400, "这笔购买暂不可用，请联系微信客服。")
            # Replaces only this browser's session, preserving other devices.
            raw, sid, csrf = sessions.replace(con, request.state.sid, settings.session_days)
            for purchase in rows:
                con.execute("INSERT OR IGNORE INTO session_purchases(session_id,purchase_id) VALUES(?,?)", (sid, purchase["id"]))
            con.execute("UPDATE recovery_tokens SET used_at=? WHERE token_hash=?", (now(), token["token_hash"]))
            audit(con, "email_verified" if token["purpose"] == "verify" else "access_restored")
        request.state.new_cookie = raw
        collection = catalog.get(rows[0]["collection_id"], rows[0]["version"])
        return {"message": "已恢复访问，可以在当前浏览器查看已购买的合集。", "collection_slug": collection["slug"]}

    @application.get("/media/{collection_id}/{version}/{item_id}")
    def media(collection_id: str, version: str, item_id: str, request: Request, download: bool = False,
              size: Size | None = None):
        collection = catalog.get(collection_id, version)
        if not collection:
            raise HTTPException(404, "未找到这张图片。")
        found = next(((index, item) for index, item in enumerate(collection["items"]) if item["id"] == item_id), None)
        if found is None:
            raise HTTPException(404, "未找到这张图片。")
        index, item = found
        purchased = mine(request, collection_id).of(version).posts
        if not purchased and not creators.visible(collection["status"], settings.app_mode):
            raise HTTPException(404, "未找到这张图片。")
        if index >= collection["preview_count"] and not purchased:
            with db.connection() as con:
                marked, _ = pages.previews(pages.load(con, collection))
            if item_id not in marked:   # the admin may mark pictures of a locked post as previews
                raise HTTPException(403, "购买合集后即可查看这张图片。")
        try:
            path = catalog.checked_file(item)
        except (FileNotFoundError, ValueError):
            raise HTTPException(410, "图片暂不可用，请联系微信客服。") from None
        # Downloads stay no-store; only images shown in the page are cached.
        headers = {} if download else cache_for_a_year(public=index < collection["preview_count"])
        copy = variants.get(item["sha256"], size, path.read_bytes) if size and not download else None
        if copy:
            return FileResponse(copy, media_type="image/webp", headers=headers)
        if path.suffix.lower() == ".svg":
            headers["Content-Security-Policy"] = "sandbox; default-src 'none'; style-src 'unsafe-inline'"
        return FileResponse(path, filename=path.name if download else None, headers=headers)

    @application.get("/files/{collection_id}/{version}/download")
    def download_collection(collection_id: str, version: str, request: Request):
        if not mine(request, collection_id).of(version).posts:
            raise HTTPException(403, "购买合集后即可下载。")
        limit("zip:" + request.state.sid, 15, 3600)
        collection = catalog.get(collection_id, version)
        if not collection:
            raise HTTPException(404, "未找到这个合集。")
        temp = tempfile.NamedTemporaryFile(prefix="paiddrive-", suffix=".zip", delete=False)
        archive_path = Path(temp.name)
        temp.close()
        try:
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_STORED) as archive:
                for index, item in enumerate(collection["items"]):
                    source = catalog.checked_file(item)
                    archive.write(source, arcname=f"{index+1:02d}-{item['id']}{source.suffix.lower()}")
        except (OSError, ValueError):
            archive_path.unlink(missing_ok=True)
            raise HTTPException(410, "合集暂不可用，请联系微信客服。") from None
        return FileResponse(archive_path, media_type="application/zip", filename=f"{collection['slug']}-{version}.zip", background=BackgroundTask(archive_path.unlink, missing_ok=True))

    @application.get("/page-media/{media_id}")
    def page_media(media_id: str, request: Request, size: Size | None = None):
        """Images uploaded in the editor. Private ones (the contact QR) need a purchase."""
        with db.connection() as con:
            row = con.execute("SELECT collection_id,kind,mime FROM page_media WHERE id=?", (media_id,)).fetchone()
        if not row:
            raise HTTPException(404, "未找到这张图片。")
        if row["kind"] == "private":
            collection = catalog.get(row["collection_id"])
            with db.connection() as con:
                content = pages.load(con, collection) if collection else {"posts": [], "contact": {}}
                held = unlocked(con, request.state.sid, row["collection_id"], settings.app_mode)
            _, marked = pages.previews(content)
            if media_id == content["contact"].get("qr"):
                allowed = held.wechat                  # the WeChat card is level 2 only
            else:
                allowed = held.posts or media_id in marked   # paid posts, or a preview anyone may see
            if not allowed:
                raise HTTPException(403, "购买后即可查看。")
        return send_page_media(media_id, size, public=row["kind"] == "public")

    def send_page_media(media_id, size, public):
        """The picture itself. Whoever calls this has checked that it may be seen."""
        def picture():
            with db.connection() as con:
                return pages.picture(con, media_id)

        # Uploads are never rewritten in place, so the media id names fixed bytes.
        headers = cache_for_a_year(public=public)
        copy = variants.get("page-" + media_id, size, lambda: picture()[0]) if size else None
        if copy:
            return FileResponse(copy, media_type="image/webp", headers=headers)
        data, mime = picture()
        return Response(data, media_type=mime,
                        headers={**headers, "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'"})

    def converted_video(video_id):
        video = videos.get(video_id)
        if not video or video["status"] != "ready":
            raise HTTPException(404, "未找到这个视频。")
        if not videos.file(video_id).is_file():
            raise HTTPException(410, "视频暂不可用，请联系微信客服。")
        return video

    def video_unlocked(con, video, sid):
        return video["kind"] == "public" or unlocked(con, sid, video["collection_id"], settings.app_mode).posts

    @application.get("/video/{video_id}")
    def video_file(video_id: str, request: Request, download: bool = False, token: str | None = None):
        """The video itself, whole or in pieces (Range), for playing and for downloading."""
        video = converted_video(video_id)
        with db.connection() as con:
            by_link = bool(token) and len(token) <= 128 and video_link_valid(con, settings.app_mode, token, video)
            if not by_link and not video_unlocked(con, video, request.state.sid):
                raise HTTPException(403, "链接已过期，请回到原页面重新获取。" if token else "购买后即可观看。")
        download = download or by_link
        return FileResponse(videos.file(video_id), media_type="video/mp4", filename=f"video-{video_id[:8]}.mp4" if download else None,
                            headers={} if download else cache_for_a_year(public=video["kind"] == "public"))

    @application.get("/video/{video_id}/poster")
    def video_poster(video_id: str, request: Request, size: Size | None = None, v: str | None = None):
        video = converted_video(video_id)
        with db.connection() as con:
            allowed = video_unlocked(con, video, request.state.sid)
            if not allowed:   # the admin may show a locked video's poster as a preview
                collection = catalog.get(video["collection_id"])
                allowed = bool(collection) and video_id in pages.previews(pages.load(con, collection))[1]
        if not allowed:
            raise HTTPException(403, "购买后即可查看。")
        # `v` names one picture for good. After the admin switches covers an old address gets today's, uncached.
        return poster_response(video, size, cache_for_a_year(public=video["kind"] == "public") if v == cover_address(video) else {})

    def cover_address(video) -> str:
        cover = cover_number(video)
        return "blur" if cover is None else str(cover)

    def poster_response(video, size, headers):
        poster = videos.visible_poster(video)
        copy = variants.get(f"video-{video['id']}-{cover_address(video)}", size, poster.read_bytes) if size else None
        return FileResponse(copy or poster, media_type="image/webp" if copy else "image/jpeg", headers=headers)

    @application.post("/api/videos/{video_id}/link")
    def video_link(video_id: str, request: Request):
        """A buyer's download link that works in another browser for 30 minutes (see issue_video_link)."""
        check_csrf(request)
        limit("video-link:" + request.state.sid, 60, 3600)
        video = converted_video(video_id)
        held = mine(request, video["collection_id"])
        if not held.posts:
            raise HTTPException(403, "购买后即可下载。")
        with db.transaction() as con:
            token = issue_video_link(con, settings.app_mode, held.purchase["id"] if held.purchase else None, video_id, VIDEO_LINK_SECONDS)
        return {"url": f"{settings.app_url}/video/{video_id}?token={token}", "minutes": VIDEO_LINK_SECONDS // 60}

    chat_desk = companion_public.register(application, site=chat_site, check_csrf=check_csrf, send_picture=lambda media_id, size: send_page_media(media_id, size, public=False))
    account_web.register(application, settings=settings, db=db, catalog=catalog, limit=limit, check_csrf=check_csrf, chat=chat_desk, phones=phones, html=STATIC / "account.html")
    subscription_web.register(application, settings=settings, db=db, catalog=catalog, gateway=gateway, limit=limit, check_csrf=check_csrf, settle_if_paid=settle_if_paid, shown_variant=shown_variant)
    admin_web.register(application, settings=settings, db=db, catalog=catalog, variants=variants, videos=videos,
                       converted_video=converted_video, poster_response=poster_response, limit=limit,
                       check_origin=check_origin, chat_site=chat_site, check_order=check_order, phones=phones)

    @application.get("/payment/done", include_in_schema=False)
    def payment_done():
        """Where Alipay's tab ends up after a message pack. It cannot know the chat's address, so it only says so."""
        return HTMLResponse('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                            '<meta name="robots" content="noindex"><title>付款已提交</title><link rel="stylesheet" href="/assets/app.css">'
                            '<div class="phone"><section class="return-recovery"><h1>付款已提交</h1><p>可以关闭这个页面，回到刚才的页面。付款确认后会自动到账。</p></section></div>')

    @application.get("/support-qr")
    def support_qr(download: bool = False):
        path = settings.support_qr_path or STATIC / "support-placeholder.svg"
        return FileResponse(path, filename=path.name if download else None,
                            headers={"Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'"})

    @application.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return PlainTextResponse("", status_code=204)

    @application.get("/c/{slug}/chat", include_in_schema=False)
    def chat_page(slug: str):
        """The AI chat for fans. No analytics from outside here: what is said in it is private."""
        return FileResponse(STATIC / "companion_chat.html", media_type="text/html", headers={"X-Robots-Tag": "noindex, nofollow"})

    @application.get("/")
    def front(request: Request, preview: str = ""):
        return social_home(request, preview[:100]) or page()

    @application.get("/c/{slug}")
    @application.get("/payment/return")
    @application.get("/recover")
    @application.get("/verify-email")
    def page():
        return FileResponse(STATIC / "index.html", media_type="text/html")

    application.mount("/assets", StaticFiles(directory=STATIC), name="assets")
    return application


app = create_app()
