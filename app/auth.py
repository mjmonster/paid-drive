"""Admin accounts and admin sessions.

Passwords use scrypt (stdlib). Session cookies carry a random token; only its
SHA-256 is stored, the same scheme as buyer sessions.
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import uuid

from .access import now, token_hash

SESSION_SECONDS = 12 * 3600
_N, _R, _P = 2 ** 14, 8, 1


def _b64(raw):
    return base64.b64encode(raw).decode()


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, base64.b64decode(digest))


# Verified against when the username is unknown, so both failures cost the same time.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def create_admin(db, username: str, password: str):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username or ""):
        raise ValueError("Username must be 3-32 letters, digits, '.', '_' or '-'")
    if len(password or "") < 12:
        raise ValueError("Password must be at least 12 characters")
    try:
        with db.transaction() as con:
            con.execute("INSERT INTO admins(id,username,password_hash,created_at) VALUES(?,?,?,?)",
                        (uuid.uuid4().hex, username, hash_password(password), now()))
    except sqlite3.IntegrityError:
        raise ValueError("That username already exists") from None


def set_password(db, username: str, password: str):
    if len(password or "") < 12:
        raise ValueError("Password must be at least 12 characters")
    with db.transaction() as con:
        if not con.execute("UPDATE admins SET password_hash=? WHERE username=?", (hash_password(password), username)).rowcount:
            raise ValueError("No such admin")
        # A password change signs out every existing admin session.
        con.execute("DELETE FROM admin_sessions WHERE admin_id=(SELECT id FROM admins WHERE username=?)", (username,))


def ensure_admin(db, username: str, password: str):
    """Make .env the source of truth for a preset admin: create it, or reset its
    password (signing out its sessions) when .env holds a different one."""
    with db.connection() as con:
        row = con.execute("SELECT password_hash FROM admins WHERE username=?", (username,)).fetchone()
    if not row:
        create_admin(db, username, password)
    elif not verify_password(password, row["password_hash"]):
        set_password(db, username, password)


def authenticate(db, username: str, password: str):
    with db.connection() as con:
        row = con.execute("SELECT * FROM admins WHERE username=?", (username,)).fetchone()
    ok = verify_password(password, row["password_hash"] if row else _DUMMY_HASH)
    return row if row and ok else None


def open_session(db, admin_id: str):
    raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with db.transaction() as con:
        con.execute("DELETE FROM admin_sessions WHERE expires_at<=?", (now(),))
        con.execute("INSERT INTO admin_sessions(id,admin_id,csrf_token,expires_at) VALUES(?,?,?,?)",
                    (token_hash(raw), admin_id, csrf, now() + SESSION_SECONDS))
    return raw, csrf


def session_for(db, raw: str):
    if not raw:
        return None
    with db.connection() as con:
        return con.execute("SELECT s.*,a.username FROM admin_sessions s JOIN admins a ON a.id=s.admin_id "
                           "WHERE s.id=? AND s.expires_at>?", (token_hash(raw), now())).fetchone()


def close_session(db, raw: str):
    with db.transaction() as con:
        con.execute("DELETE FROM admin_sessions WHERE id=?", (token_hash(raw),))
