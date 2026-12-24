"""What each creator has earned, been paid out, and is still owed.

Every sale lands in the platform's one ZPay account. Earnings are always summed from
paid orders, never stored, so they cannot drift from the sales. An order belongs to the
creator whose content it unlocked. The admin pays creators outside the site and records it
here; payouts are an append-only ledger, so a mistake is cancelled and stays visible. Functions take an open connection, like app/creators.py.
"""
from datetime import datetime

from . import creators
from .access import now
from .payments import money_text
from .stats import CHINA

RECENT_ORDERS = 200


class Conflict(ValueError):
    """The payout id is already taken by a different payout."""


def _month_start() -> int:
    return int(datetime.fromtimestamp(now(), CHINA).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp())


def report(con, mode) -> list:
    """One row per creator, removed ones included: they may still be owed money."""
    sales = {r["collection_id"]: r for r in con.execute(
        "SELECT collection_id,COUNT(*) sales,SUM(amount_cents) earned,"
        "SUM(CASE WHEN paid_at>=? THEN amount_cents ELSE 0 END) month "
        "FROM orders WHERE mode=? AND status='paid' GROUP BY collection_id", (_month_start(), mode))}
    paid = {r["creator_id"]: r["total"] for r in con.execute(
        "SELECT creator_id,SUM(amount_cents) total FROM payouts WHERE mode=? AND cancelled_at IS NULL GROUP BY creator_id", (mode,))}
    rows = []
    for c in creators.listing(con, mode):
        sold = sales.get(c["id"])
        earned, paid_out = sold["earned"] if sold else 0, paid.get(c["id"], 0)
        rows.append({"id": c["id"], "name": c["name"], "status": c["status"], "sales": sold["sales"] if sold else 0,
                     "month_cents": sold["month"] if sold else 0, "earned_cents": earned,
                     "paid_out_cents": paid_out, "owed_cents": earned - paid_out})
    return rows


def owed(con, mode, creator_id) -> int:
    earned = con.execute("SELECT COALESCE(SUM(amount_cents),0) FROM orders WHERE mode=? AND status='paid' AND collection_id=?",
                         (mode, creator_id)).fetchone()[0]
    paid = con.execute("SELECT COALESCE(SUM(amount_cents),0) FROM payouts WHERE mode=? AND cancelled_at IS NULL AND creator_id=?",
                       (mode, creator_id)).fetchone()[0]
    return earned - paid


def history(con, mode, creator_id) -> dict:
    """Every payout and the latest paid orders of one creator, newest first."""
    return {"payouts": [dict(r) for r in con.execute(
                "SELECT id,amount_cents,note,created_by,created_at,cancelled_at FROM payouts "
                "WHERE mode=? AND creator_id=? ORDER BY created_at DESC,rowid DESC", (mode, creator_id))],
            "orders": [dict(r) for r in con.execute(
                "SELECT reference,amount_cents,paid_at FROM orders WHERE mode=? AND status='paid' AND collection_id=? "
                "ORDER BY paid_at DESC,rowid DESC LIMIT ?", (mode, creator_id, RECENT_ORDERS))],
            "orders_limit": RECENT_ORDERS}


# ---- changes (need a write transaction, so the balance checked is the balance changed) ----

def pay(con, mode, payout_id, creator_id, amount_cents, note, admin) -> bool:
    """Record a payout. The browser picks the id, so a repeated send is recorded once:
    False means it was already there. ValueError carries the message for the admin."""
    known = con.execute("SELECT mode,creator_id,amount_cents FROM payouts WHERE id=?", (payout_id,)).fetchone()
    if known:
        if tuple(known) != (mode, creator_id, amount_cents):
            raise Conflict("这笔打款已记录过，请刷新后查看。")
        return False
    balance = owed(con, mode, creator_id)
    if amount_cents > balance:
        raise ValueError(f"打款金额不能超过待结算的 ¥{money_text(balance)}。")
    con.execute("INSERT INTO payouts(id,mode,creator_id,amount_cents,note,created_by,created_at) VALUES(?,?,?,?,?,?,?)",
                (payout_id, mode, creator_id, amount_cents, note.strip(), admin, now()))
    return True


def cancel(con, mode, payout_id) -> str | None:
    """The payout's creator, or None when there is no such payout. Cancelling twice changes nothing."""
    found = con.execute("SELECT creator_id FROM payouts WHERE id=? AND mode=?", (payout_id, mode)).fetchone()
    if not found:
        return None
    con.execute("UPDATE payouts SET cancelled_at=? WHERE id=? AND cancelled_at IS NULL", (now(), payout_id))
    return found["creator_id"]
