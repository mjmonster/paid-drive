"""Who placed an order: address, browser and the channel that brought them, kept once when the order is made.

One table for both kinds of order (`orders` and `pack_orders`), keyed by the order number. None of it can be found out
later, and it is personal: erasing a chat customer erases it (app/companion_fans.py).
"""
import re

from . import sources, stats
from .access import now

_DEVICES = (("iPhone", "iPhone"), ("iPad", "iPad"), ("HarmonyOS", "鸿蒙"), ("OpenHarmony", "鸿蒙"), ("Android", "Android"),
            ("Windows", "Windows"), ("Macintosh", "Mac"), ("Linux", "Linux"))
# In order: most browsers also claim to be Chrome or Safari.
_BROWSERS = ((r"Edg", "Edge"), (r"HuaweiBrowser", "华为浏览器"), (r"MiuiBrowser", "小米浏览器"), (r"HeyTapBrowser", "OPPO 浏览器"),
             (r"VivoBrowser", "vivo 浏览器"), (r"MQQBrowser", "QQ 浏览器"), (r"UCBrowser", "UC 浏览器"), (r"Quark", "夸克"),
             (r"SamsungBrowser", "三星浏览器"), (r"Firefox|FxiOS", "Firefox"), (r"Chrome|CriOS", "Chrome"), (r"Safari", "Safari"))


def remember(con, mode, reference, request):
    """The first call for an order counts; asking again for the same order changes nothing."""
    session = getattr(request.state, "sid", None)   # none in the admin's own test chats
    browser = stats.visitor_id(session) if session else None
    source = con.execute("SELECT source FROM visitor_sources WHERE mode=? AND visitor=?", (mode, browser)).fetchone()
    con.execute("INSERT OR IGNORE INTO order_clients(reference,ip,user_agent,browser,source,created_at) VALUES(?,?,?,?,?,?)",
                (reference, request.client.host if request.client else None, request.headers.get("user-agent", "")[:400] or None,
                 browser, source["source"] if source else None, now()))


def moved(con, old_session, new_session):
    """`redeem` gave this browser a new session: its earlier orders are still the same customer's."""
    con.execute("UPDATE order_clients SET browser=? WHERE browser=?", (stats.visitor_id(new_session), stats.visitor_id(old_session)))


def forget(con, fan_id):
    con.execute("DELETE FROM order_clients WHERE reference IN (SELECT reference FROM pack_orders WHERE fan_id=?)", (fan_id,))


def device(user_agent: str | None) -> str | None:
    """「iPhone · 微信」: enough to recognise a customer's phone, for people."""
    if not user_agent:
        return None
    kind = next((name for mark, name in _DEVICES if mark in user_agent), "未知设备")
    app = sources.classify(None, None, user_agent)
    browser = sources.label(app) if app != sources.DIRECT else next((name for mark, name in _BROWSERS if re.search(mark, user_agent)), None)
    return " · ".join(part for part in (kind, browser) if part)
