"""Our own page statistics: a daily funnel per account page (collection).

Visits are recorded by the public page itself (view, pay-button tap); orders and
revenue come from the order records, so money figures are exact. One row per
browser, page and day holds that browser's counters, so unique visitors is a
row count. The browser is identified only by a one-way hash of its session id.
Days follow China time; demo and live are counted apart.
"""
from datetime import datetime, timedelta, timezone
import hashlib

from .access import now

CHINA = timezone(timedelta(hours=8))
KINDS = {"view": "views", "pay_tap": "pay_taps"}
MAX_DAYS = 90


def day_of(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, CHINA).strftime("%Y-%m-%d")


def _visitor(session_id: str) -> str:
    return hashlib.sha256(("page-stats:" + session_id).encode()).hexdigest()[:32]


def record(con, mode: str, collection_id: str, session_id: str, kind: str, timestamp: int | None = None):
    column = KINDS[kind]
    con.execute(f"INSERT INTO page_visits(day,mode,collection_id,visitor,{column}) VALUES(?,?,?,?,1) "
                f"ON CONFLICT(day,mode,collection_id,visitor) DO UPDATE SET {column}={column}+1",
                (day_of(timestamp or now()), mode, collection_id, _visitor(session_id)))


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
