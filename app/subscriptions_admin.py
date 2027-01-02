"""Portal routes of the 「订阅」 tab: the plans, who has one, and what the AI costs."""
from typing import Annotated

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from . import account_words, accounts, chat_terms, companion_visitors as visitors, creators, direct_people as people, model_usage, subscriptions
from .access import audit


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Switch(Form):
    on: bool


class Order(Form):
    ids: list[str]


class Search(Form):
    q: str = Field(default="", max_length=100)
    offset: int = Field(default=0, ge=0)


class Gift(Form):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")   # chosen by the browser, as for payouts
    user_id: str = Field(max_length=64)
    plan_id: str = Field(max_length=64)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


_LABELS = {"name": "名称需要 1 到 20 个字。", "creator_id": "请选择UP主。", "days": "天数需要是 1 到 3660 的整数。", "price_cents": "价格需要在 0.01 元到 100 万元之间。",
           "original_cents": "原价不正确，不需要时请留空。", "features": "请至少勾选一项包含的内容。", "daily_replies": "每天的回复条数需要是 0 到 1000 的整数。",
           "badge": "角标最多 12 个字。", "note": "说明最多 120 个字。", "button": "按钮文字需要 1 到 16 个字。"}


def checked(body: dict) -> subscriptions.Plan:
    """What is wrong, in words the admin can act on."""
    try:
        return subscriptions.Plan(**body)
    except ValidationError as error:
        first = error.errors()[0]
        raise HTTPException(422, _LABELS.get(first["loc"][0]) if first["loc"] else str(first["ctx"]["error"])) from None


def register(application, *, base, settings, db, current_admin):
    base += "/api/subscriptions"

    def overview(con) -> dict:
        switches = subscriptions.switches(con)
        return {"plans": subscriptions.plans(con), "templates": subscriptions.TEMPLATES, "features": subscriptions.FEATURES, "accounts_open": account_words.is_open(con), "cost": model_usage.report(con), "outdated": chat_terms.behind(con),
                "creators": [{"id": c["id"], "name": c["name"], "slug": c["slug"], "subscribing": switches[c["id"]][0], "wechat_alone": switches[c["id"]][1], "offers": len(subscriptions.on_sale(con, c["id"]))} for c in creators.listing(con, settings.app_mode) if c["status"] != "removed"]}

    def change(request, event, reference, work, refused=(404, "没有找到，可能已经变了，请刷新。")):
        """One change in one transaction, with who made it. ``work`` answers False when it could not be done."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            try:
                if work(con) is False:
                    raise HTTPException(*refused)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            audit(con, event, f"{reference} by {session['username']}")
            return overview(con)

    @application.get(base, include_in_schema=False)
    def get_plans(request: Request):
        current_admin(request)
        with db.connection() as con:
            return overview(con)

    @application.post(base + "/plans", include_in_schema=False)
    def add_plan(payload: dict, request: Request):
        current_admin(request, write=True)
        plan = checked(payload)
        return change(request, "plan_added", plan.name, lambda con: subscriptions.add(con, plan))

    @application.put(base + "/plans/order", include_in_schema=False)
    def order_plans(payload: Order, request: Request):
        return change(request, "plans_reordered", "", lambda con: subscriptions.reorder(con, payload.ids), (409, "列表已有变化，请刷新后再调整顺序。"))

    @application.put(base + "/plans/{plan_id}", include_in_schema=False)
    def change_plan(plan_id: str, payload: dict, request: Request):
        current_admin(request, write=True)
        plan = checked(payload)
        return change(request, "plan_changed", plan_id, lambda con: subscriptions.change(con, plan_id, plan))

    @application.put(base + "/plans/{plan_id}/sale", include_in_schema=False)
    def switch_plan(plan_id: str, payload: Switch, request: Request):
        return change(request, "plan_on_sale" if payload.on else "plan_off_sale", plan_id, lambda con: subscriptions.sell(con, plan_id, payload.on))

    @application.delete(base + "/plans/{plan_id}", include_in_schema=False)
    def delete_plan(plan_id: str, request: Request):
        return change(request, "plan_deleted", plan_id, lambda con: subscriptions.delete(con, plan_id), (409, "已经有人下单的套餐不能删除，请改为下架。"))

    @application.put(base + "/pages/{creator_id}", include_in_schema=False)
    def switch_page(creator_id: str, payload: Switch, request: Request):
        """Her page sells by subscription, or as before."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            try:
                if not subscriptions.switch_page(con, creator_id, payload.on):
                    raise HTTPException(404, "未找到这位UP主。")
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
            audit(con, "page_subscribing" if payload.on else "page_selling_once", f"{creator_id} by {session['username']}")
            return overview(con)

    @application.put(base + "/pages/{creator_id}/wechat", include_in_schema=False)
    def switch_wechat(creator_id: str, payload: Switch, request: Request):
        """Her WeChat sold by itself, or only in plans that include it."""
        return change(request, "wechat_alone" if payload.on else "wechat_in_plans_only", creator_id, lambda con: subscriptions.switch_wechat(con, creator_id, payload.on))

    @application.put(base + "/rates", include_in_schema=False)
    def set_rates(payload: model_usage.Rates, request: Request):
        return change(request, "model_rates", "", lambda con: model_usage.set_rates(con, payload))

    @application.post(base + "/search", include_in_schema=False)
    def search_subscriptions(payload: Search, request: Request):
        current_admin(request, write=True)
        with db.connection() as con:
            return {**subscriptions.search(con, settings.app_mode, payload.q, payload.offset), "given": subscriptions.given(con, settings.app_mode, payload.q)}

    @application.post(base + "/given", include_in_schema=False)
    def give_plan(payload: Gift, request: Request):
        """Opens a plan for someone without a payment. It is no income and no sale."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            user, plan = accounts.get(con, payload.user_id), subscriptions.get_plan(con, payload.plan_id)
            if not user or not plan:
                raise HTTPException(404, "没有找到，可能已经变了，请刷新。")
            person = visitors.of_user(con, user["id"])
            if "companion" in plan["features"] and person and person["underage"]:
                raise HTTPException(409, "AI 聊天只对成年人开放，不能为这个用户开通包含它的套餐。")
            if subscriptions.PERSON in plan["features"] and people.is_minor(con, user["id"]):
                raise HTTPException(409, "真人聊天只对成年人开放，不能为这个用户开通包含它的套餐。")
            subscriptions.give(con, settings.app_mode, payload.id, user["id"], plan, payload.reason, session["username"])
            audit(con, "plan_given", f"{user['id']} {plan['id']} by {session['username']}")
            return {}

    @application.put(base + "/given/{given_id}/revoked", include_in_schema=False)
    def take_plan_back(given_id: str, payload: Switch, request: Request):
        return change(request, "given_plan_ended" if payload.on else "given_plan_restored", given_id, lambda con: subscriptions.take_back(con, given_id, payload.on))

    @application.put(base + "/orders/{order_id}/revoked", include_in_schema=False)
    def revoke_subscription(order_id: str, payload: Switch, request: Request):
        """Ends it now, or takes that back. Money is returned outside the site, by customer service."""
        return change(request, "subscription_revoked" if payload.on else "subscription_restored", order_id, lambda con: subscriptions.revoke(con, order_id, payload.on))
