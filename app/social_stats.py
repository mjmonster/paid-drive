"""What people do in the new app, for the 「数据」 tab.

Opening one of its pages is also an ordinary visit (app/stats.py), so the site's totals, channels and conversion include
the app. Kept here besides: which step it was, and on which post, to show where people stop and which posts bring buyers.
Browsers are the same one-way numbers as there.
"""
from . import creators, gallery, page as pages, stats
from .companion_rules import plain

SITE = ""     # the page a visit belongs to when it is no uploader's: 动态, 聊天, 我的, a post without one
STEPS = ("posts", "post", "uploader", "chat", "talk_offer", "talk_phone", "talk", "me", "plans", "pay")   # in the order people take them
HERS = ("uploader", "talk_offer", "talk_phone", "talk")        # steps that need to say whose page it was
VISITS = {"plans": None, "pay": "pay_tap"}   # what it is among the visits; every other step is a view
TOP = 20


def known_post(con, collection, post_id) -> bool:
    """``collection``: None for a post without an uploader."""
    posts = pages.load(con, collection)["posts"] if collection else gallery.out(con)
    return any(post["id"] == post_id for post in posts)


def record(con, mode, session_id, step, page=SITE, post="", source=None):
    kind = VISITS.get(step, "view")
    if kind:
        stats.record(con, mode, page, session_id, kind, source=source)
    con.execute("INSERT INTO social_steps(day,mode,step,collection_id,post,visitor,times) VALUES(?,?,?,?,?,?,1) "
                "ON CONFLICT(day,mode,step,collection_id,post,visitor) DO UPDATE SET times=times+1",
                (stats.day_of(stats.now()), mode, step, page, post, stats.visitor_id(session_id)))


def assigned(con, post_id, creator_id):
    """A post of the site became hers: who opened it, and what it sold, is told beside it as before."""
    con.execute("UPDATE social_steps SET collection_id=? WHERE collection_id=? AND post=?", (creator_id, SITE, post_id))


def _named(con, catalog, rows) -> list:
    """Each post with whose it is and its text; None for what is no longer there."""
    names, texts = {c["id"]: c["name"] for c in creators.names(con)}, {}
    for page in {row["page"] for row in rows}:
        collection = catalog.get(page) if page else None
        posts = gallery.listing(con) if page == SITE else pages.load(con, collection)["posts"] if collection else []
        texts.update({(page, post["id"]): plain(post["text"]) for post in posts})
    return [{**row, "by": names.get(row["page"]), "text": texts.get((row["page"], row["post"]))} for row in rows]


def report(con, catalog, mode, days, page=None) -> dict:
    """{visitors, steps: [{step, visitors, times}], posts: [{by, text, visitors, plans, pay}]} over the last ``days`` China days,
    for one uploader or (None) the whole app. Each browser counts once over the whole period."""
    first, last = stats.window(days)
    scope, asked = "FROM social_steps WHERE mode=? AND day BETWEEN ? AND ?", [mode, first, last]
    if page:
        scope, asked = scope + " AND collection_id=?", [*asked, page]
    found = {r["step"]: r for r in con.execute(f"SELECT step,COUNT(DISTINCT visitor) visitors,SUM(times) times {scope} GROUP BY step", asked)}
    count = lambda step: f"COUNT(DISTINCT CASE WHEN step='{step}' THEN visitor END)"
    posts = [dict(r) for r in con.execute(f"SELECT collection_id page,post,{count('post')} visitors,{count('plans')} plans,{count('pay')} pay {scope} AND post<>'' "
                                          f"GROUP BY collection_id,post ORDER BY visitors DESC,pay DESC,plans DESC,post LIMIT {TOP}", asked)]
    return {"visitors": con.execute(f"SELECT COUNT(DISTINCT visitor) {scope}", asked).fetchone()[0],
            "steps": [{"step": step, "visitors": found[step]["visitors"] if step in found else 0, "times": found[step]["times"] if step in found else 0} for step in STEPS],
            "posts": _named(con, catalog, posts)}
