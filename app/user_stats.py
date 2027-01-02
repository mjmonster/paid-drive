"""Registered users, for the 「数据」 tab: how many there are and come back, where they register and stop, and who pays again.

Counted by account, so one person on two phones is one user; app/stats.py counts browsers. Accounts invited to look after
an uploader's page are left out. Days follow China time. What is older than the first recorded day was never measured, and
shows as unknown (None), not as zero.
"""
from . import sources, stats, subscriptions
from .access import now

RETURNS = (1, 7, 30)    # days after registering on which it is asked who is back
CUSTOMERS = "user_id NOT IN (SELECT user_id FROM uploader_pages)"
_USERS = "(SELECT id user_id,created_at FROM users)"
# Every payment of an account, AI chat packs included. What someone bought before registering went to the account with them.
_PAID = """(SELECT COALESCE(u.user_id,o.user_id) user_id,o.amount_cents,o.paid_at FROM orders o LEFT JOIN purchases p ON p.order_id=o.id
LEFT JOIN user_purchases u ON u.purchase_id=p.id WHERE o.status='paid' AND o.mode=:mode
UNION ALL SELECT user_id,amount_cents,paid_at FROM subscriptions WHERE status='paid' AND mode=:mode
UNION ALL SELECT v.user_id,k.amount_cents,k.paid_at FROM pack_orders k JOIN companion_fans f ON f.id=k.fan_id JOIN companion_visitors v ON v.id=f.visitor
WHERE k.status='paid' AND k.audience='customer' AND k.mode=:mode)"""


class Activity:
    """Notes, once a day for each account, that it used the site."""
    def __init__(self, db):
        self.db, self.day, self.noted = db, "", set()

    @staticmethod
    def is_use(method, status, content_type) -> bool:
        """Opening a page or doing something. Scripts that ask for news in an open tab only read, so they do not count."""
        return status < 400 and (method not in ("GET", "HEAD") or content_type.startswith("text/html"))

    def note(self, user_id):
        today = stats.day_of(now())
        if self.day != today:
            self.day, self.noted = today, set()
        if user_id not in self.noted:
            with self.db.transaction() as con:
                con.execute("INSERT OR IGNORE INTO user_days(day,user_id) VALUES(?,?)", (today, user_id))
            self.noted.add(user_id)


def step(con, mode, session_id, name, user_id=""):
    """``name``: opened (saw the form), tried (pressed the button) or done, which has the new account. Or one of PHONE."""
    con.execute("INSERT OR IGNORE INTO register_steps(visitor,mode,step,user_id,day) VALUES(?,?,?,?,?)", (stats.visitor_id(session_id), mode, name, user_id, stats.day_of(now())))


PHONE = ("phone_seen", "phone_sent", "phone_done", "phone_forgot", "phone_reset")   # a number added; then a forgotten password


def _phone(con, mode, days) -> dict | None:
    """Browsers at each step with a phone number (app/phones.py). None before there are any."""
    if not con.execute("SELECT 1 FROM register_steps WHERE mode=? AND step LIKE 'phone%' LIMIT 1", (mode,)).fetchone():
        return None
    found = dict(con.execute("SELECT step,COUNT(DISTINCT visitor) FROM register_steps WHERE mode=? AND day BETWEEN ? AND ? GROUP BY step", (mode, *stats.window(days))).fetchall())
    return {name: found.get(name, 0) for name in PHONE}


def report(con, mode, days) -> dict:
    """The last ``days`` China days, for the whole site: an account belongs to no single page."""
    since = con.execute("SELECT MIN(day) FROM user_days").fetchone()[0]
    return {"since": since, "totals": _totals(con, mode, stats.start_of(stats.window(days)[0]), since), "steps": _steps(con, mode, days), "phone": _phone(con, mode, days),
            "returned": _returned(con, since), "sources": _sources(con, mode, days), "days": _days(con, mode, days, since)}


def _totals(con, mode, start, since) -> dict:
    registered, new = con.execute(f"SELECT COUNT(*),COALESCE(SUM(created_at>=?),0) FROM {_USERS} WHERE {CUSTOMERS}", (start,)).fetchone()
    active = lambda latest: con.execute(f"SELECT COUNT(DISTINCT user_id) FROM user_days WHERE day>=? AND {CUSTOMERS}", (stats.window(latest)[0],)).fetchone()[0] if since else None
    paying, repeat, spent = con.execute(f"SELECT COUNT(*),COALESCE(SUM(times>1),0),COALESCE(SUM(spent),0) FROM (SELECT COUNT(*) times,SUM(amount_cents) spent FROM {_PAID} "
                                        f"WHERE user_id IS NOT NULL AND {CUSTOMERS} GROUP BY user_id)", {"mode": mode}).fetchone()
    return {"registered": registered, "new": new, "active_today": active(1), "active_week": active(7), "active_month": active(30),
            "paying": paying, "never_bought": registered - paying, "repeat": repeat, "average_cents": round(spent / paying) if paying else None,
            **subscriptions.standing(con, mode, start, CUSTOMERS)}


def _steps(con, mode, days) -> dict | None:
    """Browsers, from a visit to a payment after registering. Visitors count from the first day with steps on, so that every
    number is about the same days. None before there are any."""
    first, last = stats.window(days)
    since = con.execute("SELECT MIN(day) FROM register_steps WHERE mode=?", (mode,)).fetchone()[0]
    if not since:
        return None
    asked = {"mode": mode, "first": max(first, since), "last": last}
    within = "WHERE mode=:mode AND day BETWEEN :first AND :last"
    visitors = con.execute(f"SELECT COUNT(*) FROM (SELECT visitor FROM page_visits {within} UNION SELECT visitor FROM register_steps {within})", asked).fetchone()[0]
    found = dict(con.execute(f"SELECT step,COUNT(DISTINCT visitor) FROM register_steps {within} GROUP BY step", asked).fetchall())
    paid = con.execute(f"SELECT COUNT(DISTINCT visitor) FROM register_steps r {within} AND step='done' AND EXISTS "
                       f"(SELECT 1 FROM {_PAID} p JOIN users u ON u.id=p.user_id WHERE p.user_id=r.user_id AND p.paid_at>=u.created_at)", asked).fetchone()[0]
    return {"since": asked["first"], "visitors": visitors, **{name: found.get(name, 0) for name in ("opened", "tried", "done")}, "paid": paid}


def _returned(con, since) -> list:
    """Of the accounts whose day 1, 7 or 30 is over and was recorded, how many used the site on that very day. The latest
    90 such days, whatever period the page shows: in a week nobody reaches day 30."""
    rows = []
    for after in RETURNS:
        asked = (f"+{after} days", since or "9999", stats.window(stats.MAX_DAYS)[0], stats.day_of(now()))
        users, back = con.execute("SELECT COUNT(*),COALESCE(SUM(EXISTS(SELECT 1 FROM user_days d WHERE d.user_id=a.user_id AND d.day=a.due)),0) "
                                  f"FROM (SELECT user_id,date(created_at,'unixepoch','+8 hours',?) due FROM {_USERS} WHERE {CUSTOMERS}) a WHERE due>? AND due>=? AND due<?", asked).fetchone()
        rows.append({"after": after, "users": users, "back": back})
    return rows


def _sources(con, mode, days) -> list:
    """Which channel first brought the browsers that registered, and what those accounts paid since."""
    rows = con.execute("SELECT COALESCE(s.source,:unknown) source,COUNT(*) registered,COALESCE(SUM(m.spent>0),0) paying,COALESCE(SUM(m.spent),0) revenue_cents "
                       f"FROM {_USERS} a LEFT JOIN register_steps r ON r.user_id=a.user_id AND r.mode=:mode AND r.step='done' LEFT JOIN visitor_sources s ON s.mode=r.mode AND s.visitor=r.visitor "
                       f"LEFT JOIN (SELECT user_id,SUM(amount_cents) spent FROM {_PAID} GROUP BY user_id) m ON m.user_id=a.user_id "
                       f"WHERE a.created_at>=:start AND a.{CUSTOMERS} GROUP BY 1 ORDER BY registered DESC,revenue_cents DESC,1",
                       {"mode": mode, "unknown": sources.UNRECORDED, "start": stats.start_of(stats.window(days)[0])})
    noted = sources.notes(con)
    return [{**dict(r), "label": sources.label(r["source"], noted)} for r in rows]


def _days(con, mode, days, since) -> list:
    labels, asked = stats.days_of(days), {"mode": mode, "start": stats.start_of(stats.window(days)[0])}
    day = lambda column: f"date({column},'unixepoch','+8 hours')"
    per_day = lambda sql: dict(con.execute(sql, asked).fetchall())
    new = per_day(f"SELECT {day('created_at')},COUNT(*) FROM {_USERS} WHERE {CUSTOMERS} AND created_at>=:start GROUP BY 1")
    buyers = per_day(f"SELECT {day('paid_at')},COUNT(DISTINCT user_id) FROM {_PAID} WHERE {CUSTOMERS} AND paid_at>=:start GROUP BY 1")
    began = per_day(f"SELECT {day('first')},COUNT(*) FROM (SELECT MIN(paid_at) first FROM subscriptions WHERE mode=:mode AND status='paid' AND {CUSTOMERS} GROUP BY user_id) WHERE first>=:start GROUP BY 1")
    active = dict(con.execute(f"SELECT day,COUNT(*) FROM user_days WHERE day>=? AND {CUSTOMERS} GROUP BY day", (labels[0],)).fetchall())
    return [{"day": d, "new": new.get(d, 0), "active": active.get(d, 0) if since and d >= since else None, "buyers": buyers.get(d, 0), "new_subscribers": began.get(d, 0)} for d in labels]
