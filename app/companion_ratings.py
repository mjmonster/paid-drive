"""「AI 分身」: what was thought of each reply, for improving the persona.

A rating is a copy of the reply and what it answered, because the reply itself may be replaced.
"""
from .access import now


def rate(con, message_id, vote) -> bool:
    """One vote per reply; voting again changes it. False when there is no such reply."""
    reply = con.execute("SELECT * FROM companion_messages WHERE id=? AND role='assistant'", (message_id,)).fetchone()
    if not reply:
        return False
    said = con.execute("SELECT role,content FROM companion_messages WHERE fan_id=? AND id<? ORDER BY id DESC LIMIT 1",
                       (reply["fan_id"], message_id)).fetchone()
    con.execute("INSERT INTO companion_ratings(fan_id,message_id,vote,said,reply,model,persona_version,created_at) VALUES(?,?,?,?,?,?,?,?) "
                "ON CONFLICT(message_id) DO UPDATE SET vote=excluded.vote,created_at=excluded.created_at",
                (reply["fan_id"], message_id, vote, said["content"] if said and said["role"] == "user" else "",
                 reply["content"], reply["model"], reply["persona_version"], now()))
    return True


def listing(con, creator_id, limit=200) -> list:
    rows = con.execute("SELECT r.id,r.vote,r.said,r.reply,r.model,r.persona_version,r.created_at,f.name fan FROM companion_ratings r "
                       "JOIN companion_fans f ON f.id=r.fan_id WHERE f.creator_id=? ORDER BY r.id DESC LIMIT ?", (creator_id, limit))
    return [dict(r) for r in rows]


def delete(con, rating_id) -> bool:
    return con.execute("DELETE FROM companion_ratings WHERE id=?", (rating_id,)).rowcount > 0
