"""Messages that were not sent because of what they said (Repository): who tried, why and how often on a day. Never the
words: what was refused is kept nowhere. Counted for each day, so trying again and again does not fill the database."""
import json

from .access import now
from .stats import day_of

KEEP = 30 * 86400
MOST = 50      # people on the portal's list


def note(con, user_id, side, creator_id, why):
    con.execute("INSERT INTO direct_refusals(day,user_id,side,creator_id,why,times,last_at) VALUES(?,?,?,?,?,1,?) "
                "ON CONFLICT(day,user_id,side,creator_id,why) DO UPDATE SET times=times+1,last_at=excluded.last_at", (day_of(now()), user_id, side, creator_id, why, now()))


def listing(con) -> list:
    """Everyone of the last 30 days, who tried most on top: {user_id, username, side, times, why: {reason: times}, last_at}."""
    return [{**dict(r), "why": json.loads(r["why"])} for r in con.execute(
        "SELECT user_id,username,side,SUM(times) times,json_group_object(why,times) why,MAX(last_at) last_at FROM "
        "(SELECT r.user_id,u.username,r.side,r.why,SUM(r.times) times,MAX(r.last_at) last_at FROM direct_refusals r JOIN users u ON u.id=r.user_id WHERE r.last_at>=? GROUP BY r.user_id,r.side,r.why) "
        "GROUP BY user_id,side ORDER BY SUM(times) DESC,MAX(last_at) DESC LIMIT ?", (now() - KEEP, MOST))]


def forget_old(con):
    con.execute("DELETE FROM direct_refusals WHERE last_at<?", (now() - KEEP,))
