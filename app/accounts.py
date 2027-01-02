"""Customer accounts (Repository: the only module that writes these tables).

A user name and a password, after soccer-match-analyzer. A phone number is optional (app/phones.py). An account holds purchases and one chat visitor.
Uploaders are accounts too, tied to pages by an invitation (app/uploaders.py). The admin's login is separate (app/auth.py).

A purchase belongs to at most one account, the first that takes it, and what a browser already held it keeps: nobody
loses anything because someone else logged in on their phone. Functions take an open connection.
"""
import re
import sqlite3
import uuid

from . import browser_sessions as sessions, companion_visitors as visitors
from .access import now

NAME = re.compile(r"[A-Za-z0-9_\u4e00-\u9fa5]{2,20}")
PASSWORD = (8, 64)   # shortest, longest


class Taken(ValueError):
    pass


def check_name(name) -> str:
    name = name.strip()
    if not NAME.fullmatch(name) or name.isdigit():
        raise ValueError("用户名需要 2 到 20 个字，只能用中文、字母、数字和 _，不能全是数字。")
    return name


def check_password(password) -> str:
    if not PASSWORD[0] <= len(password) <= PASSWORD[1]:
        raise ValueError(f"密码需要 {PASSWORD[0]} 到 {PASSWORD[1]} 位。")
    return password


def create(con, name, password_hash, agreed_to) -> str:
    user_id = uuid.uuid4().hex
    try:
        con.execute("INSERT INTO users(id,username,password_hash,agreed_to,created_at,last_login_at) VALUES(?,?,?,?,?,?)", (user_id, name, password_hash, agreed_to, now(), now()))
    except sqlite3.IntegrityError:
        raise Taken("这个用户名已经有人用了，请换一个。") from None
    return user_id


def named(con, name) -> dict | None:
    row = con.execute("SELECT * FROM users WHERE username=?", (name.strip(),)).fetchone()
    return dict(row) if row else None


def claimed(con, who) -> dict | None:
    """The account a user name or an email means. "@" is never in a user name."""
    if "@" not in who:
        return named(con, who)
    row = con.execute("SELECT * FROM users WHERE email=? ORDER BY created_at,rowid", (who.strip().casefold(),)).fetchone()
    return dict(row) if row else None


def get(con, user_id) -> dict | None:
    row = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return dict(row) if row else None


def logged_in(con, user_id):
    con.execute("UPDATE users SET last_login_at=? WHERE id=?", (now(), user_id))


def set_email(con, user_id, email) -> bool:
    """One account per email (owner, 2026-12-30). False when there is no such account. Asked here as well as by the index,
    which waits while accounts from before share one (app/db.py)."""
    if email and con.execute("SELECT 1 FROM users WHERE email=? AND id<>?", (email, user_id)).fetchone():
        raise Taken("这个邮箱已经被使用，请换一个。")
    return bool(con.execute("UPDATE users SET email=? WHERE id=?", (email, user_id)).rowcount)


def set_password(con, user_id, password_hash, but=None, but_chat=""):
    """Signs out every phone, except the one with session ``but`` and chat cookie ``but_chat``."""
    con.execute("UPDATE users SET password_hash=? WHERE id=?", (password_hash, user_id))
    _sign_out(con, user_id, but, but_chat)


def _sign_out(con, user_id, but=None, but_chat=""):
    sessions.log_out_everywhere(con, user_id, but)
    visitors.forget_phones(con, user_id, but_chat)


def switch(con, user_id, on) -> bool:
    """Off: signed out everywhere and unable to log in. Nothing is deleted."""
    if not con.execute("UPDATE users SET disabled_at=? WHERE id=?", (None if on else now(), user_id)).rowcount:
        return False
    if not on:
        _sign_out(con, user_id)
    return True


# ---- what belongs to an account ---------------------------------------------------

_LOOSE = "FROM session_purchases sp WHERE sp.session_id=? AND NOT EXISTS (SELECT 1 FROM user_purchases up WHERE up.purchase_id=sp.purchase_id)"


def loose_purchases(con, session_id) -> int:
    """What this browser bought and no account has yet."""
    return con.execute(f"SELECT COUNT(*) {_LOOSE}", (session_id,)).fetchone()[0]


def take_purchases(con, user_id, session_id):
    con.execute(f"INSERT INTO user_purchases(purchase_id,user_id) SELECT sp.purchase_id,? {_LOOSE}", (user_id, session_id))
    con.execute("UPDATE orders SET user_id=? WHERE session_id=? AND user_id IS NULL AND status='pending'", (user_id, session_id))   # it may still be paid


def purchases(con, user_id, mode) -> list:
    return [dict(r) for r in con.execute(
        "SELECT p.collection_id creator_id,COALESCE(o.tier,'wechat') level,o.reference,p.created_at bought_at FROM user_purchases up JOIN purchases p ON p.id=up.purchase_id "
        "JOIN orders o ON o.id=p.order_id WHERE up.user_id=? AND o.mode=? AND o.status='paid' AND p.revoked_at IS NULL ORDER BY p.created_at DESC,p.id DESC", (user_id, mode))]


# ---- for the admin ------------------------------------------------------------------

PAGE_SIZE = 50


def search(con, q="", offset=0, phone=None) -> dict:
    """``phone``: the keyed hash of what was typed, when that is a phone number (app/phones.py)."""
    where, args = "1", []
    if q.strip():
        where, args = "(instr(lower(u.username),lower(?)) OR instr(u.email,?) OR u.id IN (SELECT user_id FROM user_phones WHERE phone_hash=?))", [q.strip(), q.strip().casefold(), phone]
    total = con.execute(f"SELECT COUNT(*) FROM users u WHERE {where}", args).fetchone()[0]
    rows = con.execute("SELECT u.id,u.username,u.email,u.created_at,u.last_login_at,u.disabled_at IS NOT NULL disabled,(SELECT last4 FROM user_phones h WHERE h.user_id=u.id) phone,"
                       "(SELECT COUNT(*) FROM user_purchases up JOIN purchases p ON p.id=up.purchase_id WHERE up.user_id=u.id AND p.revoked_at IS NULL) purchases "
                       f"FROM users u WHERE {where} ORDER BY u.created_at DESC,u.rowid DESC LIMIT ? OFFSET ?", (*args, PAGE_SIZE, offset))
    return {"users": [{**dict(r), "disabled": bool(r["disabled"])} for r in rows], "total": total}
