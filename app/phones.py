"""The phone number of an account (Facade for everything about it; Repository for user_phones and phone_settings).

Optional, mainland only, one number for one account and never changed by its owner; customer service can take it away
(owner, 2027-01-01). Kept encrypted, with a keyed hash to find it again.

Closed; a test, for browsers that opened the test's link and for the chat's test accounts; or open to everyone. It opens only
while messages really go out (app/sms.py), or people would wait for what never comes. The chat with a person does not depend on it
(owner, 2027-01-02): it asks for a number only from those who can add one, so closing this opens the chat to people without.
"""
from dataclasses import dataclass
import hmac
import logging
import re
import secrets

from . import direct_settings, phone_codes as codes
from .access import now
from .sms import NotSent, masked

STAGES = ("off", "test", "on")
COOKIE = "paiddrive_phone_test"
NUMBER = re.compile(r"1[3-9]\d{9}")
USUAL_A_DAY = 200


# ---- the switch ------------------------------------------------------------------------------

def _row(con):
    return con.execute("SELECT * FROM phone_settings WHERE id=1").fetchone()


def stage(con) -> str:
    row = _row(con)
    return row["stage"] if row else "off"


def test_key(con) -> str | None:
    row = _row(con)
    return row["test_key"] if row and row["stage"] == "test" else None


def a_day(con) -> int:
    row = _row(con)
    return row["a_day"] if row else USUAL_A_DAY


def switch(con, to, real):
    """Every test begins with a new key, so a link given out earlier stops working. ``real``: messages really go out."""
    if to not in STAGES:
        raise ValueError("没有这个选项。")
    if to == "on" and not real:
        raise ValueError("还不能开放：短信还发不出去。请先接入腾讯云短信。")
    if to != stage(con):
        con.execute("INSERT INTO phone_settings(id,stage,test_key,a_day,updated_at) VALUES(1,?,?,?,?) ON CONFLICT(id) DO UPDATE SET stage=excluded.stage,test_key=excluded.test_key,updated_at=excluded.updated_at",
                    (to, secrets.token_urlsafe(24) if to == "test" else None, a_day(con), now()))


def set_a_day(con, maximum):
    con.execute("INSERT INTO phone_settings(id,stage,a_day,updated_at) VALUES(1,'off',?,?) ON CONFLICT(id) DO UPDATE SET a_day=excluded.a_day,updated_at=excluded.updated_at", (maximum, now()))


def key_fits(con, key) -> bool:
    wanted = test_key(con)
    return bool(wanted) and hmac.compare_digest(key.encode(), wanted.encode())


def offered(con, user_id, key="") -> bool:
    """Whether this browser sees anything of it. ``key``: from the test's link."""
    return stage(con) == "on" or stage(con) == "test" and (key_fits(con, key) or bool(user_id) and direct_settings.is_tester(con, user_id))


def needed(con, user_id) -> bool:
    """Whether the chat with a person asks this account for a number: never someone who is not shown where to add one."""
    return offered(con, user_id)


# ---- whose number ----------------------------------------------------------------------------

def last4(con, user_id) -> str | None:
    row = con.execute("SELECT last4 FROM user_phones WHERE user_id=?", (user_id,)).fetchone()
    return row["last4"] if row else None


def remove(con, user_id) -> bool:
    return con.execute("DELETE FROM user_phones WHERE user_id=?", (user_id,)).rowcount > 0


def count(con) -> int:
    return con.execute("SELECT COUNT(*) FROM user_phones").fetchone()[0]


def number(typed) -> str | None:
    """11 digits, from the ways people write them."""
    digits = re.sub(r"[\s-]", "", typed)
    digits = digits.removeprefix("+86") if digits.startswith("+86") else digits
    return digits if NUMBER.fullmatch(digits) and digits.isascii() else None


@dataclass(frozen=True)
class Proven:
    """Someone typed the right code for this number. It counts once `Phones.claim` or `Phones.owner` has used it."""
    number: str
    hash: str
    code_id: int


class Phones:
    def __init__(self, db, box, sender):
        self.db, self.box, self.sender, self.work = db, box, sender, codes.Work(box)

    def find(self, typed) -> str | None:
        """The keyed hash of a number, to look for it; None when it is none."""
        found = number(typed)
        return found and self.box.mark("phone", found)

    def _known(self, typed) -> tuple:
        found = number(typed)
        if not found:
            raise codes.Refused("phone_invalid")
        return found, self.box.mark("phone", found)

    def ask(self, typed, purpose, work, later):
        """Sends a code. ``later(job)`` runs something after the answer: whether a forgotten password's number has an account
        must not show, neither in the answer nor in how long it took."""
        phone, phone_hash = self._known(typed)
        if not self.work.done(work):
            raise codes.Refused("phone_work")
        with self.db.transaction() as con:
            real = purpose != "reset" or self._user(con, phone_hash) is not None
            code_id, code = codes.begin(con, self.box, phone_hash, purpose, a_day(con), real)
        if purpose == "reset":
            if real:
                later(lambda: self._send(phone, code, purpose, code_id))
        elif not self._send(phone, code, purpose, code_id):
            raise codes.Refused("phone_failed", 502)

    def _send(self, phone, code, purpose, code_id) -> bool:
        try:
            with self.db.connection() as con:
                if stage(con) == "on" and not self.sender.real(con):   # the keys are lost: never the stand-in for a customer
                    raise NotSent("no_keys")
            self.sender.send(phone, code, purpose)
            return True
        except NotSent as error:
            logging.getLogger("paiddrive.sms").warning("not sent to %s: %s", masked(phone), error)
            with self.db.transaction() as con:
                codes.undo(con, code_id)
            return False

    def prove(self, typed, purpose, code) -> Proven:
        """In a transaction of its own, so that a wrong try stays counted when the request is refused."""
        phone, phone_hash = self._known(typed)
        with self.db.transaction() as con:
            code_id = codes.check(con, self.box, phone_hash, purpose, code)
        if code_id is None:
            raise codes.Refused("phone_wrong")
        return Proven(phone, phone_hash, code_id)

    def _use(self, con, proven):
        if not codes.use(con, proven.code_id):
            raise codes.Refused("phone_wrong")

    def claim(self, con, proven, user_id):
        """The number becomes this account's. Only who has the phone ever learns that another account has it."""
        if last4(con, user_id):
            raise codes.Refused("phone_has", 409)
        if self._user(con, proven.hash):
            raise codes.Refused("phone_taken", 409)
        self._use(con, proven)
        con.execute("INSERT INTO user_phones(user_id,phone_hash,phone_locked,last4,verified_at) VALUES(?,?,?,?,?)",
                    (user_id, proven.hash, self.box.lock(proven.number), proven.number[-4:], now()))

    def owner(self, con, proven) -> str:
        """The account of someone who forgot the password."""
        user_id = self._user(con, proven.hash)
        if not user_id:
            raise codes.Refused("phone_wrong")
        self._use(con, proven)
        return user_id

    @staticmethod
    def _user(con, phone_hash) -> str | None:
        row = con.execute("SELECT user_id FROM user_phones WHERE phone_hash=?", (phone_hash,)).fetchone()
        return row["user_id"] if row else None
