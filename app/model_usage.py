"""What the AI costs: the tokens the provider reports with every answer, per day (Repository).

Counts only, no words and no people. The price is an estimate: the admin enters the provider's rates, and DeepSeek for one
charges double at peak hours. Nothing here may ever stop an answer from reaching a fan.
"""
from datetime import datetime, timedelta
import logging
import sqlite3

from pydantic import BaseModel, ConfigDict, Field

from .access import now
from .stats import CHINA, day_of

DAYS = 30


class Rates(BaseModel):
    """Yuan for a million tokens. As it starts: deepseek-flash outside peak hours, on 2026-12-29."""
    model_config = ConfigDict(extra="forbid")
    hit: float = Field(default=0.02, ge=0, le=10_000, allow_inf_nan=False)      # sent before, still in the provider's cache
    miss: float = Field(default=1.0, ge=0, le=10_000, allow_inf_nan=False)
    output: float = Field(default=4.0, ge=0, le=10_000, allow_inf_nan=False)


def _count(value) -> int:
    return value if type(value) is int and value > 0 else 0


def record(db, kind, usage):
    """``kind``: 'reply' for what a fan reads, anything else for the work behind it."""
    if not isinstance(usage, dict):
        return
    total, output = _count(usage.get("prompt_tokens")), _count(usage.get("completion_tokens"))
    details = usage.get("prompt_tokens_details")
    hit = min(total, _count(usage.get("prompt_cache_hit_tokens")) or _count(details.get("cached_tokens") if isinstance(details, dict) else 0))
    try:
        with db.transaction() as con:
            con.execute("INSERT INTO model_usage(day,kind,calls,hit,miss,output) VALUES(?,?,1,?,?,?) ON CONFLICT(day,kind) DO UPDATE SET "
                        "calls=calls+1,hit=hit+excluded.hit,miss=miss+excluded.miss,output=output+excluded.output", (day_of(now()), kind, hit, total - hit, output))
    except sqlite3.Error as error:
        logging.getLogger("paiddrive.companion").warning("usage not kept: %s", type(error).__name__)


def rates(con) -> Rates:
    row = con.execute("SELECT hit,miss,output FROM model_rates WHERE id=1").fetchone()
    return Rates(**dict(row)) if row else Rates()


def set_rates(con, new: Rates):
    con.execute("INSERT OR REPLACE INTO model_rates(id,hit,miss,output) VALUES(1,?,?,?)", (new.hit, new.miss, new.output))


def report(con) -> dict:
    """The last 30 days. ``per_reply`` spreads everything, the work behind the replies too; None before the first one."""
    since = str(datetime.fromtimestamp(now(), CHINA).date() - timedelta(days=DAYS - 1))
    row = con.execute("SELECT COALESCE(SUM(CASE WHEN kind='reply' THEN calls END),0) replies,COALESCE(SUM(hit),0) hit,COALESCE(SUM(miss),0) miss,COALESCE(SUM(output),0) output FROM model_usage WHERE day>=?", (since,)).fetchone()
    price = rates(con)
    yuan = (row["hit"] * price.hit + row["miss"] * price.miss + row["output"] * price.output) / 1e6
    return {"days": DAYS, "replies": row["replies"], "tokens_in": row["hit"] + row["miss"], "tokens_out": row["output"], "yuan": yuan,
            "per_reply": yuan / row["replies"] if row["replies"] else None, "rates": price.model_dump()}
