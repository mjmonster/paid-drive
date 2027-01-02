"""Subscriptions for customers: what is on offer, and paying for it. Always with an account."""
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import account_words, companion_visitors as visitors, creators, direct_people as people, order_clients, subscriptions

BASE = "/api/subscriptions"


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_id: str = Field(max_length=64)
    slug: str | None = Field(default=None, max_length=100)   # the page it is bought on, for the statistics


def register(application, *, settings, db, catalog, gateway, limit, check_csrf, settle_if_paid, shown_variant):
    mode = settings.app_mode

    def user_of(request) -> str:
        if not request.state.user:
            raise HTTPException(401, "请先登录，再订阅。")
        return request.state.user

    def shown(order) -> dict:
        """The signed cashier address only while there is something to pay."""
        pending = order["status"] == "pending"
        return {**{key: order[key] for key in ("id", "reference", "status", "name", "days", "amount_cents", "starts_at", "expires_at")},
                "pay_url": gateway.pay_url(order["reference"], order["amount_cents"], order["name"], "/payment/done") if pending and mode == "live" else None}

    @application.get(BASE, include_in_schema=False)
    def offers(request: Request, slug: str | None = None):
        """The plans for this uploader's page, and what this account has. Without one: the plans for all uploaders."""
        collection = catalog.for_slug(slug) if slug else None
        if slug and not collection:
            raise HTTPException(404, "未找到这个主页。")
        with db.connection() as con:
            her = collection["id"] if collection else None
            sold = account_words.is_open(con) and (not collection or creators.visible(collection["status"], mode))
            return {"plans": subscriptions.on_sale(con, her, request.state.user) if sold else [],
                    "mine": [subscriptions.brief(s) for s in (subscriptions.of_user(con, mode, request.state.user) if request.state.user else []) if s["creator_id"] in (None, her)]}

    @application.post(BASE, include_in_schema=False)
    async def subscribe(payload: Choice, request: Request):
        """Demo: paid at once, no money. Live: an open order for the same plan is used again, after asking ZPay whether it was paid."""
        check_csrf(request)
        user_id = user_of(request)
        limit("subscribe:" + user_id, 30, 3600)
        with db.transaction() as con:
            plan = subscriptions.get_plan(con, payload.plan_id)
            if not plan or not subscriptions.may_buy(con, plan, user_id) or not account_words.is_open(con):
                raise HTTPException(409, "这个套餐已经下架，请刷新页面。")
            person = visitors.of_user(con, user_id)
            if "companion" in plan["features"] and person and person["underage"]:
                raise HTTPException(409, "AI 聊天只对成年人开放，不能购买包含它的套餐。")
            if subscriptions.PERSON in plan["features"] and people.is_minor(con, user_id):
                raise HTTPException(409, "真人聊天只对成年人开放，不能购买包含它的套餐。")
            before = subscriptions.waiting(con, mode, user_id, plan)
            page = catalog.for_slug(payload.slug) if payload.slug else None
            if page and plan["creator_id"] not in (None, page["id"]):
                page = None   # not a plan of that page
            order = before or subscriptions.place(con, mode, user_id, plan, page and page["id"], shown_variant(con, page, request.state.sid) if page else None)
            order_clients.remember(con, mode, order["reference"], request)
        if mode != "live":
            subscriptions.settle(db, order["id"], "demo-" + order["id"])
        elif before:
            await settle_if_paid(order)
        return state(order["id"])

    def state(order_id) -> dict:
        with db.connection() as con:
            return shown(subscriptions.get(con, order_id))

    @application.post(BASE + "/{order_id}/refresh", include_in_schema=False)
    async def refresh(order_id: str, request: Request):
        check_csrf(request)
        user_id = user_of(request)
        limit("subscription-refresh:" + user_id, 60, 60)
        with db.connection() as con:
            order = subscriptions.get(con, order_id)
        if not order or order["user_id"] != user_id or order["mode"] != mode:
            raise HTTPException(404, "未找到这笔订单。")
        if order["status"] == "pending" and mode == "live":
            await settle_if_paid(order)
        return state(order_id)
