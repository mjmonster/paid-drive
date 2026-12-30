"""「AI 分身」: the person behind a phone (Repository: the only module that reads or writes these tables).

A visitor is a separate fan of each uploader they talk to (app/companion_fans.py). A cookie of its own recognises the
phone: not the browser session, which `redeem` in app/main.py replaces. One visitor may have several phones, joined by a
link from customer service or by logging in: an account has at most one visitor. Tokens are stored only as hashes.
"""
import secrets
import uuid

from . import companion_fans as fans
from .access import now, token_hash

LINK_SECONDS = 3 * 86400


class Owned(Exception):
    """This chat is in someone's account: they have to log in."""


def phone_of(con, visitor_id) -> str:
    """A new cookie for this visitor."""
    raw = secrets.token_urlsafe(32)
    con.execute("INSERT INTO companion_browsers(token_hash,visitor_id,created_at) VALUES(?,?,?)", (token_hash(raw), visitor_id, now()))
    return raw


def arrive(con, user_id=None) -> tuple:
    """(cookie, visitor) for a phone never seen before, or the account's visitor when it is logged in."""
    mine = user_id and of_user(con, user_id)
    if mine:
        return phone_of(con, mine["id"]), mine
    visitor_id = uuid.uuid4().hex
    con.execute("INSERT INTO companion_visitors(id,created_at,user_id) VALUES(?,?,?)", (visitor_id, now(), user_id))
    return phone_of(con, visitor_id), get(con, visitor_id)


def get(con, visitor_id) -> dict | None:
    row = con.execute("SELECT * FROM companion_visitors WHERE id=?", (visitor_id,)).fetchone()
    return dict(row) if row else None


def recognise(con, cookie) -> dict | None:
    row = con.execute("SELECT v.* FROM companion_visitors v JOIN companion_browsers b ON b.visitor_id=v.id WHERE b.token_hash=?",
                      (token_hash(cookie),)).fetchone() if cookie else None
    return dict(row) if row else None


# ---- accounts ----------------------------------------------------------------------

def of_user(con, user_id) -> dict | None:
    row = con.execute("SELECT * FROM companion_visitors WHERE user_id=?", (user_id,)).fetchone()
    return dict(row) if row else None


def phone_for(con, user_id) -> str | None:
    """A cookie for the account's visitor; None while it has none."""
    mine = of_user(con, user_id)
    return mine and phone_of(con, mine["id"])


def join(con, user_id, here) -> str:
    """``here``, whom no account has, becomes the account's. The cookie to use from now on."""
    mine = of_user(con, user_id)
    if mine:
        _absorb(con, here, mine["id"])
    else:
        con.execute("UPDATE companion_visitors SET user_id=? WHERE id=?", (user_id, here["id"]))
    return phone_of(con, (mine or here)["id"])


def leave(con, cookie):
    """This phone logs out of the chat."""
    con.execute("DELETE FROM companion_browsers WHERE token_hash=?", (token_hash(cookie),))


def forget_phones(con, user_id, but=""):
    con.execute("DELETE FROM companion_browsers WHERE token_hash<>? AND visitor_id=(SELECT id FROM companion_visitors WHERE user_id=?)", (token_hash(but), user_id))


def agree(con, visitor_id, version):
    """What they accepted and when: the terms are named by the moment the admin saved them."""
    con.execute("UPDATE companion_visitors SET agreed_to=?,agreed_at=? WHERE id=?", (version, now(), visitor_id))


def set_underage(con, visitor_id, underage):
    """Said to one uploader's AI, it holds for all of them."""
    con.execute("UPDATE companion_visitors SET underage=? WHERE id=?", (underage, visitor_id))
    con.execute("UPDATE companion_fans SET underage=? WHERE visitor=?", (underage, visitor_id))


def offer_link(con, visitor_id) -> str:
    raw = secrets.token_urlsafe(32)
    con.execute("INSERT INTO companion_moves(token_hash,visitor_id,expires_at) VALUES(?,?,?)", (token_hash(raw), visitor_id, now() + LINK_SECONDS))
    return raw


def take_link(con, code, here, user_id=None) -> str | None:
    """The cookie that makes this phone the visitor's too, once; None for a link that is used, old or made up.
    What this phone had bought by itself is added to theirs. Logged in, the visitor becomes the account's. ``Owned``: another account has it."""
    row = con.execute("SELECT visitor_id FROM companion_moves WHERE token_hash=? AND used_at IS NULL AND expires_at>?", (token_hash(code), now())).fetchone()
    theirs = row and get(con, row["visitor_id"])
    if not theirs:
        return None
    if theirs["user_id"] not in (None, user_id):
        raise Owned
    con.execute("UPDATE companion_moves SET used_at=? WHERE token_hash=?", (now(), token_hash(code)))
    if user_id and not theirs["user_id"]:
        return join(con, user_id, theirs)
    if here and here["id"] != theirs["id"]:
        _absorb(con, here, theirs["id"])
    return phone_of(con, theirs["id"])


def _absorb(con, here, into):
    fans.merge(con, here["id"], into)
    if here["underage"]:
        set_underage(con, into, 1)
    _remove(con, here["id"])


def _remove(con, visitor_id):
    for table in ("companion_browsers", "companion_moves"):
        con.execute(f"DELETE FROM {table} WHERE visitor_id=?", (visitor_id,))
    con.execute("DELETE FROM companion_visitors WHERE id=?", (visitor_id,))


def erase(con, visitor_id):
    for fan_id in fans.of_visitor(con, visitor_id):
        fans.erase(con, fan_id)
    _remove(con, visitor_id)
