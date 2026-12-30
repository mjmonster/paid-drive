"""Payment trail: one line per notify / status-check outcome, with its reason.

Lines look like ``notify rejected ref=2412... reason=amount_mismatch paid=0.01 expected=12.00``
so a support question ("I paid, it never unlocked") can be answered with one grep
on the order number. Callers pass only gateway-echoed or order fields; the merchant
key never reaches this module, and every value is flattened to one short line so a
forged callback cannot inject fake log lines.
"""
import logging
import re
import time

logger = logging.getLogger("paiddrive.payments")
if not logger.handlers:
    # Uvicorn configures only its own loggers; without this, INFO lines vanish.
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s payments %(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False

_UNSAFE = re.compile(r"[^\w.\-:]")


def _clean(value) -> str:
    return _UNSAFE.sub("?", str(value))[:64]


class PaymentLog:
    """Writes each outcome to stdout and, when it names one of our orders, to the
    database, so support can read an order's trail after container logs rotate."""

    def __init__(self, db):
        self.db = db

    def record(self, source: str, outcome: str, reference=None, reason=None, **details):
        fields = {"ref": reference, "reason": reason}
        parts = [f"{key}={_clean(value)}" for key, value in fields.items() if value is not None]
        parts += [f"{key}={_clean(value)}" for key, value in details.items()]
        line = " ".join([source, outcome, *parts])
        logger.info(line)
        if reference is not None:
            # Only for orders we issued: a forged callback must not grow the database.
            with self.db.connection() as con:
                con.execute("INSERT INTO payment_events(reference,line,created_at) "
                            "SELECT ?,?,? WHERE EXISTS (SELECT 1 FROM orders WHERE reference=? UNION ALL SELECT 1 FROM pack_orders WHERE reference=? UNION ALL SELECT 1 FROM subscriptions WHERE reference=?)",
                            (str(reference), line, int(time.time()), *[str(reference)] * 3))

    def trail(self, reference: str):
        """The order's stored lines, oldest first, each prefixed with its UTC time."""
        with self.db.connection() as con:
            rows = con.execute("SELECT line, created_at FROM payment_events WHERE reference=? ORDER BY id",
                               (reference,)).fetchall()
        return [time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(row["created_at"])) + " " + row["line"]
                for row in rows]
