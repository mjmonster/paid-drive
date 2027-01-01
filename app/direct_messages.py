"""Conversations between a fan and an uploader, and what was said (Repository: the only module that touches these tables).

One conversation for each pair, begun by the fan's first message. The id of a message gives the order: clocks can be wrong,
ids only go up. Functions take an open connection.
"""
import re
from statistics import median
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


def news(con, conversation_id, side, after) -> dict:
    """What came after a message, oldest first. Safe as a bookmark because SQLite writes one transaction at a time: an id is
    never visible before a lower one. ``more``: ask again at once."""
    rows = con.execute("SELECT * FROM direct_messages WHERE conversation_id=? AND id>? AND removed_at IS NULL ORDER BY id LIMIT ?", (conversation_id, after, PAGE_SIZE + 1)).fetchall()
    return {"messages": [_shown(r, side) for r in rows[:PAGE_SIZE]], "more": len(rows) > PAGE_SIZE}


def revision(con, conversation_id) -> int:
    """Goes up when a message is removed. A removed one has an old id, so ``news`` never mentions it."""
    row = con.execute("SELECT revision FROM direct_conversations WHERE id=?", (conversation_id,)).fetchone()
    return row["revision"] if row else 0


def remove(con, message_id, admin) -> bool:
    """Hidden from both sides; the row stays for the record."""
    row = con.execute("SELECT conversation_id FROM direct_messages WHERE id=? AND removed_at IS NULL", (message_id,)).fetchone()
    if not row:
        return False
    con.execute("UPDATE direct_messages SET removed_at=?,removed_by=? WHERE id=?", (now(), admin, message_id))
    con.execute("UPDATE direct_conversations SET revision=revision+1 WHERE id=?", (row["conversation_id"],))
    return True


def _check_limits(con, conversation_id, author_id, limits):
    stamp = now()
    midnight = (stamp + BEIJING) // DAY * DAY - BEIJING
    if con.execute("SELECT COUNT(*) FROM direct_messages WHERE author_id=? AND side='fan' AND created_at>?", (author_id, stamp - 60)).fetchone()[0] >= limits.a_minute:
        raise TooMany("发得有点快，请稍等一分钟。")
    if con.execute("SELECT COUNT(*) FROM direct_messages WHERE conversation_id=? AND side='fan' AND created_at>=?", (conversation_id, midnight)).fetchone()[0] >= limits.a_day:
        raise TooMany(f"今天已经发了 {limits.a_day} 条，明天再聊吧。")


def saved_before(con, conversation_id, author_id, client_id) -> bool:
    return con.execute("SELECT 1 FROM direct_messages WHERE conversation_id=? AND author_id=? AND client_id=?", (conversation_id, author_id, client_id)).fetchone() is not None


def latest(con, conversation_id, count) -> list:
    """[(whether the fan said it, text)], oldest first."""
    rows = con.execute("SELECT side,text FROM direct_messages WHERE conversation_id=? AND removed_at IS NULL ORDER BY id DESC LIMIT ?", (conversation_id, count)).fetchall()
    return [(r["side"] == "fan", r["text"]) for r in reversed(rows)]


def write(con, conversation_id, side, author_id, client_id, text, limits, whatever_was_sent=False) -> dict:
    """Saves a message once (Idempotent): the phone names it with ``client_id`` and uses the same name when it tries again,
    because the answer may have been lost. ``whatever_was_sent``: past the limits, for someone in danger. Needs a write transaction."""
    known = "SELECT * FROM direct_messages WHERE conversation_id=? AND author_id=? AND client_id=?"
    saved = con.execute(known, (conversation_id, author_id, client_id)).fetchone()
    if not saved:   # before the limits, so that trying again never counts twice
        text = checked(text, limits.longest)
        if side == "fan" and not whatever_was_sent:
            _check_limits(con, conversation_id, author_id, limits)
        con.execute("INSERT INTO direct_messages(conversation_id,side,author_id,client_id,kind,text,created_at) VALUES(?,?,?,?,'text',?,?)", (conversation_id, side, author_id, client_id, text, now()))
        saved = con.execute(known, (conversation_id, author_id, client_id)).fetchone()
    return _shown(saved, side)


def delete_old(con, days) -> int:
    """Conversations whose last message is older than this, as a whole. One with an open case waits until it is closed."""
    return con.execute("DELETE FROM direct_conversations WHERE (SELECT MAX(created_at) FROM direct_messages m WHERE m.conversation_id=direct_conversations.id)<? "
                       "AND NOT EXISTS (SELECT 1 FROM direct_cases x WHERE x.conversation_id=direct_conversations.id AND x.closed_at IS NULL)", (now() - days * DAY,)).rowcount


def holds(con, conversation_id, message_id, side=None) -> bool:
    """Whether the message is in this conversation, and of this side when asked."""
    return con.execute("SELECT 1 FROM direct_messages WHERE id=? AND conversation_id=? AND (? IS NULL OR side=?)", (message_id, conversation_id, side, side)).fetchone() is not None


# ---- what was read -----------------------------------------------------------------------------

READ_TO = {"fan": "fan_read_to", "uploader": "uploader_read_to"}   # the bookmark of each side


def read_to(con, conversation_id, side) -> int:
    row = con.execute(f"SELECT {READ_TO[side]} FROM direct_conversations WHERE id=?", (conversation_id,)).fetchone()
    return row[0] if row else 0


def reach(con, conversation_id, to) -> int:
    """The last message up to this id: a number from a phone may be too high, which would hide what comes later."""
    return con.execute("SELECT COALESCE(MAX(id),0) FROM direct_messages WHERE conversation_id=? AND id<=?", (conversation_id, to)).fetchone()[0]


def mark_read(con, conversation_id, side, to):
    """Forward only, so a slow old request cannot bring a number back."""
    column = READ_TO[side]
    con.execute(f"UPDATE direct_conversations SET {column}=? WHERE id=? AND {column}<?", (to, conversation_id, to))


def _unread(reader, writer) -> str:
    """Counted from the messages, never stored: two copies could disagree."""
    return f"(SELECT COUNT(*) FROM direct_messages n WHERE n.conversation_id=c.id AND n.side='{writer}' AND n.id>c.{READ_TO[reader]} AND n.removed_at IS NULL)"


def talks_of(con, user_id) -> dict:
    """{uploader: {last, unread}} of every conversation this fan has."""
    return {r["creator_id"]: {"last": r["last"], "unread": r["unread"]} for r in con.execute(
        f"SELECT c.creator_id,{_unread('fan', 'uploader')} unread,(SELECT m.text FROM direct_messages m WHERE m.conversation_id=c.id AND m.removed_at IS NULL ORDER BY m.id DESC LIMIT 1) last "
        "FROM direct_conversations c WHERE c.user_id=?", (user_id,))}


# ---- the inbox -------------------------------------------------------------------------------

def _inbox(creator_ids) -> str:
    """Every conversation of these uploaders with its last message, and since when the fan waits: their first message after
    the last answer. NULL when the last word is the uploader's. Worked out, so nobody has to tick anything off."""
    return f"""(SELECT c.id,c.user_id,c.creator_id,{_unread("uploader", "fan")} unread,m.id last_id,
        EXISTS(SELECT 1 FROM direct_cases x WHERE x.conversation_id=c.id AND x.kind='crisis' AND x.closed_at IS NULL) urgent,m.side,m.text,m.created_at,
        CASE WHEN m.side='fan' AND p.underage_at IS NULL THEN (SELECT MIN(f.created_at) FROM direct_messages f WHERE f.conversation_id=c.id AND f.side='fan' AND f.removed_at IS NULL
            AND f.id>COALESCE((SELECT MAX(u.id) FROM direct_messages u WHERE u.conversation_id=c.id AND u.side='uploader' AND u.removed_at IS NULL),0)) END waiting_since
        FROM direct_conversations c JOIN direct_messages m ON m.id=(SELECT MAX(id) FROM direct_messages WHERE conversation_id=c.id AND removed_at IS NULL)
        LEFT JOIN direct_people p ON p.user_id=c.user_id
        WHERE c.creator_id IN ({",".join("?" * len(creator_ids))}))"""


def waiting(con, creator_ids) -> int:
    """How many fans wait for an answer."""
    return con.execute(f"SELECT COUNT(*) FROM {_inbox(creator_ids)} WHERE waiting_since IS NOT NULL", creator_ids).fetchone()[0]


def inbox(con, creator_ids, offset=0) -> dict:
    """Who may be in danger comes first, then who waits, the longest wait on top; then the others, the latest first."""
    rows = con.execute(f"SELECT * FROM {_inbox(creator_ids)} ORDER BY urgent DESC,waiting_since IS NULL,waiting_since,CASE WHEN waiting_since IS NULL THEN -last_id ELSE last_id END LIMIT ? OFFSET ?",
                       (*creator_ids, PAGE_SIZE + 1, offset)).fetchall()
    return {"conversations": [dict(r) for r in rows[:PAGE_SIZE]], "more": len(rows) > PAGE_SIZE}


def figures(con, creator_id, days=30) -> dict:
    """How long her fans wait. ``waiting``: now; ``long``: for more than a day; ``talking``: conversations with a message in
    the last ``days``; ``usual_wait``: seconds from a fan's first unanswered message to the answer, the middle one of them
    all, because one forgotten fan would distort an average."""
    since, began, waits, last = now() - days * DAY, None, [], None
    for r in con.execute("SELECT m.conversation_id,m.side,m.created_at FROM direct_messages m JOIN direct_conversations c ON c.id=m.conversation_id WHERE c.creator_id=? AND m.created_at>=? ORDER BY m.conversation_id,m.id", (creator_id, since)):
        if r["conversation_id"] != last:
            last, began = r["conversation_id"], None
        if r["side"] == "fan":
            began = r["created_at"] if began is None else began
        elif began is not None:
            waits.append(r["created_at"] - began)
            began = None
    now_waiting, too_long = con.execute(f"SELECT COUNT(*),COALESCE(SUM(waiting_since<?),0) FROM {_inbox([creator_id])} WHERE waiting_since IS NOT NULL", (now() - DAY, creator_id)).fetchone()
    talking = con.execute("SELECT COUNT(DISTINCT c.id) FROM direct_conversations c JOIN direct_messages m ON m.conversation_id=c.id WHERE c.creator_id=? AND m.created_at>=?", (creator_id, since)).fetchone()[0]
    return {"waiting": now_waiting, "long": too_long, "talking": talking, "usual_wait": median(waits) if waits else None}


def pair(con, conversation_id, creator_ids) -> dict | None:
    """Whose conversation it is, when it belongs to one of these uploaders."""
    row = con.execute("SELECT user_id,creator_id FROM direct_conversations WHERE id=?", (conversation_id,)).fetchone()
    return dict(row) if row and row["creator_id"] in creator_ids else None
