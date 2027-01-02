"""What someone at customer service has to look at (Repository): reports, signs of self-harm, and fans who say they are under
18. A case names a message; its words are shown only by ``look``, and the route that calls it writes that down."""
import uuid

from .access import now

REPORT, CRISIS, MINOR = "report", "crisis", "minor"
AROUND = 10   # messages before and after the one it is about


def open_for(con, kind, message_id, by_side=None, by_user=None, reason=""):
    """One open case of a kind for a conversation; a report, one for each message and person."""
    conversation_id = con.execute("SELECT conversation_id FROM direct_messages WHERE id=?", (message_id,)).fetchone()["conversation_id"]
    known = con.execute("SELECT 1 FROM direct_cases WHERE kind=? AND " + ("message_id=? AND by_user=?" if kind == REPORT else "conversation_id=? AND closed_at IS NULL"),
                        (kind, message_id, by_user) if kind == REPORT else (kind, conversation_id)).fetchone()
    if not known:
        con.execute("INSERT INTO direct_cases(id,kind,conversation_id,message_id,by_side,by_user,reason,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (uuid.uuid4().hex, kind, conversation_id, message_id, by_side, by_user, reason, now()))


def listing(con) -> list:
    """Open ones, signs of self-harm first, then the oldest. Who it is about, never what was said."""
    return [dict(r) for r in con.execute(
        "SELECT x.id,x.kind,x.by_side,x.reason,x.created_at,c.user_id,c.creator_id,u.username FROM direct_cases x JOIN direct_conversations c ON c.id=x.conversation_id JOIN users u ON u.id=c.user_id "
        "WHERE x.closed_at IS NULL ORDER BY x.kind<>'crisis',x.created_at,x.rowid")]


def get(con, case_id) -> dict | None:
    row = con.execute("SELECT * FROM direct_cases WHERE id=? AND closed_at IS NULL", (case_id,)).fetchone()
    return dict(row) if row else None


def look(con, case) -> list:
    """The message and those around it, also when it was removed: that is what has to be judged."""
    ids = [r["id"] for part, order in (("<", "DESC"), (">=", "")) for r in con.execute(
        f"SELECT id FROM direct_messages WHERE conversation_id=? AND id{part}? ORDER BY id {order} LIMIT ?", (case["conversation_id"], case["message_id"], AROUND + (part == ">=")))]
    rows = con.execute(f"SELECT m.*,u.username author FROM direct_messages m JOIN users u ON u.id=m.author_id WHERE m.id IN ({','.join('?' * len(ids))}) ORDER BY m.id", ids)
    return [{"id": r["id"], "side": r["side"], "author": r["author"], "text": r["text"], "at": r["created_at"], "removed": bool(r["removed_at"]), "about": r["id"] == case["message_id"]} for r in rows]


def close(con, case_id, admin) -> bool:
    return con.execute("UPDATE direct_cases SET closed_at=?,closed_by=? WHERE id=? AND closed_at IS NULL", (now(), admin, case_id)).rowcount > 0
