"""Subscriptions: the plans on sale, and who has which until when (Repository: the only module that writes these tables).

A plan is for one uploader or for all of them, opens some features for a number of days, and may bring AI replies for every
day. ZPay takes single payments, so nothing renews by itself. An order keeps a copy of the plan as it was bought: changing
or withdrawing a plan never changes what someone has. Orders have a table of their own, because a paid row in `orders`
means "for good" and counts as an uploader's sale. Functions take an open connection, except ``settle``.
"""
from dataclasses import dataclass
import json
import uuid

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from typing import Annotated

from . import account_words, companion_fans as fans, companion_stats as chat_stats, companion_visitors as visitors, creators, direct_settings, phones, stats
from .access import audit, now, trade_taken
from .payments import new_reference

DAY = 86400
# What a plan can open. A new feature of the site is one line here, and then a tick box on every plan.
PERSON = "person"
FEATURES = {"posts": "付费动态", "companion": "AI 聊天", PERSON: "真人聊天", "wechat": "微信"}
CHATS = {"companion", PERSON}      # what an uploader's chat switch (creators.chat_on) takes away


def _words(longest, shortest=0):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=shortest, max_length=longest)]


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: _words(20, 1)
    creator_id: str | None = Field(max_length=100)                      # None: all uploaders, later ones too
    days: int = Field(strict=True, ge=1, le=3660)
    price_cents: int = Field(strict=True, ge=1, le=100_000_000)
    original_cents: int | None = Field(default=None, strict=True, ge=1, le=100_000_000)   # crossed out beside the price
    features: list[str] = Field(max_length=20)
    daily_replies: int = Field(default=0, strict=True, ge=0, le=1000)
    badge: _words(12) = ""
    note: _words(120) = ""
    button: _words(16, 1) = "订阅"

    @model_validator(mode="after")
    def makes_sense(self):
        if not self.features or not set(self.features) <= set(FEATURES):
            raise ValueError("请至少勾选一项包含的内容。")
        self.features = [name for name in FEATURES if name in self.features]
        if ("companion" in self.features) != (self.daily_replies > 0):
            raise ValueError("包含 AI 聊天时，每天的回复条数至少是 1；不包含时填 0。")
        if self.original_cents is not None and self.original_cents <= self.price_cents:
            raise ValueError("划掉的原价要高于现在的价格。")
        return self


# What the admin's form starts from: never an empty page. The prices are only a start.
TEMPLATES = [Plan(name="内容会员", creator_id=None, days=30, price_cents=1990, features=["posts"], ).model_dump(),
             Plan(name="内容 + AI 会员", creator_id=None, days=30, price_cents=2990, features=["posts", "companion"], daily_replies=50, badge="推荐").model_dump(),
             Plan(name="微信会员", creator_id=None, days=30, price_cents=1990, features=["wechat"]).model_dump(),
             Plan(name="真人聊天会员", creator_id=None, days=30, price_cents=4990, features=["posts", PERSON]).model_dump()]


# ---- plans --------------------------------------------------------------------------

def _includes(features, daily_replies) -> list:
    """In words, for the customer. The agreements leave it to the payment page to say, so it always does."""
    return [FEATURES[name] + (f"，每天 {daily_replies} 条" if name == "companion" else "") for name in features if name in FEATURES]


def _plan(row) -> dict:
    return {**{key: row[key] for key in ("id", "name", "creator_id", "days", "price_cents", "original_cents", "daily_replies", "badge", "note", "button")},
            "features": json.loads(row["features_json"]), "on_sale": bool(row["on_sale"]),
            "includes": _includes(json.loads(row["features_json"]), row["daily_replies"])}


def plans(con) -> list:
    """All of them, in the admin's order."""
    return [{**_plan(r), "ordered": bool(r["ordered"])} for r in con.execute("SELECT p.*,EXISTS(SELECT 1 FROM subscriptions s WHERE s.plan_id=p.id UNION ALL SELECT 1 FROM given_plans g WHERE g.plan_id=p.id) ordered FROM plans p ORDER BY p.position,p.rowid")]


def get_plan(con, plan_id) -> dict | None:
    row = con.execute("SELECT * FROM plans WHERE id=?", (plan_id,)).fetchone()
    return _plan(row) if row else None


def on_sale(con, creator_id, user_id=None) -> list:
    """What her page offers to this account; None as the uploader: only the plans for all. A plan with the chat with a person only to who could use it there.
    ``needs``: what else it takes, to be read before paying."""
    asks = account_words.say(con, "phone_plan") if phones.needed(con, user_id) else None
    return [{**p, **({"needs": asks} if asks and PERSON in p["features"] else {})} for p in map(_plan, con.execute("SELECT * FROM plans WHERE on_sale=1 AND (creator_id IS NULL OR creator_id=?) ORDER BY position,rowid", (creator_id,)))
            if _can_be_used(con, p, user_id, creator_id)]


def may_buy(con, plan, user_id) -> bool:
    return plan["on_sale"] and _can_be_used(con, plan, user_id, plan["creator_id"])


def _can_be_used(con, plan, user_id, creator_id) -> bool:
    """Nobody pays for a chat they cannot open: hers is switched off, or the one with a person is not there for them."""
    if creator_id and CHATS & set(plan["features"]) and not creators.chat_on(con, creator_id):
        return False
    return PERSON not in plan["features"] or direct_settings.sold_to(con, user_id, creator_id)


def nothing_to_sell(con, creator_id) -> bool:
    """Her page sells her posts by subscription, and no plan with them is on offer there."""
    return subscribing(con, creator_id) and not any("posts" in plan["features"] for plan in on_sale(con, creator_id))


def holders(con, mode, feature, creator_id) -> int:
    """How many accounts have this feature for this uploader now."""
    return con.execute(f"SELECT COUNT(DISTINCT s.user_id) FROM {_HELD} s,json_each(s.features_json) f WHERE {_VALID} AND s.starts_at<=? AND f.value=? AND (s.creator_id IS NULL OR s.creator_id=?)",
                       (mode, now(), now(), feature, creator_id)).fetchone()[0]


def _known_creator(con, plan):
    if plan.creator_id and not con.execute("SELECT 1 FROM creators WHERE id=?", (plan.creator_id,)).fetchone():
        raise ValueError("未找到这位UP主。")


# ---- pages that sell by subscription -----------------------------------------------------

def subscribing(con, creator_id) -> bool:
    """Whether her posts are sold by subscription now, and WeChat by itself. While accounts are closed nobody could
    subscribe, so her page then sells as it did before. Plans taken off sale do not bring the old sale back."""
    row = con.execute("SELECT subscribing FROM creators WHERE id=?", (creator_id,)).fetchone()
    return bool(row and row["subscribing"]) and account_words.is_open(con)


def switch_page(con, creator_id, on) -> bool:
    """ValueError when there would be no way to get her posts."""
    if on and not any("posts" in plan["features"] for plan in on_sale(con, creator_id)):
        raise ValueError("请先上架一个适用于她、包含付费动态的套餐。")
    return con.execute("UPDATE creators SET subscribing=? WHERE id=?", (on, creator_id)).rowcount > 0


def wechat_alone(con, creator_id) -> bool:
    """While her page sells by subscription: whether her WeChat is also sold by itself, beside the plans that may include it."""
    row = con.execute("SELECT wechat_alone FROM creators WHERE id=?", (creator_id,)).fetchone()
    return bool(row and row["wechat_alone"])


def switch_wechat(con, creator_id, on) -> bool:
    return con.execute("UPDATE creators SET wechat_alone=? WHERE id=?", (on, creator_id)).rowcount > 0


def switches(con) -> dict:
    """{uploader: (sells by subscription, WeChat by itself)}, as the admin set them."""
    return {r["id"]: (bool(r["subscribing"]), bool(r["wechat_alone"])) for r in con.execute("SELECT id,subscribing,wechat_alone FROM creators")}


def brief(sub) -> dict:
    """What a page tells someone about a subscription of theirs."""
    return {key: sub[key] for key in ("plan_id", "name", "creator_id", "features", "daily_replies", "starts_at", "expires_at")}


def offered(con, mode, user_id, creator_id) -> dict:
    """What her page shows about subscriptions, beside its words (app/page.py)."""
    if not subscribing(con, creator_id):
        return {"on": False, "wechat_alone": True, "plans": [], "mine": []}
    return {"on": True, "wechat_alone": wechat_alone(con, creator_id), "plans": on_sale(con, creator_id, user_id), "mine": [brief(s) for s in of_user(con, mode, user_id) if s["creator_id"] in (None, creator_id)] if user_id else []}


_COLUMNS = ("name", "creator_id", "days", "price_cents", "original_cents", "features_json", "daily_replies", "badge", "note", "button")


def _values(plan) -> list:
    values = {**plan.model_dump(), "features_json": json.dumps(plan.features)}
    return [values[name] for name in _COLUMNS]


def add(con, plan: Plan) -> str:
    """Not on sale yet."""
    _known_creator(con, plan)
    plan_id = uuid.uuid4().hex
    con.execute(f"INSERT INTO plans(id,position,created_at,{','.join(_COLUMNS)}) VALUES(?,(SELECT COALESCE(MAX(position),0)+1 FROM plans),?{',?' * len(_COLUMNS)})", (plan_id, now(), *_values(plan)))
    return plan_id


def change(con, plan_id, plan: Plan) -> bool:
    _known_creator(con, plan)
    return con.execute(f"UPDATE plans SET {','.join(name + '=?' for name in _COLUMNS)} WHERE id=?", (*_values(plan), plan_id)).rowcount > 0


def sell(con, plan_id, on) -> bool:
    return con.execute("UPDATE plans SET on_sale=? WHERE id=?", (on, plan_id)).rowcount > 0


def reorder(con, ids) -> bool:
    if sorted(ids) != sorted(r["id"] for r in con.execute("SELECT id FROM plans")):
        return False
    con.executemany("UPDATE plans SET position=? WHERE id=?", list(enumerate(ids, 1)))
    return True


def delete(con, plan_id) -> bool:
    """Only one that nobody ever ordered or was given: the others are taken off sale."""
    return con.execute("DELETE FROM plans WHERE id=? AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE plan_id=plans.id UNION ALL SELECT 1 FROM given_plans WHERE plan_id=plans.id)", (plan_id,)).rowcount > 0


# ---- orders -------------------------------------------------------------------------

def _order(row) -> dict:
    return {**dict(row), "features": json.loads(row["features_json"])}


def waiting(con, mode, user_id, plan) -> dict | None:
    """An order still open for exactly this plan as it is now."""
    row = con.execute("SELECT * FROM subscriptions WHERE user_id=? AND mode=? AND plan_id=? AND status='pending' AND name=? AND creator_id IS ? AND days=? AND amount_cents=? AND features_json=? AND daily_replies=? "
                      "ORDER BY created_at DESC,rowid DESC LIMIT 1", (user_id, mode, plan["id"], plan["name"], plan["creator_id"], plan["days"], plan["price_cents"], json.dumps(plan["features"]), plan["daily_replies"])).fetchone()
    return _order(row) if row else None


def place(con, mode, user_id, plan, bought_on=None, variant=None) -> dict:
    """``bought_on``: the uploader whose page or chat it was, for the statistics; ``variant``: that page's A/B test."""
    order_id, reference = uuid.uuid4().hex, new_reference()
    con.execute("INSERT INTO subscriptions(id,reference,user_id,plan_id,name,creator_id,days,amount_cents,features_json,daily_replies,mode,created_at,bought_on,ab_page,variant) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (order_id, reference, user_id, plan["id"], plan["name"], plan["creator_id"], plan["days"], plan["price_cents"], json.dumps(plan["features"]), plan["daily_replies"], mode, now(), bought_on or plan["creator_id"], bought_on if variant else None, variant))
    audit(con, "subscription_ordered", reference)
    return get(con, order_id)


def get(con, order_id) -> dict | None:
    row = con.execute("SELECT * FROM subscriptions WHERE id=?", (order_id,)).fetchone()
    return _order(row) if row else None


def by_reference(con, reference, mode) -> dict | None:
    row = con.execute("SELECT * FROM subscriptions WHERE reference=? AND mode=?", (reference, mode)).fetchone()
    return _order(row) if row else None


def _begins(con, mode, user_id, plan) -> int:
    """A renewal (the same plan, or the same things for the same uploaders) begins when what they have ends; anything else
    begins now, beside it."""
    until = con.execute(f"SELECT MAX(expires_at) FROM {_HELD} WHERE user_id=? AND mode=? AND revoked_at IS NULL AND creator_id IS ? AND (plan_id=? OR (features_json=? AND daily_replies=?))",
                        (user_id, mode, plan["creator_id"], plan["plan_id"], json.dumps(plan["features"]), plan["daily_replies"])).fetchone()[0]
    return max(now(), until or 0)


def settle(db, order_id, trade_no):
    """Paid: the time starts, once. Same contract as access.fulfil_order."""
    with db.transaction() as con:
        order = get(con, order_id)
        if order["status"] == "paid":
            if order["provider_trade_no"] != trade_no:
                raise HTTPException(409, "订单的支付记录不一致，请联系微信客服。")
            return
        if trade_taken(con, trade_no):
            raise HTTPException(409, "这笔支付已关联其他订单，请联系微信客服。")
        starts = _begins(con, order["mode"], order["user_id"], order)
        con.execute("UPDATE subscriptions SET status='paid',paid_at=?,provider_trade_no=?,starts_at=?,expires_at=? WHERE id=?", (now(), trade_no, starts, starts + order["days"] * DAY, order_id))
        audit(con, "subscription_paid", order["reference"])
        if "companion" in order["features"]:   # in the chat's funnel this is what unlocking her was
            visitor = visitors.of_user(con, order["user_id"])
            fan = visitor and fans.met(con, order["bought_on"], visitor["id"])
            if fan:
                chat_stats.record(con, order["mode"], fan, "unlocked")


def revoke(con, order_id, on) -> bool:
    return con.execute("UPDATE subscriptions SET revoked_at=? WHERE id=? AND status='paid'", (now() if on else None, order_id)).rowcount > 0


# ---- opened by customer service, without a payment ------------------------------------------

def give(con, mode, given_id, user_id, plan, reason, admin) -> bool:
    """False when it was already done: the browser picks the id, so a repeated send counts once."""
    if con.execute("SELECT 1 FROM given_plans WHERE id=?", (given_id,)).fetchone():
        return False
    starts = _begins(con, mode, user_id, {**plan, "plan_id": plan["id"]})
    con.execute("INSERT INTO given_plans(id,mode,user_id,plan_id,name,creator_id,days,features_json,daily_replies,reason,given_by,created_at,starts_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (given_id, mode, user_id, plan["id"], plan["name"], plan["creator_id"], plan["days"], json.dumps(plan["features"]), plan["daily_replies"], reason, admin, now(), starts, starts + plan["days"] * DAY))
    return True


def take_back(con, given_id, on) -> bool:
    return con.execute("UPDATE given_plans SET revoked_at=? WHERE id=?", (now() if on else None, given_id)).rowcount > 0


def given(con, mode, q="") -> list:
    """The latest ones, of one name when asked."""
    rows = con.execute("SELECT g.*,u.username FROM given_plans g JOIN users u ON u.id=g.user_id WHERE g.mode=? AND instr(lower(u.username),lower(?)) ORDER BY g.created_at DESC,g.rowid DESC LIMIT ?", (mode, q.strip(), PAGE_SIZE))
    keys = ("id", "username", "name", "creator_id", "days", "reason", "given_by", "created_at", "starts_at", "expires_at")
    return [{**{key: r[key] for key in keys}, "revoked": bool(r["revoked_at"])} for r in rows]


# ---- what someone has -----------------------------------------------------------------

_SAME = "id,user_id,mode,plan_id,name,creator_id,days,features_json,daily_replies,created_at,starts_at,expires_at,revoked_at"
_HELD = f"(SELECT {_SAME},rowid placed FROM subscriptions WHERE status='paid' UNION ALL SELECT {_SAME},rowid FROM given_plans)"   # paid for or given: what it opens is the same
_VALID = "s.mode=? AND s.revoked_at IS NULL AND s.expires_at>?"


def of_user(con, mode, user_id) -> list:
    """Paid and not over, those that begin later included."""
    return [_order(r) for r in con.execute(f"SELECT s.* FROM {_HELD} s WHERE s.user_id=? AND {_VALID} ORDER BY s.starts_at,s.created_at,s.placed", (user_id, mode, now()))]


def active(con, mode, user_id, creator_id) -> list:
    """What counts now for this uploader."""
    return [s for s in of_user(con, mode, user_id) if s["starts_at"] <= now() and s["creator_id"] in (None, creator_id)] if user_id else []


# ---- replies of the day -----------------------------------------------------------------

@dataclass(frozen=True)
class Pass:
    """What a subscription gives someone in one uploader's AI chat today."""
    subscribed: bool = False
    limit: int = 0
    left: int = 0


def _days_replies(con, mode, user_id, creator_id) -> list:
    """[(whose, most, used)]: replies that come with her own plan, then those shared by all uploaders. Of several plans of one kind the best counts."""
    most = {}
    for s in active(con, mode, user_id, creator_id):
        if "companion" in s["features"]:
            most[s["creator_id"] or ""] = max(most.get(s["creator_id"] or "", 0), s["daily_replies"])
    used = {r["scope"]: r["used"] for r in con.execute("SELECT scope,used FROM daily_replies WHERE user_id=? AND day=?", (user_id, stats.day_of(now())))} if most else {}
    return [(scope, most[scope], used.get(scope, 0)) for scope in sorted(most, reverse=True)]


def chat_pass(con, mode, user_id, creator_id) -> Pass:
    found = _days_replies(con, mode, user_id, creator_id)
    return Pass(bool(found), sum(most for _, most, _ in found), sum(max(0, most - used) for _, most, used in found))


def use_reply(con, mode, user_id, creator_id) -> bool:
    """Take one of today's. False when there is none. Days change at midnight in Beijing."""
    for scope, most, used in _days_replies(con, mode, user_id, creator_id):
        if used < most:
            con.execute("INSERT INTO daily_replies(user_id,scope,day,used) VALUES(?,?,?,1) ON CONFLICT(user_id,scope,day) DO UPDATE SET used=used+1", (user_id, scope, stats.day_of(now())))
            return True
    return False


# ---- for the admin --------------------------------------------------------------------------

PAGE_SIZE = 50


def search(con, mode, q="", offset=0) -> dict:
    where, args = "s.mode=?", [mode]
    if q.strip():
        where, args = where + " AND (instr(lower(u.username),lower(?)) OR instr(s.reference,?) OR instr(s.provider_trade_no,?))", [mode, *[q.strip()] * 3]
    source = f"FROM subscriptions s JOIN users u ON u.id=s.user_id WHERE {where}"
    total, paid = con.execute(f"SELECT COUNT(*),COALESCE(SUM(CASE WHEN s.status='paid' THEN s.amount_cents END),0) {source}", args).fetchone()
    rows = con.execute(f"SELECT s.*,u.username {source} ORDER BY s.created_at DESC,s.rowid DESC LIMIT ? OFFSET ?", (*args, PAGE_SIZE, offset))
    keys = ("id", "reference", "username", "name", "creator_id", "days", "amount_cents", "status", "created_at", "paid_at", "starts_at", "expires_at")
    return {"subscriptions": [{**{key: r[key] for key in keys}, "revoked": bool(r["revoked_at"])} for r in rows], "total": total, "paid_cents": paid,
            "active": con.execute(f"SELECT COUNT(DISTINCT s.user_id) FROM {_HELD} s WHERE {_VALID}", (mode, now())).fetchone()[0]}


def standing(con, mode, start, among) -> dict:
    """For the statistics: who has one now, who began or ended since ``start``, and who went on. ``among``: the condition on
    user_id that says whose count. Going on means buying one again that ends later, of the same uploader or of all."""
    later = f"SELECT user_id,MAX(expires_at) until FROM {_HELD} s WHERE {_VALID} AND {among} GROUP BY user_id"
    subscribers, expiring = con.execute(f"SELECT COUNT(*),COALESCE(SUM(until<=?),0) FROM ({later})", (now() + 7 * DAY, mode, now())).fetchone()
    new = con.execute(f"SELECT COUNT(*) FROM (SELECT MIN(paid_at) first FROM subscriptions WHERE mode=? AND status='paid' AND {among} GROUP BY user_id) WHERE first>=?", (mode, start)).fetchone()[0]
    ended, renewed = con.execute("SELECT COUNT(*),COALESCE(SUM(EXISTS(SELECT 1 FROM subscriptions n WHERE n.user_id=s.user_id AND n.mode=s.mode AND n.status='paid' AND n.revoked_at IS NULL AND n.rowid>s.rowid "
                                 "AND n.expires_at>s.expires_at AND (n.creator_id IS NULL OR s.creator_id IS NULL OR n.creator_id=s.creator_id))),0) "
                                 f"FROM subscriptions s WHERE s.mode=? AND s.status='paid' AND s.revoked_at IS NULL AND s.expires_at>=? AND s.expires_at<=? AND {among}", (mode, start, now())).fetchone()
    return {"subscribers": subscribers, "expiring": expiring, "new_subscribers": new, "ended": ended, "renewed": renewed, "renewal": round(renewed / ended, 4) if ended else None}
