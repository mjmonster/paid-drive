"""The chat with a person: its switch, its test accounts and its limits (Repository).

Closed, or open to the accounts the admin names. Opening it to customers is not built yet, on purpose: what they need
first is in docs/CHAT_SYSTEM.md, section 14.
"""
import json

from pydantic import BaseModel, ConfigDict, Field

from .access import now

STAGES = ("off", "test")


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


# ---- test accounts ------------------------------------------------------------------------

def is_tester(con, user_id) -> bool:
    return con.execute("SELECT 1 FROM direct_testers WHERE user_id=?", (user_id,)).fetchone() is not None


def add_tester(con, user_id):
    con.execute("INSERT OR IGNORE INTO direct_testers(user_id,added_at) VALUES(?,?)", (user_id, now()))


def remove_tester(con, user_id) -> bool:
    return con.execute("DELETE FROM direct_testers WHERE user_id=?", (user_id,)).rowcount > 0


def testers(con) -> list:
    return [dict(r) for r in con.execute("SELECT t.user_id,u.username,t.added_at FROM direct_testers t JOIN users u ON u.id=t.user_id ORDER BY t.added_at,t.rowid")]
