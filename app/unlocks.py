"""What someone has unlocked of one uploader: bought for good, or by a subscription for now. Every route that guards
something sold asks `unlocked` and nothing else (Facade)."""
from dataclasses import dataclass

from . import subscriptions
from .access import HELD

# What each price level sells. A level this version does not know opens nothing.
SELLS = {"content": frozenset({"posts"}), "wechat": frozenset({"posts", "wechat"}), "contact": frozenset({"wechat"})}


@dataclass(frozen=True)
class Unlocked:
    purchases: tuple = ()                    # paid and not revoked, newest first
    subscribed: frozenset = frozenset()      # features of subscriptions that count now
    current: str | None = None               # the version on sale, which is what a subscription opens

    def of(self, version) -> "Unlocked":
        """Only for this version: the collection's own files never change under a buyer, and a subscriber sees today's."""
        return Unlocked(tuple(p for p in self.purchases if p["version"] == version), self.subscribed if version == self.current else frozenset(), self.current)

    @property
    def features(self) -> frozenset:
        return self.subscribed.union(*(SELLS.get(p["tier"], frozenset()) for p in self.purchases))

    @property
    def posts(self) -> bool:
        return "posts" in self.features

    @property
    def wechat(self) -> bool:
        return "wechat" in self.features

    @property
    def level(self) -> str | None:
        """The page's word for it."""
        return "wechat" if self.wechat else "content" if self.posts else None

    @property
    def purchase(self):
        return self.purchases[0] if self.purchases else None

    @property
    def version(self) -> str | None:
        """Which of the collection's files to show."""
        return self.current if "posts" in self.subscribed or not self.purchase else self.purchase["version"]


def unlocked(con, session_id, collection_id, mode) -> Unlocked:
    """With the account the browser is logged in to. Orders from before price levels existed (tier NULL) bought everything, so they count as 'wechat'."""
    purchases = con.execute(
        "SELECT p.*,o.reference,COALESCE(o.tier,'wechat') tier FROM purchases p "
        f"JOIN orders o ON o.id=p.order_id WHERE {HELD} AND p.collection_id=? AND o.mode=? "
        "AND p.revoked_at IS NULL AND o.status='paid' ORDER BY p.created_at DESC,p.id DESC", (session_id, session_id, collection_id, mode))
    session = con.execute("SELECT user_id FROM sessions WHERE id=?", (session_id,)).fetchone()
    creator = con.execute("SELECT version FROM creators WHERE id=?", (collection_id,)).fetchone()
    features = [s["features"] for s in subscriptions.active(con, mode, session and session["user_id"], collection_id)]
    return Unlocked(tuple(purchases), frozenset().union(*features), creator and creator["version"])
