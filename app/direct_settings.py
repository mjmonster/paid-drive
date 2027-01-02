"""The chat with a person: its switch, its test accounts and its limits (Repository).

Closed, a test for the accounts the admin names, or open to everyone with a plan that has it. Whether people
have to prove a phone number first is a switch of its own (app/phones.py).
"""
import json

from pydantic import BaseModel, ConfigDict, Field

from . import creators
from .access import now

STAGES = ("off", "test", "on")


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    longest: int = Field(default=500, strict=True, ge=1, le=2000)       # characters in a message
    a_minute: int = Field(default=10, strict=True, ge=1, le=60)         # messages of one person, to all uploaders
    a_day: int = Field(default=30, strict=True, ge=1, le=1000)          # to each uploader, new at midnight in Beijing


def _row(con):
    return con.execute("SELECT * FROM direct_settings WHERE id=1").fetchone()


def stage(con) -> str:
    row = _row(con)
    return row["stage"] if row else "off"


def limits(con) -> Limits:
    row = _row(con)
    return Limits(**json.loads(row["limits_json"])) if row else Limits()


def _store(con, to, kept: Limits):
    con.execute("INSERT INTO direct_settings(id,stage,limits_json,updated_at) VALUES(1,?,?,?) ON CONFLICT(id) DO UPDATE SET stage=excluded.stage,limits_json=excluded.limits_json,updated_at=excluded.updated_at",
                (to, kept.model_dump_json(), now()))


def switch(con, to):
    if to not in STAGES:
        raise ValueError("没有这个选项。")
    _store(con, to, limits(con))


def set_limits(con, kept: Limits):
    _store(con, stage(con), kept)


def banned(con) -> str:
    """The portal's own list of words, one on each line."""
    row = _row(con)
    return row["banned"] if row else ""


def set_banned(con, words):
    _store(con, stage(con), limits(con))
    con.execute("UPDATE direct_settings SET banned=? WHERE id=1", ("\n".join(line.strip() for line in words.splitlines() if line.strip()),))


# ---- the uploaders who take part ---------------------------------------------------------------

def answering(con, creator_id) -> int:
    """How many accounts answer for her."""
    return con.execute("SELECT COUNT(*) FROM uploader_pages WHERE creator_id=?", (creator_id,)).fetchone()[0]


def uploader_on(con, creator_id) -> bool:
    """Whether fans can chat with her: her own setting here, under her switch for all chat."""
    return creators.chat_on(con, creator_id) and set_on(con, creator_id)


def set_on(con, creator_id) -> bool:
    """Switched on, and someone is there to answer: when the last one is removed she is closed by itself."""
    row = con.execute("SELECT is_on FROM direct_uploaders WHERE creator_id=?", (creator_id,)).fetchone()
    return bool(row and row["is_on"]) and answering(con, creator_id) > 0


def switch_uploader(con, creator_id, on):
    if on and not answering(con, creator_id):
        raise ValueError("还没有人能替她回复。请先在「用户」里邀请一个UP主账号。")
    con.execute("INSERT INTO direct_uploaders(creator_id,is_on,updated_at) VALUES(?,?,?) ON CONFLICT(creator_id) DO UPDATE SET is_on=excluded.is_on,updated_at=excluded.updated_at", (creator_id, on, now()))


def is_open_to(con, user_id) -> bool:
    """Whether the chat is there for this account at all. While it is a test: for the test accounts."""
    at = stage(con)
    return bool(user_id) and (at == "on" or at == "test" and is_tester(con, user_id))


def sold_to(con, user_id, creator_id) -> bool:
    """Whether a plan with the chat may be shown to them on her page (None: a plan for all, which needs one uploader who
    takes part). Nobody pays for a chat they cannot open. Once it is open, guests see it too and log in to buy."""
    return (stage(con) == "on" or is_open_to(con, user_id)) and (uploader_on(con, creator_id) if creator_id else any(
        uploader_on(con, r["creator_id"]) for r in con.execute("SELECT creator_id FROM direct_uploaders WHERE is_on=1").fetchall()))


# ---- test accounts ------------------------------------------------------------------------

def is_tester(con, user_id) -> bool:
    return con.execute("SELECT 1 FROM direct_testers WHERE user_id=?", (user_id,)).fetchone() is not None


def add_tester(con, user_id):
    con.execute("INSERT OR IGNORE INTO direct_testers(user_id,added_at) VALUES(?,?)", (user_id, now()))


def remove_tester(con, user_id) -> bool:
    return con.execute("DELETE FROM direct_testers WHERE user_id=?", (user_id,)).rowcount > 0


def testers(con) -> list:
    return [dict(r) for r in con.execute("SELECT t.user_id,u.username,t.added_at FROM direct_testers t JOIN users u ON u.id=t.user_id ORDER BY t.added_at,t.rowid")]
