"""「AI 分身」: everything kept about one fan (Repository: the only module that reads or writes these tables).

A fan is keyed by their own id, never by the browser session: `redeem` in app/main.py replaces
session ids, so a session key would lose a real customer's memory. Today fans are only names the
admin makes up to test with.
"""
import uuid

from .access import now

MAX_NAME = 20


def add(con, creator_id, name) -> str:
    name = " ".join(name.split())
    if not 0 < len(name) <= MAX_NAME:
        raise ValueError(f"粉丝名字需要 1 到 {MAX_NAME} 个字。")
    fan_id = uuid.uuid4().hex
    if con.execute("INSERT OR IGNORE INTO companion_fans(id,creator_id,name,created_at) VALUES(?,?,?,?)",
                   (fan_id, creator_id, name, now())).rowcount == 0:
        raise LookupError("已经有这个名字的粉丝了。")
    return fan_id


def get(con, fan_id) -> dict | None:
    row = con.execute("SELECT * FROM companion_fans WHERE id=?", (fan_id,)).fetchone()
    return dict(row) if row else None


def names(con, creator_id) -> list:
    return [dict(r) for r in con.execute("SELECT id,name FROM companion_fans WHERE creator_id=? ORDER BY created_at,rowid", (creator_id,))]


def mark_underage(con, fan_id):
    con.execute("UPDATE companion_fans SET underage=1 WHERE id=?", (fan_id,))


# ---- what was said -----------------------------------------------------------

def messages(con, fan_id, limit=200) -> list:
    """The latest messages, oldest first, each reply with its rating."""
    rows = con.execute("SELECT m.id,m.role,m.content,m.created_at,r.vote FROM companion_messages m "
                       "LEFT JOIN companion_ratings r ON r.message_id=m.id WHERE m.fan_id=? ORDER BY m.id DESC LIMIT ?", (fan_id, limit))
    return [dict(r) for r in rows][::-1]


def say(con, fan_id, role, content, model=None, persona_version=None) -> int:
    return con.execute("INSERT INTO companion_messages(fan_id,role,content,model,persona_version,created_at) VALUES(?,?,?,?,?,?)",
                       (fan_id, role, content, model, persona_version, now())).lastrowid


def unsay(con, message_id) -> bool:
    return con.execute("DELETE FROM companion_messages WHERE id=?", (message_id,)).rowcount > 0
