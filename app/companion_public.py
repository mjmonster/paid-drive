"""「AI 分身」 for real fans: the public routes. The conversation itself is app/companion_talks.py; here is who a fan is.

A fan is a phone with a cookie of its own (app/companion_visitors.py). They reach their own chats, orders and memories and
nobody else's, only while the uploader is open to fans, and talk or pay only after accepting today's terms.
"""
from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from . import account_words, chat_terms, companion, companion_fans as fans, companion_intro as intros, companion_look as looks, companion_rules as rules, companion_stats as stats, companion_talks as talks, companion_visitors as visitors, creators, page as pages

BASE = "/api/companion"
COOKIE_SECONDS = 400 * 86400   # the longest a browser keeps one
# (most, seconds) for one visitor and for one address. Many phones share an address, so that one is only a ceiling.
LIMITS = {"talk": ((20, 60), (3000, 3600)), "order": ((30, 3600), (600, 3600)), "refresh": ((60, 60), (3000, 60)), "event": ((120, 60), (3000, 60))}
TRIAL_PER_ADDRESS = (200, 86400)   # free messages: a new cookie is a new visitor, so the address has to count


class AgreeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int


class MoveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=20, max_length=100)


class SeenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str = Field(max_length=100)


def address(request) -> str:
    return request.client.host if request.client else "unknown"


class FanDesk(talks.Desk):
    media = "/page-media"      # only for the customer-service code, which is public
    for_fans = True

    def __init__(self, site, check_csrf):
        self.site, self.check_csrf = site, check_csrf
        self.live = site.app_mode == "live"
        self.cookie = "paiddrive_chat_live" if self.live else "paiddrive_chat_demo"

    def keep(self, response, cookie):
        response.set_cookie(self.cookie, cookie, max_age=COOKIE_SECONDS, secure=self.live, httponly=True, samesite="lax", path="/")

    def drop(self, response):
        response.delete_cookie(self.cookie, secure=self.live, httponly=True, samesite="lax", path="/")

    def recognise(self, request):
        """Never someone else's chat: with a login only the account's, without one only a chat that no account has."""
        with self.site.db.connection() as con:
            visitor = visitors.recognise(con, request.cookies.get(self.cookie, ""))
        return visitor if visitor and visitor["user_id"] == request.state.user else None

    def check_login(self, request):
        with self.site.db.connection() as con:
            if account_words.login_required(con, request.state.user):
                raise HTTPException(401, "请先登录，再和她聊天。")

    def caller(self, request, write=False):
        if write:
            self.check_csrf(request)
        self.check_login(request)
        visitor = self.recognise(request)
        if not visitor:
            raise HTTPException(404, "没有找到你的聊天，请刷新页面。")
        return visitor

    def arrive(self, request, response):
        self.check_csrf(request)
        self.check_login(request)
        self.site.limit("chat-enter:" + address(request), 1200, 3600)
        visitor = self.recognise(request)
        if not visitor:
            self.site.limit("chat-new:" + address(request), 600, 3600)
            with self.site.db.transaction() as con:
                cookie, visitor = visitors.arrive(con, request.state.user)
            self.keep(response, cookie)
        return visitor

    def spend(self, request, caller, what):
        mine, shared = LIMITS[what]
        self.site.limit(f"chat-{what}:" + caller["id"], *mine)
        self.site.limit(f"chat-{what}-ip:" + address(request), *shared)

    def spend_trial(self, request):
        self.site.limit("chat-trial:" + address(request), *TRIAL_PER_ADDRESS)

    def owns(self, fan, caller):
        return fan["visitor"] == caller["id"]

    def account(self, caller):
        return caller["user_id"]

    def known(self, con, creator_id, caller):
        return fans.met(con, creator_id, caller["id"])

    def meet(self, con, creator_id, caller):
        return fans.add(con, creator_id, caller["id"][:20], on_trial=True, visitor=caller["id"], underage=caller["underage"])

    def shut(self, con, collection):
        return not creators.chat_on(con, collection["id"]) or companion.stage(con, collection["id"]) != "public" or not creators.visible(collection["status"], self.site.app_mode)

    def closed(self, con, collection):
        return None if self.site.open_to_fans(con, collection) else talks.RESTING

    def agreed(self, con, caller):
        version = chat_terms.confirmed(con)
        return bool(version) and visitors.get(con, caller["id"])["agreed_to"] == version

    def underage(self, con, fan):
        visitors.set_underage(con, fan["visitor"], 1)


def entrance(site, con, collection) -> dict | None:
    """What her page needs to lead to the chat: the button and the small box. None while she is not open to fans."""
    if not site.open_to_fans(con, collection):
        return None
    page = pages.load(con, collection)
    return {"name": rules.name_of(page), "avatar": page["profile"].get("avatar"), "cover": page["cover"].get("image"), "box": looks.load(con, collection["id"])["box"],
            "gradients": looks.gradients(), "free": companion.tuning(con, collection["id"])["trial_rounds"]}


def register(application, *, site, check_csrf, send_picture):
    db, catalog = site.db, site.catalog

    def collection_for(slug):
        collection = catalog.for_slug(slug) if slug else None
        if not collection:
            raise HTTPException(404, "未找到这个主页。")
        return collection

    desk = FanDesk(site, check_csrf)
    talks.serve(application, BASE, desk, site, collection_for)

    @application.get(BASE + "/session", include_in_schema=False)
    def chat_session(request: Request):
        """The token this page needs for everything else. The middleware has made the browser session."""
        return {"csrf_token": request.state.csrf}

    @application.post(BASE + "/seen", include_in_schema=False, status_code=204)
    def entrance_seen(payload: SeenRequest, request: Request):
        check_csrf(request)
        site.limit("chat-seen:" + address(request), 600, 60)
        collection = collection_for(payload.slug)
        with db.transaction() as con:
            if site.open_to_fans(con, collection):
                stats.passed_by(con, site.app_mode, collection["id"], request.state.sid)
        return Response(status_code=204)

    @application.post(BASE + "/agree", include_in_schema=False)
    def agree(payload: AgreeRequest, request: Request):
        """Kept with the time, for exactly the terms that were shown."""
        visitor = desk.caller(request, write=True)
        with db.transaction() as con:
            if payload.version != chat_terms.confirmed(con):
                raise HTTPException(409, "协议已经更新，请刷新页面后再看一遍。")
            visitors.agree(con, visitor["id"], payload.version)
        return {"ok": True}

    @application.post(BASE + "/move", include_in_schema=False)
    def move_here(payload: MoveRequest, request: Request, response: Response):
        """Customer service's link was opened on this phone."""
        check_csrf(request)
        site.limit("chat-move:" + address(request), 30, 3600)
        here = desk.recognise(request)
        with db.transaction() as con:
            try:
                cookie = visitors.take_link(con, payload.code, here, request.state.user)
            except visitors.Owned:
                raise HTTPException(409, "这段聊天已经在一个账号里了，请登录那个账号。") from None
        if not cookie:
            raise HTTPException(400, "这个链接已经用过或过期了，请联系客服重新发一个。")
        desk.keep(response, cookie)
        return {"ok": True}

    @application.get(BASE + "/media/{media_id}", include_in_schema=False)
    def chat_picture(media_id: str, request: Request, size: str | None = None):
        """A picture used by the chat of an uploader who is open to fans, and no other upload."""
        with db.connection() as con:
            row = con.execute("SELECT collection_id FROM page_media WHERE id=?", (media_id,)).fetchone()
            collection = row and catalog.get(row["collection_id"])
            allowed = False
            if collection and site.open_to_fans(con, collection):
                page, look = pages.load(con, collection), looks.load(con, collection["id"])
                intro = intros.load(con, collection["id"], page)
                allowed = media_id in {page["profile"].get("avatar"), page["cover"].get("image"), intro["media"], intro["picture"] if intro["show"] == "picture" else None,
                                       *(look[part]["media"] for part in ("background", "box") if look[part]["source"] == "upload")}
        if not allowed:
            raise HTTPException(404, "未找到这张图片。")
        return send_picture(media_id, size if size in ("avatar", "thumb", "display") else None)

    return desk
