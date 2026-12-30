"""Page B of a page's A/B test: a background, text boxes placed anywhere, a stack of
price buttons, and a customer-service link at the bottom.

Positions are percentages of a fixed 9:16 phone frame (x, y of the top-left corner,
w as width), so a layout looks the same on every phone. Each price button ("offer")
names an amount and the collection a payment unlocks; orders read both from here,
never from the browser. Pure content rules plus the SQLite reads/writes they need,
like app/page.py, whose text and image rules this reuses.
"""
import json
import re
import uuid

from .access import now
from .page import MAX_PRICE_CENTS, _media, _plain, _rich

MAX_TEXTS, MAX_OFFERS = 30, 50
_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
ALIGNS = ("left", "center", "right")


def seed(collection, price_cents: int | None) -> dict:
    """A starting page B: one line of text and one button for this page's collection at its A price."""
    return {
        "background": None,
        "texts": [{"id": "t-1", "html": collection["title"], "x": 5, "y": 8, "w": 90,
                   "size": 24, "color": "#000000", "align": "center"}],
        "buttons": {"x": 10, "y": 40, "w": 80},
        "offers": [{"id": "o-1", "label": "解锁全部", "amount_cents": price_cents, "unlock": collection["id"], "tier": "wechat"}] if price_cents else [],
        "support_label": "付款遇到问题？联系客服",
    }


def _number(value, low, high, default):
    try:
        number = round(float(value), 2)
    except (TypeError, ValueError):
        return default
    if number != number:  # NaN
        return default
    number = min(max(number, low), high)
    return int(number) if number == int(number) else number


def _box(value):
    value = value if isinstance(value, dict) else {}
    return {"x": _number(value.get("x"), 0, 100, 0), "y": _number(value.get("y"), 0, 100, 0),
            "w": _number(value.get("w"), 10, 100, 80)}


def _fresh_id(given, prefix, seen):
    if isinstance(given, str) and _ID.match(given) and given not in seen:
        return given
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def validate(content, collection_ids, media_kinds) -> dict:
    """Clean content, or ValueError with a message for the admin."""
    if not isinstance(content, dict):
        raise ValueError("页面内容格式不正确。")
    texts, offers = content.get("texts") or [], content.get("offers") or []
    if not isinstance(texts, list) or len(texts) > MAX_TEXTS:
        raise ValueError(f"文字框最多 {MAX_TEXTS} 个。")
    if not isinstance(offers, list) or len(offers) > MAX_OFFERS:
        raise ValueError(f"价格按钮最多 {MAX_OFFERS} 个。")

    clean_texts, seen = [], set()
    for number, text in enumerate(texts, 1):
        text = text if isinstance(text, dict) else {}
        entry = {"id": _fresh_id(text.get("id"), "t", seen), "html": _rich(text.get("html"), 3000, f"第 {number} 个文字框"),
                 **_box(text), "size": int(_number(text.get("size"), 10, 64, 16)),
                 "color": text.get("color") if isinstance(text.get("color"), str) and _COLOR.match(text["color"]) else "#000000",
                 "align": text.get("align") if text.get("align") in ALIGNS else "center"}
        seen.add(entry["id"])
        clean_texts.append(entry)

    clean_offers, seen = [], set()
    for number, offer in enumerate(offers, 1):
        offer = offer if isinstance(offer, dict) else {}
        label = _plain(offer.get("label"), 40, f"第 {number} 个按钮文字")
        if not label:
            raise ValueError(f"请填写第 {number} 个按钮文字。")
        # Price level: "content" (paid posts only), "wechat" (posts + contact card, the default), or "plans": no price
        # of its own, it opens the subscriptions.
        tier = offer.get("tier") if offer.get("tier") in ("content", "plans") else "wechat"
        amount = None if tier == "plans" else offer.get("amount_cents")
        if tier != "plans" and (not isinstance(amount, int) or isinstance(amount, bool) or not 0 < amount <= MAX_PRICE_CENTS):
            raise ValueError(f"第 {number} 个按钮的金额不正确。")
        if offer.get("unlock") not in collection_ids:
            raise ValueError(f"第 {number} 个按钮解锁的合集不存在。")
        entry = {"id": _fresh_id(offer.get("id"), "o", seen), "label": label, "amount_cents": amount,
                 "unlock": offer["unlock"], "tier": tier}
        seen.add(entry["id"])
        clean_offers.append(entry)

    return {"background": _media(content.get("background"), media_kinds, "public", "背景"),
            "texts": clean_texts, "buttons": _box(content.get("buttons")), "offers": clean_offers,
            "support_label": _plain(content.get("support_label"), 40, "客服链接文字") or "联系客服"}


def load(con, collection, price_cents: int | None) -> dict:
    row = con.execute("SELECT content_json FROM b_pages WHERE collection_id=?", (collection["id"],)).fetchone()
    return json.loads(row["content_json"]) if row else seed(collection, price_cents)


def store(con, collection_id, content):
    con.execute("INSERT INTO b_pages(collection_id,content_json,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(collection_id) DO UPDATE SET content_json=excluded.content_json,updated_at=excluded.updated_at",
                (collection_id, json.dumps(content, ensure_ascii=False), now()))


def on_offer(content, by_subscription, subscribing, wechat_alone) -> list | None:
    """The buttons that sell what this page sells now; None when the page as a whole says something else, and everyone
    should get page A. ``by_subscription``: how this page sells; ``subscribing(id)``: how another one does;
    ``wechat_alone(id)``: whether her WeChat is sold by itself."""
    buttons = content["offers"]
    shown = [o for o in buttons if (by_subscription if o.get("tier") == "plans" else
                                    not subscribing(o["unlock"]) or by_subscription and o.get("tier", "wechat") == "wechat" and wechat_alone(o["unlock"]))]
    if by_subscription and not any(o.get("tier") == "plans" for o in shown) or buttons and not shown:
        return None
    return shown


def offer(content, offer_id):
    return next((o for o in content["offers"] if o["id"] == offer_id), None)
