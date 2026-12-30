"""「AI 分身」 statistics: does anyone want this? A funnel of people, how much they talk, and whether they come back.

One row per day, fan and kind of thing they did, with a count. Never what was said. Erasing a fan swaps their id for
a random one: the numbers stay true and lead to nobody. Admin tests and customers are counted apart.
"""
from datetime import datetime, timedelta
from statistics import median
import uuid

from . import creators
from .access import now
from .stats import CHINA, MAX_DAYS, day_of

STEPS = (("seen", "看到入口"), ("opened", "点开"), ("agreed", "过了 18+ 提示"), ("viewed", "看了详情页"), ("wanted", "点了解锁或订阅"), ("unlocked", "解锁或订阅了"),
         ("chatted", "聊了至少一句"), ("ended", "用完回复"), ("chose", "点了套餐"), ("paid", "买了套餐"))
# Until 2026-12-30 consent was a second page, after 「解锁」. Whoever saw what lies behind the 18+ notice had passed it, so
# days from before and after can be read side by side.
# Taps on 「解锁」 are counted since 2026-12-30; before that only those who went on to unlock are known.
SHOWN_BY = {"agreed": ("agreed", "listed", "viewed"), "wanted": ("wanted", "unlocked")}
BESIDE = ("listed", "picked", "tried")   # saw the choosing page; chose someone on it; had free messages before unlocking
REPORTED = ("seen", "opened", "listed", "picked", "viewed", "agreed", "wanted", "chose")   # what the page may say; the rest the server knows by itself
AUDIENCES = ("customer", "test")


def audience_of(fan) -> str:
    """Whose doing it is: a real fan's, or an admin's trying the phone preview."""
    return "customer" if fan["visitor"] else "test"


def visitor_of(fan) -> str:
    """The person behind the fan. The phone preview is one visitor, whichever uploader it is looking at."""
    return fan["visitor"] or "preview"


def record(con, mode, fan, kind, times=1):
    """The admin's pretend fans in the portal are not visitors and count nowhere."""
    if fan["on_trial"]:
        con.execute("INSERT INTO companion_activity(day,mode,audience,creator_id,fan_id,kind,visitor,n) VALUES(?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(day,mode,audience,creator_id,fan_id,kind) DO UPDATE SET n=n+excluded.n",
                    (day_of(now()), mode, audience_of(fan), fan["creator_id"], fan["id"], kind, visitor_of(fan), times))


def passed_by(con, mode, creator_id, session):
    """Someone saw the entrance on her page. They are nobody to the chat yet, so only their browser visit is counted."""
    who = "s-" + session[:30]
    con.execute("INSERT INTO companion_activity(day,mode,audience,creator_id,fan_id,kind,visitor,n) VALUES(?,?,'customer',?,?,'seen',?,1) "
                "ON CONFLICT(day,mode,audience,creator_id,fan_id,kind) DO UPDATE SET n=n+1", (day_of(now()), mode, creator_id, who, who))


def forget(con, fan_id):
    con.execute("UPDATE companion_activity SET fan_id=?,visitor=? WHERE fan_id=?", (uuid.uuid4().hex, uuid.uuid4().hex, fan_id))


def report(con, mode, audience, days, creator_id=None) -> dict:
    from . import companion_topics as topics   # it records through this module
    today = datetime.fromtimestamp(now(), CHINA).date()
    dates = [str(today - timedelta(days=back)) for back in reversed(range(min(max(days, 1), MAX_DAYS)))]
    scope, args = (" AND creator_id=?", [creator_id]) if creator_id else ("", [])
    everyone = con.execute("SELECT day,creator_id,COALESCE(visitor,fan_id) who,kind,n FROM companion_activity WHERE mode=? AND audience=? AND day>=?",
                           (mode, audience, dates[0])).fetchall()
    rows = [r for r in everyone if creator_id in (None, r["creator_id"])]
    sales = con.execute(f"SELECT creator_id,amount_cents,paid_at,kind FROM pack_orders WHERE mode=? AND audience=? AND status='paid'{scope}",
                        (mode, audience, *args)).fetchall()
    sales = [r for r in sales if day_of(r["paid_at"]) >= dates[0]]
    income = lambda **match: sum(r["amount_cents"] for r in sales if all((day_of(r["paid_at"]) if k == "day" else r[k]) == v for k, v in match.items()))

    def people(kind, **match):
        return len({r["who"] for r in rows if r["kind"] in SHOWN_BY.get(kind, (kind,)) and all(r[k] == v for k, v in match.items())})
    replies, active = {}, {}
    for r in rows:
        if r["kind"] == "chatted":
            replies[r["who"]] = replies.get(r["who"], 0) + r["n"]
            active.setdefault(r["who"], set()).add(r["day"])
    did = lambda kind, among: {(r["who"], r["day"], r["creator_id"]) for r in among if r["kind"] == kind}
    # The choosing page belongs to the uploader whose page led there; the choice, to whoever was chosen.
    listed, picked, chose, elsewhere = did("listed", rows), did("picked", everyone), set(), set()
    for who, day, came_from in listed:
        found = {c for w, d, c in picked if (w, d) == (who, day)}
        chose |= {who} if found else set()
        elsewhere |= {who} if found - {came_from} else set()
    tried, unlocked = ({(who, c) for who, _, c in did(kind, rows)} for kind in ("tried", "unlocked"))
    kinds = [kind for kind, _ in STEPS]
    return {
        "steps": [{"id": kind, "label": label, "people": people(kind)} for kind, label in STEPS],
        "replies": sum(replies.values()), "typical_replies": median(replies.values()) if replies else 0,
        "returned": sum(len(on) > 1 for on in active.values()), "revenue_cents": income(), "unlock_cents": income(kind="unlock"),
        "chooser": {"saw": len({who for who, _, _ in listed}), "picked": len(chose), "elsewhere": len(elsewhere)},
        "trial": {"tried": len({who for who, _ in tried}), "unlocked": len({who for who, _ in tried & unlocked})},
        "topics": topics.report(con, rows, audience, int(datetime.combine(today - timedelta(days=len(dates) - 1), datetime.min.time(), CHINA).timestamp()), creator_id),
        "days": [{"day": day, **{kind: people(kind, day=day) for kind in kinds},
                  "revenue_cents": income(day=day)} for day in dates],
        "uploaders": [] if creator_id else [
            {"id": c["id"], "name": c["name"], **{kind: people(kind, creator_id=c["id"]) for kind in (*kinds, "picked")},
             "revenue_cents": income(creator_id=c["id"])} for c in creators.listing(con, mode)]}
