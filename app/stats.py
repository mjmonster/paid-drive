"""Our own page statistics: a daily funnel per account page (collection).

Visits are recorded by the public page itself (view, pay-button tap); orders and
revenue come from the order records, so money figures are exact. One row per
browser, page and day holds that browser's counters, so unique visitors is a
row count. The browser is identified only by a one-way hash of its session id.
Days follow China time; demo and live are counted apart.
"""
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from statistics import median

from . import sources
from .access import now

CHINA = timezone(timedelta(hours=8))
KINDS = {"view": "views", "pay_tap": "pay_taps"}
MAX_DAYS = 90
QUICK_LEAVE_SECONDS = 10  # gone before this: the visitor saw little more than the first screen


def day_of(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, CHINA).strftime("%Y-%m-%d")


def window(days: int) -> tuple[str, str]:
    """The first and the last of the latest ``days`` China days."""
    today = datetime.fromtimestamp(now(), CHINA).date()
    return (today - timedelta(days=max(1, min(int(days), MAX_DAYS)) - 1)).isoformat(), today.isoformat()


def days_of(days: int) -> list[str]:
    """The latest ``days`` China days, oldest first."""
    first = date.fromisoformat(window(days)[0])
    return [(first + timedelta(days=n)).isoformat() for n in range(max(1, min(int(days), MAX_DAYS)))]


def start_of(day: str) -> int:
    """When that China day began."""
    return int(datetime.fromisoformat(day).replace(tzinfo=CHINA).timestamp())


def visitor_id(session_id: str) -> str:
    return hashlib.sha256(("page-stats:" + session_id).encode()).hexdigest()[:32]


def record(con, mode: str, collection_id: str, session_id: str, kind: str, timestamp: int | None = None,
           source: str | None = None):
    """``source`` is kept only on a browser's very first visit: it says what brought the visitor here."""
    column, visitor = KINDS[kind], visitor_id(session_id)
    if source:
        con.execute("INSERT OR IGNORE INTO visitor_sources(mode,visitor,source) SELECT ?,?,? "
                    "WHERE NOT EXISTS (SELECT 1 FROM page_visits WHERE mode=? AND visitor=?)", (mode, visitor, source, mode, visitor))
    con.execute(f"INSERT INTO page_visits(day,mode,collection_id,visitor,{column}) VALUES(?,?,?,?,1) "
                f"ON CONFLICT(day,mode,collection_id,visitor) DO UPDATE SET {column}={column}+1",
                (day_of(timestamp or now()), mode, collection_id, visitor))
    if kind == "view":   # measured from here on: a visit that never reports time lasted 0 seconds
        con.execute("UPDATE page_visits SET seconds=COALESCE(seconds,0) WHERE day=? AND mode=? AND collection_id=? AND visitor=?",
                    (day_of(timestamp or now()), mode, collection_id, visitor))


def moved(con, old_session: str, new_session: str):
    """The browser got a new session: it stays the same visitor, with the same page of a running test."""
    for table in ("page_visits", "visitor_sources", "experiment_assignments", "social_steps", "register_steps"):
        con.execute(f"UPDATE {table} SET visitor=? WHERE visitor=?", (visitor_id(new_session), visitor_id(old_session)))


def add_stay(con, mode: str, collection_id: str, session_id: str, seconds: int):
    """Add time to this browser's latest visit to the page, so a stay past midnight belongs to the day it
    began. Without a reported visit there is nothing to add to: time alone never makes a visitor."""
    visitor = visitor_id(session_id)
    con.execute("UPDATE page_visits SET seconds=COALESCE(seconds,0)+? WHERE mode=? AND collection_id=? AND visitor=? "
                "AND day=(SELECT MAX(day) FROM page_visits WHERE mode=? AND collection_id=? AND visitor=?)",
                (seconds, *(mode, collection_id, visitor) * 2))


def _stays(con, scope: str, window) -> list:
    """Each browser's seconds per day, over every page in scope: [{day, source, seconds}]."""
    return con.execute("SELECT v.day,s.source,v.seconds FROM (SELECT day,visitor,SUM(seconds) seconds FROM page_visits "
                       f"WHERE mode=? AND day BETWEEN ? AND ?{scope} AND seconds IS NOT NULL GROUP BY day,visitor) v "
                       "LEFT JOIN visitor_sources s ON s.mode=? AND s.visitor=v.visitor", (*window, window[0])).fetchall()


def _stay(stays) -> dict:
    """The median, not the average: one tab left open for an hour would pull an average up.
    None when no visit was measured."""
    seconds = [r["seconds"] for r in stays]
    if not seconds:
        return {"stay_seconds": None, "quick_leave": None}
    return {"stay_seconds": round(median(seconds)),
            "quick_leave": round(sum(s < QUICK_LEAVE_SECONDS for s in seconds) / len(seconds), 4)}


# Every sale: what was bought for good, and subscriptions on the page they were bought on. A subscription has no browser
# session of its own, but the browser it was ordered with (app/order_clients.py), under the same number as its visits.
_SALES = """(SELECT mode,collection_id,session_id,NULL browser,created_at,paid_at,status,amount_cents,ab_page,variant,offer_id,0 subscription FROM orders
UNION ALL SELECT s.mode,s.bought_on,NULL,COALESCE(c.browser,'account:'||s.user_id),s.created_at,s.paid_at,s.status,s.amount_cents,s.ab_page,s.variant,NULL,1
FROM subscriptions s LEFT JOIN order_clients c ON c.reference=s.reference)"""


def _buyer(sale) -> str:
    return sale["browser"] or visitor_id(sale["session_id"])


def _cell(**found):
    return {**dict.fromkeys(("views", "visitors", "new_visitors", "tapped", "orders", "paid", "buyers", "converted", "revenue_cents", "subscription_cents"), 0), **found}


def _rated(cell):
    """Conversion: of the browsers that visited, how many bought. Orders without a reported visit
    count as sales but not here, so it never passes 100%."""
    cell["conversion"] = round(cell["converted"] / cell["visitors"], 4) if cell["visitors"] else None
    return cell


_VISITS = ("SUM(views) views,COUNT(DISTINCT visitor) visitors,COUNT(DISTINCT CASE WHEN pay_taps>0 THEN visitor END) tapped "
           "FROM page_visits WHERE mode=? AND day BETWEEN ? AND ?")


def report(con, mode: str, days: int, collection_id: str | None = None, timestamp: int | None = None) -> dict:
    """The visitor funnel over the last ``days`` China days, for one page or (None) the whole site:
    {"days": [{day, ...}], "totals": {...}, "sources": [{source, label, ...}]}. The sources add up to the totals.

    ``totals`` counts each browser once over the whole period, so it is not the sum of the days.
    A new visitor is a browser never seen before (on that page, when one is asked for).
    """
    days = max(1, min(int(days), MAX_DAYS))
    today = datetime.fromtimestamp(timestamp or now(), CHINA).date()
    labels = [(today - timedelta(days=offset)).isoformat() for offset in range(days - 1, -1, -1)]
    start = start_of(labels[0])
    scope, only = (" AND collection_id=?", (collection_id,)) if collection_id else ("", ())
    window = (mode, labels[0], labels[-1], *only)

    found = con.execute(f"SELECT {_VISITS}{scope}", window).fetchone()
    totals = _cell(views=found["views"] or 0, visitors=found["visitors"], tapped=found["tapped"])
    table = {d: _cell() for d in labels}
    for r in con.execute(f"SELECT day,{_VISITS}{scope} GROUP BY day", window):
        table[r["day"]].update(views=r["views"], visitors=r["visitors"], tapped=r["tapped"])
    for r in con.execute(f"SELECT first,COUNT(*) n FROM (SELECT MIN(day) first FROM page_visits WHERE mode=?{scope} GROUP BY visitor) "
                         "WHERE first BETWEEN ? AND ? GROUP BY first", (mode, *only, labels[0], labels[-1])):
        table[r["first"]]["new_visitors"] = r["n"]
        totals["new_visitors"] += r["n"]

    channels = {}
    channel = lambda source: channels.setdefault(source or sources.UNRECORDED, _cell())
    for r in con.execute(
            "SELECT s.source,COUNT(*) visitors,SUM(v.tapped) tapped,SUM(v.first>=?) new_visitors FROM ("
            "SELECT visitor,MAX(day>=? AND pay_taps>0) tapped,MIN(day) first,MAX(day) last FROM page_visits "
            f"WHERE mode=? AND day<=?{scope} GROUP BY visitor) v LEFT JOIN visitor_sources s ON s.mode=? AND s.visitor=v.visitor "
            "WHERE v.last>=? GROUP BY s.source", (labels[0], labels[0], mode, labels[-1], *only, mode, labels[0])):
        channel(r["source"]).update(visitors=r["visitors"], tapped=r["tapped"], new_visitors=r["new_visitors"])

    buyers, spent = {}, {}   # browser -> the days it paid on, and how much
    for r in con.execute(f"SELECT * FROM {_SALES} "
                         f"WHERE mode=? AND (created_at>=? OR paid_at>=?){scope}", (mode, start, start, *only)):
        created, paid = table.get(day_of(r["created_at"])), table.get(day_of(r["paid_at"])) if r["paid_at"] else None
        if created:
            for cell in (created, totals):
                cell["orders"] += 1
        if r["status"] == "paid" and paid:
            visitor, subscribed = _buyer(r), r["amount_cents"] * r["subscription"]
            buyers.setdefault(visitor, set()).add(day_of(r["paid_at"]))
            spent.setdefault(visitor, []).append((r["amount_cents"], subscribed))
            for cell in (paid, totals):
                cell["paid"] += 1
                cell["revenue_cents"] += r["amount_cents"]
                cell["subscription_cents"] += subscribed
    names = json.dumps(list(buyers))
    came_from = {r["visitor"]: r["source"] for r in con.execute(
        "SELECT visitor,source FROM visitor_sources WHERE mode=? AND visitor IN (SELECT value FROM json_each(?))", (mode, names))}
    visited = {}
    for r in con.execute(f"SELECT DISTINCT visitor,day FROM page_visits WHERE mode=? AND day BETWEEN ? AND ?{scope} "
                         "AND visitor IN (SELECT value FROM json_each(?))", (*window, names)):
        visited.setdefault(r["visitor"], set()).add(r["day"])
    totals.update(buyers=len(buyers), converted=len(visited))
    for visitor, paid_days in buyers.items():
        cell = channel(came_from.get(visitor))
        cell["buyers"] += 1
        cell["converted"] += visitor in visited
        cell["paid"] += len(spent[visitor])
        cell["revenue_cents"] += sum(amount for amount, _ in spent[visitor])
        cell["subscription_cents"] += sum(subscribed for _, subscribed in spent[visitor])
        for d in paid_days:
            table[d]["buyers"] += 1
            table[d]["converted"] += d in visited.get(visitor, ())
    stays = _stays(con, scope, window)
    totals.update(_stay(stays))
    for d in labels:
        table[d].update(_stay([r for r in stays if r["day"] == d]))
    for key, cell in channels.items():
        cell.update(_stay([r for r in stays if (r["source"] or sources.UNRECORDED) == key]))
    noted = sources.notes(con)
    return {"days": [dict(day=d, **_rated(table[d])) for d in labels], "totals": _rated(totals),
            "sources": [dict(source=key, label=sources.label(key, noted), **_rated(cell))
                        for key, cell in sorted(channels.items(), key=lambda c: (-c[1]["visitors"], -c[1]["revenue_cents"], c[0]))]}


# --- A/B test report -------------------------------------------------------
MIN_VISITORS_PER_PAGE = 100  # below this the verdict reads "not enough data yet"


def two_proportion_p(successes_a: int, total_a: int, successes_b: int, total_b: int):
    """Two-sided p-value that two conversion rates differ only by chance (pooled z-test)."""
    if not total_a or not total_b:
        return None
    pooled = (successes_a + successes_b) / (total_a + total_b)
    spread = math.sqrt(pooled * (1 - pooled) * (1 / total_a + 1 / total_b))
    if spread == 0:
        return 1.0
    z = (successes_b / total_b - successes_a / total_a) / spread
    return math.erfc(abs(z) / math.sqrt(2))


def _ab_empty():
    return {"visitors": 0, "tapped": 0, "orders": 0, "paid": 0, "buyers": 0, "revenue_cents": 0}


def ab_report(con, mode: str, collection_id: str, offers, days: int, timestamp: int | None = None) -> dict:
    """Page A vs page B on one page's test over the last ``days`` China days.

    Visitors are browsers first given a page in the window; tapped, from the page's
    own pay-button events; orders, buyers (paying browsers) and revenue, from orders
    created in the window while the browser was in this test. ``offers`` names B's
    current buttons; a deleted button still shows, under its id.
    """
    days = max(1, min(int(days), MAX_DAYS))
    today = datetime.fromtimestamp(timestamp or now(), CHINA).date()
    labels = [(today - timedelta(days=offset)).isoformat() for offset in range(days - 1, -1, -1)]
    start = start_of(labels[0])
    variants = {"a": _ab_empty(), "b": _ab_empty()}
    daily = {d: {"a": _ab_empty(), "b": _ab_empty()} for d in labels}

    group = {}
    for row in con.execute("SELECT visitor,variant,assigned_at FROM experiment_assignments "
                           "WHERE mode=? AND collection_id=? AND assigned_at>=?", (mode, collection_id, start)):
        group[row["visitor"]] = row["variant"]
        variants[row["variant"]]["visitors"] += 1
        daily[day_of(row["assigned_at"])][row["variant"]]["visitors"] += 1
    for row in con.execute("SELECT DISTINCT visitor FROM page_visits WHERE mode=? AND collection_id=? AND day>=? AND pay_taps>0",
                           (mode, collection_id, labels[0])):
        if row["visitor"] in group:
            variants[group[row["visitor"]]]["tapped"] += 1

    names = {o["id"]: o["label"] for o in offers}
    by_offer, buyers = {}, {"a": set(), "b": set()}
    for row in con.execute(f"SELECT * FROM {_SALES} "
                           "WHERE mode=? AND ab_page=? AND created_at>=? ORDER BY created_at",
                           (mode, collection_id, start)):
        side, cells = row["variant"], (variants[row["variant"]], daily[day_of(row["created_at"])][row["variant"]])
        for cell in cells:
            cell["orders"] += 1
        if row["offer_id"]:
            by_offer.setdefault(row["offer_id"], {"id": row["offer_id"], "label": names.get(row["offer_id"], row["offer_id"]),
                                                  "orders": 0, "paid": 0, "revenue_cents": 0})["orders"] += 1
        if row["status"] == "paid":
            buyers[side].add(_buyer(row))
            for cell in cells:
                cell["paid"] += 1
                cell["revenue_cents"] += row["amount_cents"]
            if row["offer_id"]:
                by_offer[row["offer_id"]]["paid"] += 1
                by_offer[row["offer_id"]]["revenue_cents"] += row["amount_cents"]

    for side, cell in variants.items():
        cell["buyers"] = len(buyers[side])
        cell["conversion"] = round(cell["buyers"] / cell["visitors"], 4) if cell["visitors"] else None
        cell["revenue_per_visitor_cents"] = round(cell["revenue_cents"] / cell["visitors"]) if cell["visitors"] else None

    a, b = variants["a"], variants["b"]
    p_value = two_proportion_p(a["buyers"], a["visitors"], b["buyers"], b["visitors"])
    enough = min(a["visitors"], b["visitors"]) >= MIN_VISITORS_PER_PAGE
    leader = None
    if enough and p_value is not None and p_value < 0.05:
        leader = "b" if b["conversion"] > a["conversion"] else "a"
    order = [o["id"] for o in offers]
    return {"days": [dict(day=d, **daily[d]) for d in labels], "variants": variants,
            "offers": sorted(by_offer.values(), key=lambda o: order.index(o["id"]) if o["id"] in order else len(order)),
            "verdict": {"enough_data": enough, "p_value": round(p_value, 5) if p_value is not None else None,
                        "leader": leader, "min_visitors": MIN_VISITORS_PER_PAGE}}
