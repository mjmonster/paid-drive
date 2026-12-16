"""Our own page statistics: a daily funnel per account page (collection).

Visits are recorded by the public page itself (view, pay-button tap); orders and
revenue come from the order records, so money figures are exact. One row per
browser, page and day holds that browser's counters, so unique visitors is a
row count. The browser is identified only by a one-way hash of its session id.
Days follow China time; demo and live are counted apart.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import math

from .access import now

CHINA = timezone(timedelta(hours=8))
KINDS = {"view": "views", "pay_tap": "pay_taps"}
MAX_DAYS = 90


def day_of(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, CHINA).strftime("%Y-%m-%d")


def visitor_id(session_id: str) -> str:
    return hashlib.sha256(("page-stats:" + session_id).encode()).hexdigest()[:32]


def record(con, mode: str, collection_id: str, session_id: str, kind: str, timestamp: int | None = None):
    column = KINDS[kind]
    con.execute(f"INSERT INTO page_visits(day,mode,collection_id,visitor,{column}) VALUES(?,?,?,?,1) "
                f"ON CONFLICT(day,mode,collection_id,visitor) DO UPDATE SET {column}={column}+1",
                (day_of(timestamp or now()), mode, collection_id, visitor_id(session_id)))


def _empty():
    return {"views": 0, "visitors": 0, "tapped": 0, "orders": 0, "paid": 0, "revenue_cents": 0}


def report(con, mode: str, collections, days: int, timestamp: int | None = None) -> dict:
    """{"days": [...], "pages": [{collection_id, slug, title, days: [...], totals}], "total": {...}}"""
    days = max(1, min(int(days), MAX_DAYS))
    today = datetime.fromtimestamp(timestamp or now(), CHINA).date()
    labels = [(today - timedelta(days=offset)).isoformat() for offset in range(days - 1, -1, -1)]
    first = labels[0]
    start = int(datetime.fromisoformat(first).replace(tzinfo=CHINA).timestamp())
    table = {c["id"]: {d: _empty() for d in labels} for c in collections}

    for row in con.execute("SELECT day,collection_id,SUM(views) v,COUNT(*) n,SUM(pay_taps>0) t FROM page_visits "
                           "WHERE mode=? AND day>=? GROUP BY day,collection_id", (mode, first)):
        cell = table.get(row["collection_id"], {}).get(row["day"])
        if cell:
            cell.update(views=row["v"], visitors=row["n"], tapped=row["t"])
    for row in con.execute("SELECT collection_id,created_at,paid_at,status,amount_cents FROM orders "
                           "WHERE mode=? AND (created_at>=? OR paid_at>=?)", (mode, start, start)):
        pages = table.get(row["collection_id"])
        if pages is None:
            continue
        created = pages.get(day_of(row["created_at"]))
        if created:
            created["orders"] += 1
        if row["status"] == "paid" and row["paid_at"]:
            paid = pages.get(day_of(row["paid_at"]))
            if paid:
                paid["paid"] += 1
                paid["revenue_cents"] += row["amount_cents"]

    def summed(cells):
        out = _empty()
        for cell in cells:
            for key in out:
                out[key] += cell[key]
        return out

    pages = [{"collection_id": c["id"], "slug": c["slug"], "title": c["title"],
              "days": [dict(day=d, **table[c["id"]][d]) for d in labels],
              "totals": summed(table[c["id"]].values())} for c in collections]
    return {"days": labels, "pages": pages, "total": summed(page["totals"] for page in pages)}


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
    start = int(datetime.fromisoformat(labels[0]).replace(tzinfo=CHINA).timestamp())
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
    for row in con.execute("SELECT session_id,variant,offer_id,status,amount_cents,created_at FROM orders "
                           "WHERE mode=? AND ab_page=? AND created_at>=? ORDER BY created_at",
                           (mode, collection_id, start)):
        side, cells = row["variant"], (variants[row["variant"]], daily[day_of(row["created_at"])][row["variant"]])
        for cell in cells:
            cell["orders"] += 1
        if row["offer_id"]:
            by_offer.setdefault(row["offer_id"], {"id": row["offer_id"], "label": names.get(row["offer_id"], row["offer_id"]),
                                                  "orders": 0, "paid": 0, "revenue_cents": 0})["orders"] += 1
        if row["status"] == "paid":
            buyers[side].add(row["session_id"])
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
