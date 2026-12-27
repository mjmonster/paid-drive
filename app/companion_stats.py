"""「AI 分身」 statistics: does anyone want this? A funnel of people, how much they talk, and whether they come back.

One row per day, fan and kind of thing they did, with a count. Never what was said. Erasing a fan swaps their id for
a random one: the numbers stay true and lead to nobody. Admin tests and customers are counted apart; today there are
only tests, because no customer can reach the chat.
"""
from datetime import datetime, timedelta
from statistics import median
import uuid

from . import creators
from .access import now
from .stats import CHINA, MAX_DAYS, day_of

STEPS = (("seen", "看到入口"), ("opened", "点开"), ("viewed", "看了详情页"), ("agreed", "同意「开始之前」"), ("unlocked", "解锁了"),
         ("chatted", "聊了至少一句"), ("ended", "用完回复"), ("chose", "点了套餐"), ("paid", "买了套餐"))
REPORTED = ("seen", "opened", "viewed", "agreed", "chose")   # what the page may say; the rest the server knows by itself
AUDIENCES = ("customer", "test")


def audience_of(fan) -> str:
    """Whose doing it is. The only visitors so far are admins trying the phone preview."""
    return "test"


def record(con, mode, fan, kind):
    """The admin's pretend fans in the portal are not visitors and count nowhere."""
    if fan["on_trial"]:
        con.execute("INSERT INTO companion_activity(day,mode,audience,creator_id,fan_id,kind,n) VALUES(?,?,?,?,?,?,1) "
                    "ON CONFLICT(day,mode,audience,creator_id,fan_id,kind) DO UPDATE SET n=n+1",
                    (day_of(now()), mode, audience_of(fan), fan["creator_id"], fan["id"], kind))


def forget(con, fan_id):
    con.execute("UPDATE companion_activity SET fan_id=? WHERE fan_id=?", (uuid.uuid4().hex, fan_id))


def report(con, mode, audience, days, creator_id=None) -> dict:
    today = datetime.fromtimestamp(now(), CHINA).date()
    dates = [str(today - timedelta(days=back)) for back in reversed(range(min(max(days, 1), MAX_DAYS)))]
    scope, args = (" AND creator_id=?", [creator_id]) if creator_id else ("", [])
    rows = con.execute(f"SELECT day,creator_id,fan_id,kind,n FROM companion_activity WHERE mode=? AND audience=? AND day>=?{scope}",
                       (mode, audience, dates[0], *args)).fetchall()
    sales = con.execute(f"SELECT creator_id,amount_cents,paid_at FROM pack_orders WHERE mode=? AND audience=? AND status='paid'{scope}",
                        (mode, audience, *args)).fetchall()
    sales = [(day_of(r["paid_at"]), r["creator_id"], r["amount_cents"]) for r in sales if day_of(r["paid_at"]) >= dates[0]]

    def people(kind, **match):
        return len({r["fan_id"] for r in rows if r["kind"] == kind and all(r[k] == v for k, v in match.items())})
    replies, active = {}, {}
    for r in rows:
        if r["kind"] == "chatted":
            replies[r["fan_id"]] = replies.get(r["fan_id"], 0) + r["n"]
            active.setdefault(r["fan_id"], set()).add(r["day"])
    kinds = [kind for kind, _ in STEPS]
    return {
        "steps": [{"id": kind, "label": label, "people": people(kind)} for kind, label in STEPS],
        "replies": sum(replies.values()), "typical_replies": median(replies.values()) if replies else 0,
        "returned": sum(len(on) > 1 for on in active.values()), "revenue_cents": sum(cents for _, _, cents in sales),
        "days": [{"day": day, **{kind: people(kind, day=day) for kind in kinds},
                  "revenue_cents": sum(cents for on, _, cents in sales if on == day)} for day in dates],
        "uploaders": [] if creator_id else [
            {"id": c["id"], "name": c["name"], **{kind: people(kind, creator_id=c["id"]) for kind in kinds},
             "revenue_cents": sum(cents for _, whose, cents in sales if whose == c["id"])} for c in creators.listing(con, mode)]}
