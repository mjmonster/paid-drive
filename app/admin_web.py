"""The admin portal: login and the inline page editor.

Every route lives under ``settings.admin_path`` (an unguessable segment from
.env); with no ADMIN_PATH nothing here is registered and the portal does not
exist. The admin cookie is scoped to that path, so browsers never send it to
the public site, and buyer sessions grant nothing here.
"""
import asyncio
import hmac
from pathlib import Path
from typing import Literal
import uuid

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import auth, bpage, companion, creators, earnings, experiments, page as pages, stats, videos as video_rules
from .access import audit, now
from .chat_model import ModelError
from .variants import Size
from .videos import VideoError

ADMIN_STATIC = Path(__file__).resolve().parent / "admin_static"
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


class CoverSwitch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    show: bool


class PayoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    creator_id: str = Field(max_length=100)
    amount_cents: int = Field(strict=True, gt=0, le=10**11)
    note: str = Field(default="", max_length=200)


class Persona(BaseModel):
    """Limits are companion.FIELDS, checked there so the admin reads one kind of message."""
    model_config = ConfigDict(extra="forbid")
    personality: str
    style: str
    facts: str
    topics: str
    avoid: str
    samples: str


class PersonaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    persona: Persona


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=companion.MAX_MESSAGE)


class ChatRequest(BaseModel):
    """The browser keeps the test conversation and sends the latest part of it; nothing is stored."""
    model_config = ConfigDict(extra="forbid")
    messages: list[ChatMessage] = Field(min_length=1, max_length=companion.MAX_TURNS)

    @field_validator("messages")
    @classmethod
    def fan_spoke_last(cls, messages):
        if messages[-1].role != "user":
            raise ValueError("the last message must be the fan's")
        return messages


class CreatorOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str]


def register(application, *, settings, db, catalog, variants, videos, companion_model, converted_video, poster_response,
             limit, check_origin):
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

    @application.get(base + "/settlements.js", include_in_schema=False)
    def settlements_js():
        return static("settlements.js", "text/javascript")

    @application.get(base + "/stats.js", include_in_schema=False)
    def stats_js():
        return static("stats.js", "text/javascript")

    @application.get(base + "/companion.js", include_in_schema=False)
    def companion_js():
        return static("companion.js", "text/javascript")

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
        current_admin(request)
        collection = collection_for(slug)
        with db.connection() as con:
            content = pages.load(con, collection)
            count = pages.payer_count(con, collection["id"], settings.app_mode)
            peers = creators.row(con, settings.app_mode, collection["id"])
        items = [{"id": item["id"], "title": item["title"], "width": item["width"], "height": item["height"],
                  "is_preview": index < collection["preview_count"],
                  "url": f"{base}/api/items/{collection['id']}/{collection['version']}/{item['id']}"}
                 for index, item in enumerate(collection["items"])]
        return {"content": content, "payer_count": count, "mode": settings.app_mode, "peers": peers,
                "collection": {"id": collection["id"], "slug": collection["slug"], "version": collection["version"],
                               "status": collection["status"], "public": creators.visible(collection["status"], settings.app_mode),
                               "title": collection["title"], "currency": collection["currency"],
                               "preview_count": collection["preview_count"], "items": items},
                "videos": video_states(collection["id"]), "video_limits": video_rules.LIMITS, "collections": choices()}

    @application.get(base + "/api/creators", include_in_schema=False)
    def list_creators(request: Request):
        current_admin(request)
        with db.connection() as con:
            return {"creators": creators.listing(con, settings.app_mode), "mode": settings.app_mode}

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
            return {"creators": creators.listing(con, settings.app_mode)}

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
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            audit(con, "creator_changed", f"{creator_id} {payload.status or ''} {payload.slug or ''} by {session['username']}")
            return {"creators": creators.listing(con, settings.app_mode)}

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
            return {"mode": settings.app_mode, "pages": choices, **stats.report(con, settings.app_mode, days, page)}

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

    @application.get(base + "/api/companion", include_in_schema=False)
    def get_companion(request: Request, slug: str | None = None):
        current_admin(request)
        collection = collection_for(slug)
        with db.connection() as con:
            persona = companion.load(con, collection["id"])
            return {"saved": persona is not None, "persona": persona or companion.starter(pages.load(con, collection)),
                    "model": companion_model.name}

    @application.put(base + "/api/companion", include_in_schema=False)
    def put_companion(payload: PersonaRequest, request: Request, slug: str | None = None):
        session = current_admin(request, write=True)
        collection = collection_for(slug)
        with db.transaction() as con:
            try:
                clean = companion.validate(payload.persona.model_dump(), pages.load(con, collection))
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            companion.store(con, collection["id"], clean)
            audit(con, "persona_edited", f"{collection['id']} by {session['username']}")
        return {"saved": True, "persona": clean, "model": companion_model.name}

    @application.post(base + "/api/companion/chat", include_in_schema=False)
    async def try_companion(payload: ChatRequest, request: Request, slug: str | None = None):
        """One test reply from the saved persona. Admin only: see app/companion.py before adding a public route."""
        session = current_admin(request, write=True)
        collection = collection_for(slug)
        if not companion_model.name:
            raise HTTPException(503, "还没有配置 AI 模型（COMPANION_API_URL、COMPANION_API_KEY、COMPANION_MODEL）。")
        with db.connection() as con:
            persona, page = companion.load(con, collection["id"]), pages.load(con, collection)
        if not persona:
            raise HTTPException(409, "请先保存人设，再开始聊天。")
        limit("companion:" + session["username"], 300, 3600)   # each reply costs money
        try:
            return await companion.reply(companion_model, persona, page, [m.model_dump() for m in payload.messages])
        except ModelError as error:
            raise HTTPException(502, str(error)) from None

    @application.put(base + "/api/page", include_in_schema=False)
    def put_page(payload: PageRequest, request: Request, slug: str | None = None):
        session = current_admin(request, write=True)
        collection = collection_for(slug)
        with db.transaction() as con:
            try:
                clean = pages.validate(payload.content, collection, pages.media_kinds(con, collection["id"]),
                                       videos.kinds(con, collection["id"]))
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            if clean["price_cents"] is None and creators.status(con, collection["id"]) == "active":
                raise HTTPException(422, "已启用的主页必须有价格。要清空价格，请先在「UP主」里停用。")
            pages.store(con, collection["id"], clean)
            audit(con, "page_edited", f"{collection['id']} by {session['username']}")
        return {"content": clean}

    @application.get(base + "/api/ab", include_in_schema=False)
    def get_ab(request: Request, slug: str | None = None):
        """The page's A/B test settings and its page B (seeded on first open)."""
        current_admin(request)
        collection = collection_for(slug)
        with db.connection() as con:
            content = bpage.load(con, collection, pages.price_cents(con, collection))
            experiment = experiments.settings(con, settings.app_mode, collection["id"])
        return {"experiment": experiment, "content": content, "mode": settings.app_mode,
                "collection": {"id": collection["id"], "slug": collection["slug"], "title": collection["title"]},
                "collections": choices()}

    @application.put(base + "/api/ab", include_in_schema=False)
    def put_ab(payload: AbRequest, request: Request, slug: str | None = None):
        session = current_admin(request, write=True)
        collection = collection_for(slug)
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
        current_admin(request)
        collection = collection_for(slug)
        with db.connection() as con:
            offers = bpage.load(con, collection, pages.price_cents(con, collection))["offers"]
            report = stats.ab_report(con, settings.app_mode, collection["id"], offers, days)
            experiment = experiments.settings(con, settings.app_mode, collection["id"])
        return {"mode": settings.app_mode, "experiment": experiment, **report}

    @application.post(base + "/api/uploads", include_in_schema=False)
    async def upload(request: Request, slug: str | None = None, kind: str = "public"):
        current_admin(request, write=True)
        limit("admin-upload:" + client_ip(request), 120, 3600)
        if kind not in {"public", "private"}:
            raise HTTPException(422, "图片类型不正确。")
        collection = collection_for(slug)
        data = await request.body()
        if len(data) > pages.MAX_UPLOAD_BYTES:
            raise HTTPException(413, "图片不能超过 5 MB。")
        mime = pages.sniff_image(data)
        if not mime:
            raise HTTPException(415, "只支持 JPG、PNG、WebP 或 GIF 图片。")
        media_id = uuid.uuid4().hex
        with db.transaction() as con:
            con.execute("INSERT INTO page_media(id,collection_id,kind,mime,data,created_at) VALUES(?,?,?,?,?,?)",
                        (media_id, collection["id"], kind, mime, data, now()))
        return {"id": media_id, "kind": kind, "url": f"{base}/api/page-media/{media_id}"}

    @application.post(base + "/api/videos", include_in_schema=False)
    async def upload_video(request: Request, slug: str | None = None, kind: str = "public"):
        """Streams to disk (never held in memory), then queues the conversion."""
        current_admin(request, write=True)
        limit("admin-video:" + client_ip(request), 60, 3600)
        if kind not in {"public", "private"}:
            raise HTTPException(422, "视频类型不正确。")
        collection = collection_for(slug)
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
        current_admin(request)
        return {"videos": video_states(collection_for(slug)["id"])}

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
            row = con.execute("SELECT mime,data FROM page_media WHERE id=?", (media_id,)).fetchone()
        if not row:
            raise HTTPException(404, "未找到这张图片。")
        copy = variants.get("page-" + media_id, size, lambda: row["data"]) if size else None   # same key as the public page
        if copy:
            return FileResponse(copy, media_type="image/webp")
        return Response(row["data"], media_type=row["mime"], headers={"Content-Security-Policy": SANDBOX})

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
