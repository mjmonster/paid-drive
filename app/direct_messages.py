"""Conversations between a fan and an uploader, and what was said (Repository: the only module that touches these tables).

One conversation for each pair, begun by the fan's first message. The id of a message gives the order: clocks can be wrong,
ids only go up. Functions take an open connection.
"""
import re
import uuid

from .access import now

PAGE_SIZE = 50
DAY, BEIJING = 86400, 8 * 3600
HIDDEN = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")   # control signs, and those that turn the writing direction around


class TooMany(ValueError):
    pass


def checked(text, longest) -> str:
    """What is saved of what was typed: no spaces around it, and none of the signs that only control a screen."""
    text = HIDDEN.sub("", text.replace("\r\n", "\n")).strip()
    if not any(letter.isprintable() and not letter.isspace() for letter in text):
        raise ValueError("请先写点什么。")
    if len(text) > longest:
        raise ValueError(f"最多 {longest} 个字。")
    return text


def _shown(row, side) -> dict:
    """``mine``: whether the side that looks wrote it. Who exactly typed it is not told."""
    return {"id": row["id"], "mine": row["side"] == side, "text": row["text"], "at": row["created_at"]}


def of_fan(con, user_id, creator_id) -> str | None:
    row = con.execute("SELECT id FROM direct_conversations WHERE user_id=? AND creator_id=?", (user_id, creator_id)).fetchone()
    return row["id"] if row else None


def begin(con, user_id, creator_id) -> str:
    """The conversation of the two; a new one the first time."""
    con.execute("INSERT OR IGNORE INTO direct_conversations(id,user_id,creator_id,created_at) VALUES(?,?,?,?)", (uuid.uuid4().hex, user_id, creator_id, now()))
    return of_fan(con, user_id, creator_id)


def read(con, conversation_id, side, before=None) -> dict:
    """The latest ones, or those before a message, oldest first. ``more``: there are still older ones."""
    rows = con.execute("SELECT * FROM direct_messages WHERE conversation_id=? AND removed_at IS NULL AND (? IS NULL OR id<?) ORDER BY id DESC LIMIT ?",
                       (conversation_id, before, before, PAGE_SIZE + 1)).fetchall() if conversation_id else []
    return {"messages": [_shown(r, side) for r in reversed(rows[:PAGE_SIZE])], "more": len(rows) > PAGE_SIZE}


def _check_limits(con, conversation_id, author_id, limits):
    stamp = now()
    midnight = (stamp + BEIJING) // DAY * DAY - BEIJING
    if con.execute("SELECT COUNT(*) FROM direct_messages WHERE author_id=? AND side='fan' AND created_at>?", (author_id, stamp - 60)).fetchone()[0] >= limits.a_minute:
        raise TooMany("发得有点快，请稍等一分钟。")
    if con.execute("SELECT COUNT(*) FROM direct_messages WHERE conversation_id=? AND side='fan' AND created_at>=?", (conversation_id, midnight)).fetchone()[0] >= limits.a_day:
        raise TooMany(f"今天已经发了 {limits.a_day} 条，明天再聊吧。")


def write_as_fan(con, user_id, creator_id, client_id, text, limits) -> dict:
    """Saves a message once (Idempotent): the phone names it with ``client_id`` and uses the same name when it tries again,
    because the answer may have been lost. Needs a write transaction."""
    conversation_id = begin(con, user_id, creator_id)
    known = "SELECT * FROM direct_messages WHERE conversation_id=? AND author_id=? AND client_id=?"
    saved = con.execute(known, (conversation_id, user_id, client_id)).fetchone()
    if not saved:   # before the limits, so that trying again never counts twice
        text = checked(text, limits.longest)
        _check_limits(con, conversation_id, user_id, limits)
        con.execute("INSERT INTO direct_messages(conversation_id,side,author_id,client_id,kind,text,created_at) VALUES(?,'fan',?,?,'text',?,?)", (conversation_id, user_id, client_id, text, now()))
        saved = con.execute(known, (conversation_id, user_id, client_id)).fetchone()
    return _shown(saved, "fan")
