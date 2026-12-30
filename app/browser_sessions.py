"""Browser sessions: one row per browser, with the account it is logged in to, if any.

A session is worth something: it holds what was bought without an account. So logging out only takes the account off it,
and a browser that gets a new session (after a login or a recovery) takes everything along. Functions take an open connection.
"""
import secrets

from . import order_clients, stats
from .access import now, token_hash


def start(con, days, user_id=None, guest_visitor=None) -> tuple:
    """(cookie, session id, page token)"""
    raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    sid = token_hash(raw)
    con.execute("INSERT INTO sessions(id,csrf_token,expires_at,user_id,guest_visitor) VALUES(?,?,?,?,?)", (sid, csrf, now() + days * 86400, user_id, guest_visitor))
    return raw, sid, csrf


def get(con, session_id) -> dict:
    return dict(con.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone())


def replace(con, old, days, **login) -> tuple:
    """A new session for the same browser. The old one ends, so whoever else knew its cookie is left with nothing."""
    before = get(con, old)
    raw, sid, csrf = start(con, days, **{"user_id": before["user_id"], "guest_visitor": before["guest_visitor"], **login})
    con.execute("UPDATE session_purchases SET session_id=? WHERE session_id=?", (sid, old))
    con.execute("UPDATE orders SET session_id=? WHERE session_id=?", (sid, old))
    order_clients.moved(con, old, sid)
    stats.moved(con, old, sid)
    con.execute("UPDATE sessions SET expires_at=0,user_id=NULL WHERE id=?", (old,))
    return raw, sid, csrf


def remember_guest(con, session_id, visitor_id):
    con.execute("UPDATE sessions SET guest_visitor=? WHERE id=?", (visitor_id, session_id))


def log_out(con, session_id):
    con.execute("UPDATE sessions SET user_id=NULL,guest_visitor=NULL WHERE id=?", (session_id,))


def log_out_everywhere(con, user_id, but=None):
    con.execute("UPDATE sessions SET user_id=NULL,guest_visitor=NULL WHERE user_id=? AND id IS NOT ?", (user_id, but))
