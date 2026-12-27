"""Orders of the AI chat, for unlocking an uploader or for a message pack: a ledger of their own, apart from `orders`.

Everything that sums `orders` (settlement, buyer counts, page statistics, access) means her paid posts and WeChat.
A pack must never count there, so it never goes there. The two share only the ZPay adapter and the rule that one
ZPay payment settles one order. Functions take an open connection, except ``settle``, which is one transaction.
"""
from fastapi import HTTPException

from . import companion_fans as fans, companion_stats as stats
from .access import audit, now, trade_taken
from .payments import new_reference


def place(con, mode, fan, order_id, kind, pack, email=None) -> dict:
    """The fan's order for this pack. The browser makes the id, so asking again returns the same order; after a
    reload the id is new, and the order still waiting for the same pack is returned instead of billing twice."""
    waiting = con.execute("SELECT * FROM pack_orders WHERE fan_id=? AND mode=? AND status='pending' AND kind=? AND replies=? AND amount_cents=? "
                          "ORDER BY created_at DESC,rowid DESC LIMIT 1", (fan["id"], mode, kind, pack["replies"], pack["price_cents"])).fetchone()
    order = con.execute("SELECT * FROM pack_orders WHERE id=?", (order_id,)).fetchone() or waiting
    if order:
        if (order["fan_id"], order["mode"], order["kind"], order["replies"], order["amount_cents"]) != (fan["id"], mode, kind, pack["replies"], pack["price_cents"]):
            raise HTTPException(409, "这笔订单和所选套餐不一致，请刷新后再试。")
        if email:
            con.execute("UPDATE pack_orders SET email=? WHERE id=?", (email, order["id"]))
        return dict(order)
    reference = new_reference()
    con.execute("INSERT INTO pack_orders(id,reference,fan_id,creator_id,audience,replies,amount_cents,mode,created_at,email,kind) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (order_id, reference, fan["id"], fan["creator_id"], stats.audience_of(fan), pack["replies"], pack["price_cents"], mode, now(), email, kind))
    audit(con, "pack_order_created", reference)
    return get(con, order_id)


def get(con, order_id) -> dict | None:
    row = con.execute("SELECT * FROM pack_orders WHERE id=?", (order_id,)).fetchone()
    return dict(row) if row else None


def by_reference(con, reference, mode) -> dict | None:
    row = con.execute("SELECT * FROM pack_orders WHERE reference=? AND mode=?", (reference, mode)).fetchone()
    return dict(row) if row else None


def waiting(con, fan_id, mode) -> dict | None:
    """The latest order still unpaid, if it is recent enough to be worth asking about."""
    row = con.execute("SELECT * FROM pack_orders WHERE fan_id=? AND mode=? AND status='pending' AND created_at>? "
                      "ORDER BY created_at DESC,rowid DESC LIMIT 1", (fan_id, mode, now() - 86400)).fetchone()
    return dict(row) if row else None


def settle(db, order_id, trade_no):
    """Paid: add the replies, once. Same contract as access.fulfil_order, so ZPay's news is handled in one place."""
    with db.transaction() as con:
        order = get(con, order_id)
        if order["status"] == "paid":
            if order["provider_trade_no"] != trade_no:
                raise HTTPException(409, "订单的支付记录不一致，请联系微信客服。")
            return
        if trade_taken(con, trade_no):
            raise HTTPException(409, "这笔支付已关联其他订单，请联系微信客服。")
        con.execute("UPDATE pack_orders SET status='paid',paid_at=?,provider_trade_no=? WHERE id=?", (now(), trade_no, order_id))
        fan = order["fan_id"] and fans.get(con, order["fan_id"])
        if fan:
            if order["kind"] == "unlock":
                fans.unlock(con, fan["id"])
            fans.add_replies(con, fan["id"], order["replies"])   # also when she was unlocked already: nobody pays for nothing
            stats.record(con, order["mode"], fan, "unlocked" if order["kind"] == "unlock" else "paid")
        audit(con, "pack_paid" if fan else "pack_paid_without_fan", order["reference"])


def recent(con, mode, audience, creator_id=None, q="", limit=50) -> list:
    """For customer service: who paid what, newest first, or what matches an order number or email. No chat, no name."""
    scope, args = (" AND creator_id=?", [creator_id]) if creator_id else ("", [])
    if q:
        scope, args = scope + " AND (instr(reference,?) OR instr(email,?))", [*args, q.strip(), q.strip().casefold()]
    return [dict(r) for r in con.execute("SELECT reference,email,creator_id,kind,replies,amount_cents,status,created_at,paid_at,"
                                         "(SELECT visitor IS NOT NULL FROM companion_fans WHERE id=fan_id) person,(SELECT underage FROM companion_fans WHERE id=fan_id) underage FROM pack_orders "
                                         f"WHERE mode=? AND audience=?{scope} ORDER BY created_at DESC,rowid DESC LIMIT ?", (mode, audience, *args, limit))]
