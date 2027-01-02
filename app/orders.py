"""「订单」: every order of the site, for the admin to read (a read model over three ledgers).

`orders` (her photos and WeChat), `pack_orders` (the AI chat) and `subscriptions` stay apart, because settlement and what
is unlocked for good read the first one alone. Only here are they put side by side, and nothing here writes. Functions take an open connection.
"""
from datetime import date, datetime, time, timedelta
import re

from . import bpage, creators, ip_region, order_clients, sources, stats

FEATURES = ("content", "wechat", "contact", "unlock", "pack", "subscription")   # paid posts / posts + WeChat / WeChat alone / open her AI chat / more AI replies
PAGE_SIZE = 50
OTHERS = 50   # of the same customer

_ALL = """(
SELECT o.reference,o.mode,o.collection_id creator_id,CASE WHEN o.tier IN ('content','contact') THEN o.tier ELSE 'wechat' END feature,NULL replies,
       o.amount_cents,o.status,o.created_at,o.paid_at,o.provider_trade_no trade_no,o.payment_method method,
       COALESCE(p.verified_email,o.email) email,o.email email_typed,p.verified_email IS NOT NULL email_verified,p.revoked_at,
       o.session_id,NULL fan_id,NULL visitor,NULL tester,o.ab_page,o.variant,o.offer_id,o.rowid placed,
       COALESCE(up.user_id,o.user_id) user_id,NULL plan,NULL plan_for,NULL starts_at,NULL expires_at
FROM orders o LEFT JOIN purchases p ON p.order_id=o.id LEFT JOIN user_purchases up ON up.purchase_id=p.id
UNION ALL
SELECT o.reference,o.mode,o.creator_id,o.kind,o.replies,
       o.amount_cents,o.status,o.created_at,o.paid_at,o.provider_trade_no,CASE o.mode WHEN 'demo' THEN 'demo' ELSE 'alipay' END,
       o.email,o.email,0,NULL,
       NULL,o.fan_id,f.visitor,CASE o.audience WHEN 'test' THEN COALESCE(f.name,'') END,NULL,NULL,NULL,o.rowid,
       v.user_id,NULL,NULL,NULL,NULL
FROM pack_orders o LEFT JOIN companion_fans f ON f.id=o.fan_id LEFT JOIN companion_visitors v ON v.id=f.visitor
UNION ALL
SELECT s.reference,s.mode,COALESCE(s.bought_on,s.creator_id),'subscription',NULL,
       s.amount_cents,s.status,s.created_at,s.paid_at,s.provider_trade_no,CASE s.mode WHEN 'demo' THEN 'demo' ELSE 'alipay' END,
       NULL,NULL,0,s.revoked_at,
       NULL,NULL,NULL,NULL,s.ab_page,s.variant,NULL,s.rowid,
       s.user_id,s.name,s.creator_id,s.starts_at,s.expires_at
FROM subscriptions s
) a LEFT JOIN order_clients c ON c.reference=a.reference LEFT JOIN users u ON u.id=a.user_id"""
_COLUMNS = "a.*,c.ip,c.user_agent,c.browser,c.source,u.username,u.email account_email"
_NEWEST = "ORDER BY a.created_at DESC,a.placed DESC,a.reference DESC"   # several in one second: the last one placed first


def _number(row) -> str | None:
    """A short number for a customer without an account: the browser that ordered. None when nothing is left to tell."""
    known = row["browser"] or (stats.visitor_id(row["session_id"]) if row["session_id"] else row["visitor"])
    return known[:8].upper() if known else None


def _brief(row, names) -> dict:
    return {**{key: row[key] for key in ("reference", "feature", "replies", "amount_cents", "status", "created_at", "paid_at", "email", "tester", "username", "plan")},
            "creator": names.get(row["creator_id"]) or {"id": row["creator_id"], "name": row["creator_id"] or "全部UP主", "slug": None},
            "customer": _number(row), "region": ip_region.locate(row["ip"]), "revoked": bool(row["revoked_at"])}


def _names(con, mode) -> dict:
    return {c["id"]: {key: c[key] for key in ("id", "name", "slug")} for c in creators.listing(con, mode)}


def _midnight(day: date) -> int:
    return int(datetime.combine(day, time(), stats.CHINA).timestamp())


def search(con, mode, q="", feature=None, status=None, creator_id=None, since=None, until=None, offset=0) -> dict:
    """Newest first. ``since`` and ``until`` are days in Beijing, both included. ``q``: an order number, the number on a payment receipt, an email, an IP address, a customer number or the name of an account."""
    where, args = "a.mode=?", [mode]
    for column, value in (("a.feature", feature), ("a.status", status), ("a.creator_id", creator_id)):
        if value:
            where, args = f"{where} AND {column}=?", [*args, value]
    if since:
        where, args = where + " AND a.created_at>=?", [*args, _midnight(since)]
    if until and until < date.max:
        where, args = where + " AND a.created_at<?", [*args, _midnight(until + timedelta(days=1))]
    q = q.strip()
    if q:
        where += (" AND (instr(a.reference,?) OR instr(a.trade_no,?) OR instr(a.email,?) OR instr(a.email_typed,?) OR c.ip=? OR substr(c.browser,1,8)=? OR instr(lower(u.username),lower(?)) OR instr(u.email,?))")
        args += [q, q, q.casefold(), q.casefold(), q, q.casefold(), q, q.casefold()]
    total, paid = con.execute(f"SELECT COUNT(*),COALESCE(SUM(CASE WHEN a.status='paid' THEN a.amount_cents END),0) FROM {_ALL} WHERE {where}", args).fetchone()
    names = _names(con, mode)
    rows = con.execute(f"SELECT {_COLUMNS} FROM {_ALL} WHERE {where} {_NEWEST} LIMIT ? OFFSET ?", (*args, PAGE_SIZE, offset)).fetchall()
    return {"orders": [_brief(r, names) for r in rows], "total": total, "paid_cents": paid, "creators": list(names.values())}


def _others(con, row, names) -> list:
    """What else this customer ordered: the same account, browser, chat visitor or email."""
    same = [("a.user_id", row["user_id"])] if row["user_id"] else []
    same += [(column, row[key]) for column, key in (("a.session_id", "session_id"), ("a.visitor", "visitor"), ("c.browser", "browser"), ("a.email", "email")) if row[key]]
    if not same:
        return []
    found = con.execute(f"SELECT {_COLUMNS} FROM {_ALL} WHERE a.mode=? AND a.reference<>? AND ({' OR '.join(column + '=?' for column, _ in same)}) {_NEWEST} LIMIT ?",
                        (row["mode"], row["reference"], *(value for _, value in same), OTHERS))
    return [_brief(r, names) for r in found]


def _chat(con, row) -> dict | None:
    """Where this customer stands with this uploader's AI now, over all their orders. Nothing that was said."""
    fan = con.execute("SELECT unlocked,paid_left FROM companion_fans WHERE id=?", (row["fan_id"],)).fetchone()
    if not fan:
        return None
    bought = con.execute("SELECT COALESCE(SUM(replies),0) FROM pack_orders WHERE fan_id=? AND status='paid'", (row["fan_id"],)).fetchone()[0]
    return {"unlocked": bool(fan["unlocked"]), "bought": bought, "left": fan["paid_left"]}


def _page(con, row, names) -> dict | None:
    """The page it was bought on, when that page had an A/B test. The button only while it is still on page B."""
    if not row["ab_page"]:
        return None
    button = row["offer_id"] and bpage.offer(bpage.load(con, {"id": row["ab_page"], "title": ""}, None), row["offer_id"])
    return {**names.get(row["ab_page"], {"id": row["ab_page"], "name": row["ab_page"], "slug": None}),
            "variant": row["variant"], "button": button["label"] if button else None}


def _trail(con, reference) -> list:
    """What the payment platform told us, oldest first, without the many answers "not paid yet"."""
    events = []
    for r in con.execute("SELECT line,created_at FROM payment_events WHERE reference=? ORDER BY id", (reference,)):
        source, outcome, *_ = r["line"].split(" ")
        if outcome != "pending":
            reason = re.search(r" reason=(\S+)", r["line"])
            events.append({"at": r["created_at"], "source": source, "outcome": outcome, "reason": reason and reason[1]})
    return events


def detail(con, mode, reference) -> dict | None:
    row = con.execute(f"SELECT {_COLUMNS} FROM {_ALL} WHERE a.mode=? AND a.reference=?", (mode, reference)).fetchone()
    if not row:
        return None
    names = _names(con, mode)
    source = row["source"]
    if not source and row["session_id"]:   # an older order: its browser may still be known
        known = con.execute("SELECT source FROM visitor_sources WHERE mode=? AND visitor=?", (mode, stats.visitor_id(row["session_id"]))).fetchone()
        source = known and known["source"]
    term = {"for_all": row["plan_for"] is None, "starts_at": row["starts_at"], "expires_at": row["expires_at"]} if row["plan"] else None
    return {**_brief(row, names), "term": term, "trade_no": row["trade_no"], "method": row["method"], "revoked_at": row["revoked_at"],
            "customer": {"number": _number(row), "account_email": row["account_email"], "email": row["email"], "email_typed": row["email_typed"], "email_verified": bool(row["email_verified"]), "ip": row["ip"],
                         "region": ip_region.locate(row["ip"]), "device": order_clients.device(row["user_agent"]),
                         "source": sources.label(source, sources.notes(con)) if source else None},
            "page": _page(con, row, names), "chat": _chat(con, row), "trail": _trail(con, reference), "others": _others(con, row, names)}
