"""The name others see (Repository). The user name is never shown to anyone else: it is half of the login.

Two people may share a nickname, but an uploader's name is hers. Functions take an open connection.
"""
import hashlib
import re
import unicodedata

from . import creators
from .access import now
from .companion_rules import CONTACT, MINOR, SEXUAL
from .stats import day_of

LENGTH = (2, 20)
CHANGES_A_DAY = 3


class TooOften(ValueError):
    pass


def usual(user_id) -> str:
    """For who has not chosen one: always the same for an account, and it says nothing about the user name."""
    return f"粉丝{int(hashlib.sha256(user_id.encode()).hexdigest(), 16) % 10_000:04d}"


def shown(user) -> str:
    return user["nickname"] or usual(user["id"])


def _bare(name) -> str:
    """What two names have in common when they look alike: no spaces or signs, full-width letters as usual ones."""
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", name)).casefold()


def check(con, user_id, name) -> str:
    name = name.strip()
    if not LENGTH[0] <= len(name) <= LENGTH[1]:
        raise ValueError(f"昵称需要 {LENGTH[0]} 到 {LENGTH[1]} 个字。")
    bare = _bare(name)
    if not bare or any(unicodedata.category(letter).startswith("C") for letter in name):
        raise ValueError("昵称里有不能用的符号，换一个试试。")
    if any(rule.search(text) for rule in (CONTACT, SEXUAL, MINOR) for text in (name, bare)):
        raise ValueError("这个昵称不能用，换一个试试。")
    own = {row["creator_id"] for row in con.execute("SELECT creator_id FROM uploader_pages WHERE user_id=?", (user_id,))}
    if any(_bare(creator["name"]) == bare for creator in creators.names(con) if creator["id"] not in own):
        raise ValueError("这是UP主的名字，换一个试试。")
    return name


def change(con, user, name) -> str:
    """ValueError when the name cannot be used, TooOften after today's changes."""
    name = check(con, user["id"], name)
    if name == user["nickname"]:
        return name
    today = day_of(now())
    used = user["nickname_changes"] if user["nickname_day"] == today else 0
    if used >= CHANGES_A_DAY:
        raise TooOften(f"昵称每天最多改 {CHANGES_A_DAY} 次，明天再来吧。")
    con.execute("UPDATE users SET nickname=?,nickname_day=?,nickname_changes=? WHERE id=?", (name, today, used + 1, user["id"]))
    return name
