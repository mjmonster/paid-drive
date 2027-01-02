"""Codes that prove a phone number, and the work a browser does before one is sent (Repository for phone_codes).

After yi_elf's SMSCodeService. Different here: wrong tries are counted, and codes are kept only as a keyed hash.
Numbers come in as their keyed hash, so nothing in this module knows one. Functions take an open connection.
"""
import hashlib
import hmac
import secrets
import threading

from .access import now
from .sms import NotSent   # noqa: F401  (who sends a code also handles this)

PURPOSES = ("register", "reset")     # register: also for adding a number later
VALID, BETWEEN, TRIES, A_DAY, DAY = 300, 60, 5, 5, 86400   # seconds, seconds, wrong tries, codes for one number in 24 hours
WORK, WORK_VALID = 18, 300           # leading zero bits: about half a second on a computer, two on a phone


class Refused(Exception):
    """``word``: what to say, by its name in app/account_words.py, so the admin can edit it."""
    def __init__(self, word, status=422, **blanks):
        self.word, self.status, self.blanks = word, status, blanks


def begin(con, box, phone_hash, purpose, site_a_day, sent=True) -> tuple:
    """(id, code) of a new code. ``sent`` False: nobody will get it, which the one who asks must not notice, so it waits
    and counts like any other. Only the maximum for the site leaves it out, because it costs nothing."""
    stamp = now()
    con.execute("DELETE FROM phone_codes WHERE created_at<=?", (stamp - DAY,))
    if con.execute("SELECT COUNT(*) FROM phone_codes WHERE sent=1").fetchone()[0] >= site_a_day:
        raise Refused("phone_full", 429)
    times, last = con.execute("SELECT COUNT(*),MAX(created_at) FROM phone_codes WHERE phone_hash=?", (phone_hash,)).fetchone()
    if last is not None and stamp - last < BETWEEN:
        raise Refused("phone_again", 429, 秒=BETWEEN - (stamp - last))
    if times >= A_DAY:
        raise Refused("phone_often", 429)
    code = f"{secrets.randbelow(1000000):06}"
    return con.execute("INSERT INTO phone_codes(phone_hash,purpose,code_hash,sent,expires_at,created_at) VALUES(?,?,?,?,?,?)",
                       (phone_hash, purpose, _hash(box, phone_hash, purpose, code), sent, stamp + VALID, stamp)).lastrowid, code


def undo(con, code_id):
    """It could not be sent: the next one need not wait."""
    con.execute("DELETE FROM phone_codes WHERE id=?", (code_id,))


def _hash(box, phone_hash, purpose, code):
    return box.mark("code", f"{phone_hash}:{purpose}:{code}")


def check(con, box, phone_hash, purpose, code) -> int | None:
    """The id of the code when it is right. A wrong one is counted, so the caller has to commit. Only the newest code counts."""
    row = con.execute("SELECT * FROM phone_codes WHERE phone_hash=? AND purpose=? ORDER BY id DESC LIMIT 1", (phone_hash, purpose)).fetchone()
    if not row or row["used_at"] or row["tries"] >= TRIES or row["expires_at"] <= now():
        return None
    if hmac.compare_digest(row["code_hash"], _hash(box, phone_hash, purpose, code)):
        return row["id"]
    con.execute("UPDATE phone_codes SET tries=tries+1 WHERE id=?", (row["id"],))
    return None


def use(con, code_id) -> bool:
    """False when someone else was faster."""
    return con.execute("UPDATE phone_codes SET used_at=? WHERE id=? AND used_at IS NULL", (now(), code_id)).rowcount > 0


# ---- work before a message (proof of work, after yi_elf's ADR 0004) --------------------------------

def _zeros(text) -> int:
    return 256 - int.from_bytes(hashlib.sha256(text.encode()).digest(), "big").bit_length()


def solve(challenge) -> int:
    """What the browser does (app/static/phone.js)."""
    bits, n = int(challenge.split(".")[1]), 0
    while _zeros(f"{challenge}.{n}") < bits:
        n += 1
    return n


class Work:
    """Hands out challenges and takes each once. The used ones are remembered in memory: the site is one process, and a
    restart lets at most five minutes' worth count again."""
    def __init__(self, box):
        self.box, self.used, self.lock = box, {}, threading.Lock()

    def challenge(self) -> str:
        body = f"{now()}.{WORK}.{secrets.token_hex(8)}"
        return f"{body}.{self.box.mark('work', body)}"

    def done(self, token) -> bool:
        challenge, _, n = token.rpartition(".")
        body, _, mark = challenge.rpartition(".")
        if not body or not hmac.compare_digest(mark.encode(), self.box.mark("work", body).encode()):
            return False
        at, bits, _ = body.split(".")
        stamp = now()
        if stamp - int(at) > WORK_VALID or _zeros(token) < int(bits):
            return False
        with self.lock:
            self.used = {old: until for old, until in self.used.items() if until >= stamp}
            if mark in self.used:
                return False
            self.used[mark] = int(at) + WORK_VALID
            return True
