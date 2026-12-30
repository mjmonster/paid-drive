"""「AI 分身」: everything kept about one fan (Repository: the only module that reads or writes these tables).

A fan is keyed by their own id, never by the browser session: `redeem` in app/main.py replaces
session ids, so a session key would lose a real customer's memory. Today fans are only names the
admin makes up to test with.
"""
import uuid

from . import companion_stats, order_clients
from .access import now

MAX_NAME = 20
MAX_MEMORIES = 60   # of each kind


def add(con, creator_id, name, on_trial=False, visitor=None, underage=False) -> str:
    name = " ".join(name.split())
    if not 0 < len(name) <= MAX_NAME:
        raise ValueError(f"粉丝名字需要 1 到 {MAX_NAME} 个字。")
    fan_id = uuid.uuid4().hex
    if con.execute("INSERT OR IGNORE INTO companion_fans(id,creator_id,name,on_trial,created_at,visitor,underage) VALUES(?,?,?,?,?,?,?)",
                   (fan_id, creator_id, name, on_trial, now(), visitor, underage)).rowcount == 0:
        raise LookupError("已经有这个名字的粉丝了。")
    return fan_id


def get(con, fan_id) -> dict | None:
    row = con.execute("SELECT * FROM companion_fans WHERE id=?", (fan_id,)).fetchone()
    return dict(row) if row else None


def names(con, creator_id) -> list:
    """The admin's pretend fans. Real ones are never listed."""
    return [dict(r) for r in con.execute("SELECT id,name FROM companion_fans WHERE creator_id=? AND visitor IS NULL ORDER BY created_at,rowid", (creator_id,))]


def named(con, creator_id, name) -> dict | None:
    row = con.execute("SELECT * FROM companion_fans WHERE creator_id=? AND name=?", (creator_id, name)).fetchone()
    return dict(row) if row else None


def met(con, creator_id, visitor) -> dict | None:
    row = con.execute("SELECT * FROM companion_fans WHERE creator_id=? AND visitor=?", (creator_id, visitor)).fetchone()
    return dict(row) if row else None


def of_visitor(con, visitor) -> list:
    return [r["id"] for r in con.execute("SELECT id FROM companion_fans WHERE visitor=?", (visitor,))]


def used_by(con, visitor) -> list:
    """The uploaders this visitor really has something with: talked to, unlocked or paid for."""
    return [dict(r) for r in con.execute("SELECT creator_id,paid_left FROM companion_fans WHERE visitor=? AND (unlocked OR rounds OR paid_left OR EXISTS (SELECT 1 FROM companion_messages m WHERE m.fan_id=companion_fans.id AND m.role='user')) ORDER BY created_at,rowid", (visitor,))]


def merge(con, visitor, into):
    """One person, two phones. Whom only this one knew moves over; with an uploader both know, the longer-standing
    chat stays and what was bought is added to it."""
    for fan in [dict(r) for r in con.execute("SELECT * FROM companion_fans WHERE visitor=?", (visitor,))]:
        kept = met(con, fan["creator_id"], into)
        if not kept:
            con.execute("UPDATE companion_fans SET visitor=? WHERE id=?", (into, fan["id"]))
            con.execute("UPDATE companion_activity SET visitor=? WHERE fan_id=?", (into, fan["id"]))
            continue
        con.execute("UPDATE companion_fans SET paid_left=paid_left+?,unlocked=MAX(unlocked,?),rounds=MAX(rounds,?) WHERE id=?", (fan["paid_left"], fan["unlocked"], fan["rounds"], kept["id"]))
        con.execute("UPDATE pack_orders SET fan_id=? WHERE fan_id=?", (kept["id"], fan["id"]))   # also one still being paid
        erase(con, fan["id"])


def unlock(con, fan_id) -> bool:
    """False when she was unlocked already."""
    return con.execute("UPDATE companion_fans SET unlocked=1 WHERE id=? AND unlocked=0", (fan_id,)).rowcount > 0


def mark_underage(con, fan_id):
    con.execute("UPDATE companion_fans SET underage=1 WHERE id=?", (fan_id,))


# ---- what was said -----------------------------------------------------------

def messages(con, fan_id, limit=200, after=0) -> list:
    """The latest messages, oldest first, each reply with its rating."""
    rows = con.execute("SELECT m.id,m.role,m.content,m.created_at,r.vote FROM companion_messages m "
                       "LEFT JOIN companion_ratings r ON r.message_id=m.id WHERE m.fan_id=? AND m.id>? ORDER BY m.id DESC LIMIT ?", (fan_id, after, limit))
    return [dict(r) for r in rows][::-1]


def say(con, fan_id, role, content, model=None, persona_version=None) -> int:
    return con.execute("INSERT INTO companion_messages(fan_id,role,content,model,persona_version,created_at) VALUES(?,?,?,?,?,?)",
                       (fan_id, role, content, model, persona_version, now())).lastrowid


def use_round(con, fan_id, trial_rounds) -> bool:
    """Take one reply, free ones first. False when none is left (e.g. two messages sent at once)."""
    return any(con.execute(f"UPDATE companion_fans SET {change} WHERE id=? AND {allowed}", (fan_id, *values)).rowcount
               for change, allowed, values in (("rounds=rounds+1", "(on_trial=0 OR rounds<?)", (trial_rounds,)),
                                               ("paid_left=paid_left-1", "paid_left>0", ())))


def add_replies(con, fan_id, replies):
    con.execute("UPDATE companion_fans SET paid_left=paid_left+? WHERE id=?", (replies, fan_id))


def heard(con, fan_id):
    """The fan wrote something, even if a rule stopped it: greetings are welcome again."""
    con.execute("UPDATE companion_fans SET unanswered=0 WHERE id=?", (fan_id,))


def allow_greetings(con, fan_id, on):
    con.execute("UPDATE companion_fans SET greetings=? WHERE id=?", (on, fan_id))


def claim_greeting(con, fan_id, day) -> bool:
    """Take the one greeting of this day, so two open pages cannot both send it."""
    return con.execute("UPDATE companion_fans SET greeted_on=? WHERE id=? AND greeted_on IS NOT ?", (day, fan_id, day)).rowcount > 0


def release_greeting(con, fan_id):
    con.execute("UPDATE companion_fans SET greeted_on=NULL WHERE id=?", (fan_id,))


def greeted(con, fan_id):
    con.execute("UPDATE companion_fans SET unanswered=unanswered+1 WHERE id=?", (fan_id,))


def unsay(con, message_id) -> bool:
    return con.execute("DELETE FROM companion_messages WHERE id=?", (message_id,)).rowcount > 0


def clear_messages(con, fan_id):
    con.execute("DELETE FROM companion_messages WHERE fan_id=?", (fan_id,))
    _outdate(con, fan_id)


# ---- what is remembered ----------------------------------------------------------

def memories(con, fan_id) -> list:
    return [dict(r) for r in con.execute("SELECT id,kind,text,due,created_at FROM companion_memories WHERE fan_id=? ORDER BY id", (fan_id,))]


def memory(con, memory_id) -> dict | None:
    row = con.execute("SELECT * FROM companion_memories WHERE id=?", (memory_id,)).fetchone()
    return dict(row) if row else None


def remember(con, fan_id, kind, text, due=None):
    """Kept once; the oldest facts make room when there are too many."""
    if con.execute("SELECT 1 FROM companion_memories WHERE fan_id=? AND kind=? AND text=? AND due IS ?", (fan_id, kind, text, due)).fetchone():
        return
    con.execute("INSERT INTO companion_memories(fan_id,kind,text,due,created_at) VALUES(?,?,?,?,?)", (fan_id, kind, text, due, now()))
    con.execute("DELETE FROM companion_memories WHERE fan_id=? AND kind=? AND id NOT IN "
                "(SELECT id FROM companion_memories WHERE fan_id=? AND kind=? ORDER BY id DESC LIMIT ?)", (fan_id, kind, fan_id, kind, MAX_MEMORIES))


def learned(con, fan_id, up_to):
    con.execute("UPDATE companion_fans SET learned_to=? WHERE id=?", (up_to, fan_id))


def summarise(con, fan_id, text, up_to):
    """The summary now stands for every message up to ``up_to``."""
    con.execute("UPDATE companion_fans SET summary=?,settled_to=? WHERE id=?", (text, up_to, fan_id))


# ---- correcting and forgetting ------------------------------------------------------

def _outdate(con, fan_id):
    con.execute("UPDATE companion_fans SET revision=revision+1 WHERE id=?", (fan_id,))


def _forget_wording(con, fan_id, summary=""):
    """A detail can also stand in the summary and in the messages themselves. So whenever something is corrected
    or deleted, the model stops getting both; the other facts stay, and the fan can still read the conversation."""
    latest = con.execute("SELECT COALESCE(MAX(id),0) FROM companion_messages WHERE fan_id=?", (fan_id,)).fetchone()[0]
    con.execute("UPDATE companion_fans SET summary=?,settled_to=?,learned_to=? WHERE id=?", (summary, latest, latest, fan_id))
    _outdate(con, fan_id)


def correct_summary(con, fan_id, text):
    _forget_wording(con, fan_id, text)


def correct_memory(con, memory_id, text):
    con.execute("UPDATE companion_memories SET text=? WHERE id=?", (text, memory_id))
    _forget_wording(con, memory(con, memory_id)["fan_id"])


def delete_memory(con, memory_id):
    fan_id = memory(con, memory_id)["fan_id"]
    con.execute("DELETE FROM companion_memories WHERE id=?", (memory_id,))
    _forget_wording(con, fan_id)


def erase(con, fan_id):
    """The fan and everything about them: messages, memories and ratings go with the row. What they paid stays on
    record without them, and so do the counts in the statistics."""
    order_clients.forget(con, fan_id)
    con.execute("UPDATE pack_orders SET fan_id=NULL,email=NULL WHERE fan_id=?", (fan_id,))
    companion_stats.forget(con, fan_id)
    con.execute("DELETE FROM companion_fans WHERE id=?", (fan_id,))
