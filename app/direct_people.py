"""What the chat knows about a person (Repository): which words they agreed to, whether they said they are under 18, and
whether customer service took their voice. One for all uploaders. Functions take an open connection."""
from . import companion_visitors as visitors
from .access import now


def _row(con, user_id):
    return con.execute("SELECT * FROM direct_people WHERE user_id=?", (user_id,)).fetchone()


def _set(con, user_id, **values):
    con.execute("INSERT OR IGNORE INTO direct_people(user_id) VALUES(?)", (user_id,))
    con.execute(f"UPDATE direct_people SET {','.join(name + '=?' for name in values)} WHERE user_id=?", (*values.values(), user_id))


def agree(con, user_id, agreement_id):
    _set(con, user_id, agreed_to=agreement_id, agreed_at=now())


def agreed_to(con, user_id) -> str | None:
    row = _row(con, user_id)
    return row["agreed_to"] if row else None


def is_minor(con, user_id) -> bool:
    """Said here, or earlier in the AI chat. A mark made here does not touch the AI chat."""
    row, visitor = _row(con, user_id), visitors.of_user(con, user_id)
    return bool(row and row["underage_at"]) or bool(visitor and visitor["underage"])


def set_minor(con, user_id, on):
    _set(con, user_id, underage_at=now() if on else None)


def muted(con, user_id) -> str | None:
    """Why, in words for them; None when they may write."""
    row = _row(con, user_id)
    return row["muted_reason"] if row and row["muted_at"] else None


def mute(con, user_id, reason, admin):
    _set(con, user_id, muted_at=now() if reason else None, muted_reason=reason, muted_by=admin if reason else None)


def restricted(con) -> list:
    """Everyone who was muted or said they are under 18, for the portal."""
    return [dict(r) for r in con.execute("SELECT p.user_id,u.username,p.underage_at,p.muted_at,p.muted_reason,p.muted_by FROM direct_people p JOIN users u ON u.id=p.user_id "
                                         "WHERE p.underage_at IS NOT NULL OR p.muted_at IS NOT NULL ORDER BY MAX(COALESCE(p.underage_at,0),COALESCE(p.muted_at,0)) DESC")]
