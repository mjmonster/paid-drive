"""Uploader accounts: which account may look after which page (Repository).

An account becomes an uploader's only through a link the admin makes for one page. The link works once, for a week, and
is kept only as a hash. Uploaders cannot edit anything yet: the portal asks `page_editor` in app/admin_web.py.
"""
import secrets
import uuid

from .access import now, token_hash

INVITE_SECONDS = 7 * 86400


def invite(con, creator_id, admin) -> str:
    raw = secrets.token_urlsafe(32)
    con.execute("INSERT INTO uploader_invites(id,token_hash,creator_id,created_by,created_at,expires_at) VALUES(?,?,?,?,?,?)",
                (uuid.uuid4().hex, token_hash(raw), creator_id, admin, now(), now() + INVITE_SECONDS))
    return raw


def invited_to(con, raw) -> str | None:
    """The page an unused link is for."""
    row = con.execute("SELECT creator_id FROM uploader_invites WHERE token_hash=? AND used_at IS NULL AND expires_at>?", (token_hash(raw), now())).fetchone()
    return row["creator_id"] if row else None


def accept(con, raw, user_id) -> str | None:
    creator_id = invited_to(con, raw)
    if creator_id:
        con.execute("UPDATE uploader_invites SET used_at=? WHERE token_hash=?", (now(), token_hash(raw)))
        con.execute("INSERT OR IGNORE INTO uploader_pages(user_id,creator_id,created_at) VALUES(?,?,?)", (user_id, creator_id, now()))
    return creator_id


def pages_of(con, user_id) -> list:
    return [r["creator_id"] for r in con.execute("SELECT creator_id FROM uploader_pages WHERE user_id=? ORDER BY created_at,rowid", (user_id,))]


def remove(con, user_id, creator_id) -> bool:
    return con.execute("DELETE FROM uploader_pages WHERE user_id=? AND creator_id=?", (user_id, creator_id)).rowcount > 0


def cancel(con, invite_id) -> bool:
    return con.execute("DELETE FROM uploader_invites WHERE id=? AND used_at IS NULL", (invite_id,)).rowcount > 0


def listing(con) -> dict:
    return {"uploaders": [dict(r) for r in con.execute("SELECT p.user_id,p.creator_id,p.created_at,u.username FROM uploader_pages p JOIN users u ON u.id=p.user_id ORDER BY p.created_at,p.rowid")],
            "invites": [dict(r) for r in con.execute("SELECT id,creator_id,created_at,expires_at FROM uploader_invites WHERE used_at IS NULL AND expires_at>? ORDER BY created_at,rowid", (now(),))]}
