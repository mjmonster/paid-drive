"""The uploaders as the new app shows them: the list in 聊天, one uploader's page, and someone's own subscriptions."""
from dataclasses import dataclass
from typing import Any

from . import backgrounds, creators, page as pages, subscriptions, uploaders
from .access import now
from .companion_rules import plain
from .social_posts import how_sold
from .unlocks import unlocked

LATEST = 4


def days_left(subscription) -> int:
    return -(-(subscription["expires_at"] - now()) // 86400)


@dataclass(frozen=True)
class Directory:
    catalog: Any
    mode: str
    feed: Any            # app/social_posts.py
    chat_open: Any       # (con, collection) -> may fans chat with her AI
    talks: Any           # (con, user_id) -> {uploader: {last, unread}}, the conversations with people
    talk_open: Any       # (con, user_id, creator_id) -> may this account chat with a person there

    def _card(self, con, creator, user_id) -> dict:
        page = pages.load(con, self.catalog.get(creator["id"]))
        picture = backgrounds.shown(con, creator["id"]) or page["cover"].get("image")
        return {"name": creator["name"], "slug": creator["slug"], "avatar": creator["avatar"], "signature": plain(page["profile"]["bio"]),
                "background": f"/page-media/{picture}" if picture else None,
                "talk": f"/chat/{creator['slug']}" if self.talk_open(con, user_id, creator["id"]) else None,
                "chat": f"/c/{creator['slug']}/chat" if self.chat_open(con, self.catalog.get(creator["id"])) else None}

    def listing(self, con, sid, user_id) -> dict:
        """Who wrote something unread stays on top, also after the subscription ended: the red number must lead somewhere."""
        groups, talks = {"subscribed": [], "more": []}, self.talks(con, user_id)
        for creator in creators.public(con, self.mode):
            has = unlocked(con, sid, creator["id"], self.mode).features or subscriptions.active(con, self.mode, user_id, creator["id"])
            talk = talks.get(creator["id"], {"last": None, "unread": 0})
            groups["subscribed" if has or talk["unread"] else "more"].append({**self._card(con, creator, user_id), **talk, "has": bool(has)})
        return groups

    def _wechat(self, con, collection, held) -> str | None:
        if held.wechat:
            return "open"
        alone = not subscriptions.subscribing(con, collection["id"]) or subscriptions.wechat_alone(con, collection["id"])
        return "sale" if alone and creators.for_sale(collection, pages.load(con, collection)) else None

    def one(self, con, sid, user_id, slug) -> dict | None:
        creator = next((c for c in creators.public(con, self.mode) if c["slug"] == slug), None)
        if not creator:
            return None
        collection, held = self.catalog.get(creator["id"]), unlocked(con, sid, creator["id"], self.mode)
        running = subscriptions.active(con, self.mode, user_id, creator["id"])
        last = max(running, key=lambda s: s["expires_at"], default=None)
        mine = user_id is not None and creator["id"] in uploaders.pages_of(con, user_id)
        page = pages.load(con, collection)
        pictures, locked = self.feed.latest(con, sid, creator, LATEST)
        return {**self._card(con, creator, user_id), "tags": page["profile"]["tags"], "pictures": pictures, "locked": locked,
                "plan": {"name": last["name"], "days_left": days_left(last)} if last else None, "bought": bool(held.purchases),
                "sells": how_sold(con, collection, page), "wechat": self._wechat(con, collection, held),
                "mine": mine, **({"waiting": backgrounds.is_waiting(con, creator["id"])} if mine else {})}

    def mine(self, con, user_id) -> dict:
        """What this account subscribes to, the one that ends first on top, and the pages it looks after."""
        known = {c["id"]: c for c in creators.public(con, self.mode)}
        running = sorted(subscriptions.of_user(con, self.mode, user_id), key=lambda s: s["expires_at"])
        return {"subscriptions": [{"name": s["name"], "days_left": days_left(s), "expires_at": s["expires_at"], "features": s["features"], "daily_replies": s["daily_replies"],
                                   "creator": self._card(con, known[s["creator_id"]], user_id) if s["creator_id"] in known else None} for s in running],
                "pages": [{"name": known[i]["name"], "slug": known[i]["slug"]} for i in uploaders.pages_of(con, user_id) if i in known]}
