"""The background of an uploader's page in the new app (Repository).

Hers is shown once the admin agreed; until then, and for who has none, it is the cover of her page. Waiting for a decision
is a state beside the one on show, so a refused picture leaves the old one where it is.
"""
from .access import now


def _row(con, creator_id):
    return con.execute("SELECT * FROM uploader_backgrounds WHERE creator_id=?", (creator_id,)).fetchone()


def shown(con, creator_id) -> str | None:
    row = _row(con, creator_id)
    return row["picture"] if row else None


def is_waiting(con, creator_id) -> bool:
    row = _row(con, creator_id)
    return bool(row and row["waiting"])


def send(con, creator_id, picture, user_id):
    """A private picture, until the admin agrees. A newer one takes the place of one that still waits."""
    con.execute("INSERT INTO uploader_backgrounds(creator_id,waiting,sent_by,sent_at) VALUES(?,?,?,?) ON CONFLICT(creator_id) DO UPDATE SET waiting=excluded.waiting,sent_by=excluded.sent_by,sent_at=excluded.sent_at",
                (creator_id, picture, user_id, now()))


def waiting(con) -> list:
    return [dict(row) for row in con.execute("SELECT b.creator_id,b.waiting picture,b.sent_at,u.username sent_by FROM uploader_backgrounds b LEFT JOIN users u ON u.id=b.sent_by WHERE b.waiting IS NOT NULL ORDER BY b.sent_at")]


def decide(con, creator_id, ok) -> bool:
    row = _row(con, creator_id)
    if not row or not row["waiting"]:
        return False
    if ok:
        con.execute("UPDATE page_media SET kind='public' WHERE id=?", (row["waiting"],))
        con.execute("UPDATE uploader_backgrounds SET picture=waiting,waiting=NULL WHERE creator_id=?", (creator_id,))
    else:
        con.execute("UPDATE uploader_backgrounds SET waiting=NULL WHERE creator_id=?", (creator_id,))
        con.execute("DELETE FROM page_media WHERE id=? AND kind='private'", (row["waiting"],))
    return True
