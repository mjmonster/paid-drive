"""A/B test assignment: which page (A, the current profile page, or B, the plain
price-button page) a browser sees at a page's unchanged URL.

A browser's first draw is stored, so it keeps its page across visits and when the
admin changes the split. Pausing or switching a test off shows everyone page A
but keeps the draws, so resuming puts each browser back where it was. Browsers are
identified by the same one-way session hash the page statistics use.
"""
import secrets

from .access import now
from .stats import visitor_id

STATUSES = ("off", "running", "paused")


def settings(con, mode: str, collection_id: str) -> dict:
    row = con.execute("SELECT status,b_percent FROM experiments WHERE mode=? AND collection_id=?",
                      (mode, collection_id)).fetchone()
    return {"status": row["status"], "b_percent": row["b_percent"]} if row else {"status": "off", "b_percent": 50}


def configure(con, mode: str, collection_id: str, *, status: str, b_percent: int):
    if status not in STATUSES:
        raise ValueError("测试状态不正确。")
    if not isinstance(b_percent, int) or isinstance(b_percent, bool) or not 0 <= b_percent <= 100:
        raise ValueError("B 页面比例需要是 0–100 的整数。")
    con.execute("INSERT INTO experiments(mode,collection_id,status,b_percent,updated_at) VALUES(?,?,?,?,?) "
                "ON CONFLICT(mode,collection_id) DO UPDATE SET status=excluded.status,"
                "b_percent=excluded.b_percent,updated_at=excluded.updated_at",
                (mode, collection_id, status, b_percent, now()))


def assigned(con, mode: str, collection_id: str, session_id: str):
    """The page this browser was given on this page's test, or None. Never draws."""
    row = con.execute("SELECT variant FROM experiment_assignments WHERE mode=? AND collection_id=? AND visitor=?",
                      (mode, collection_id, visitor_id(session_id))).fetchone()
    return row["variant"] if row else None


def assign(con, mode: str, collection_id: str, session_id: str) -> str:
    """'a' or 'b'. Draws and stores a page only while the test is running."""
    config = settings(con, mode, collection_id)
    if config["status"] != "running":
        return "a"
    existing = assigned(con, mode, collection_id, session_id)
    if existing:
        return existing
    variant = "b" if secrets.randbelow(100) < config["b_percent"] else "a"
    con.execute("INSERT INTO experiment_assignments(mode,collection_id,visitor,variant,assigned_at) VALUES(?,?,?,?,?)",
                (mode, collection_id, visitor_id(session_id), variant, now()))
    return variant
