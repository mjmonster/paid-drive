"""动态: the posts of every uploader in one list, as one visitor may see them.

What is locked is decided where it always was: `unlocked` says what someone opened, `page.for_viewer` takes out the rest.
Here posts are only put together, so a locked picture is a number and nothing else.
"""
import base64
import json

from . import creators, gallery, page as pages, picture_facts, subscriptions
from .companion_rules import plain
from .unlocks import unlocked

PAGE = 20
NOBODY = "-"   # in an address, where an uploader's name would be; no uploader can have it


def how_sold(con, collection, content) -> str | None:
    """'plans' to subscribe, 'once' for the sale on her own page, None when nothing is on sale."""
    if subscriptions.subscribing(con, collection["id"]):
        return "plans" if subscriptions.on_sale(con, collection["id"]) else None
    return "once" if creators.for_sale(collection, content) else None


class Feed:
    def __init__(self, db, catalog, videos, mode):
        self.db, self.catalog, self.videos, self.mode = db, catalog, videos, mode

    # ---- pictures ---------------------------------------------------------------------
    def _uploaded(self, media_id):
        with self.db.connection() as con:
            return con.execute("SELECT data FROM page_media WHERE id=?", (media_id,)).fetchone()["data"]

    def _picture(self, entry, collection, index):
        """(what the page gets, key of its facts, how to read it)."""
        if isinstance(entry, dict) and "video" in entry:
            address = f"/video/{entry['video']}"
            cover = "blur" if entry["cover"] is None else entry["cover"]
            return {"src": f"{address}/poster?v={cover}", "video": address if entry["playable"] else None, "seconds": entry["seconds"]}, None, None
        if isinstance(entry, dict) and "media" in entry:
            return {"src": f"/page-media/{entry['media']}"}, "page-" + entry["media"], lambda: self._uploaded(entry["media"])
        item = index[entry["item"] if isinstance(entry, dict) else entry]
        return ({"src": f"/media/{collection['id']}/{collection['version']}/{item['id']}", "width": item["width"], "height": item["height"]},
                item["sha256"], lambda: self.catalog.checked_file(item).read_bytes())

    def _with_facts(self, posts) -> list:
        """Only for the posts that are sent: reading a new picture takes a moment."""
        wanted = {key: read for post in posts for _, key, read in post["pictures"] if key}
        facts = picture_facts.of(self.db, wanted) if wanted else {}
        return [{**post, "pictures": [{**facts.get(key, picture_facts.NOTHING), **shown} for shown, key, _ in post["pictures"]]} for post in posts]

    # ---- posts ------------------------------------------------------------------------
    def _hers(self, con, creator, sid) -> list:
        current = self.catalog.get(creator["id"])
        held = unlocked(con, sid, creator["id"], self.mode)
        collection = self.catalog.get(creator["id"], held.version) if held.posts else current
        index = {item["id"]: item for item in collection["items"]}
        content = pages.load(con, current)
        view = pages.for_viewer(content, collection, held.posts, 0, videos=self.videos.ready(con, creator["id"]))
        who = {**{key: creator[key] for key in ("name", "slug", "avatar")}, "sells": how_sold(con, current, content), "has": held.posts}
        return [{"id": post["id"], "creator": who, "text": "\n".join(filter(None, (plain(post["text"]), plain(post.get("hidden_text"))))),
                 "at": post.get("publish_at"), "time": post["time"], "locked": post.get("locked_count", 0),
                 "pictures": [self._picture(entry, collection, index) for entry in post["items"]]} for post in view["posts"]]

    def _nobodys(self, con) -> list:
        return [{"id": post["id"], "creator": None, "text": post["text"], "at": post["publish_at"], "time": "", "locked": 0,
                 "pictures": [self._picture({"media": media_id}, None, {}) for media_id in post["pictures"]]} for post in gallery.out(con)]

    def _all(self, con, sid) -> list:
        """Newest first. Posts from before posts had a time come last, in the admin's order."""
        posts = self._nobodys(con) + [post for creator in creators.public(con, self.mode) for post in self._hers(con, creator, sid)]
        return sorted((post for post in posts if post["pictures"]), key=lambda post: -(post["at"] or 0))

    @staticmethod
    def _mark(post) -> list:
        return [post["at"] or 0, post["creator"]["slug"] if post["creator"] else NOBODY, post["id"]]

    def page(self, con, sid, after=None) -> dict:
        """``after``: where the page before ended. Found by the post itself, so a new post on top moves nothing."""
        posts, start = self._all(con, sid), 0
        if after:
            seen = _opened(after)
            marks = [self._mark(post) for post in posts]
            start = marks.index(seen) + 1 if seen in marks else next((n for n, mark in enumerate(marks) if mark[0] < seen[0]), len(posts))
        shown = posts[start:start + PAGE]
        return {"posts": self._with_facts(shown), "next": _closed(self._mark(shown[-1])) if start + PAGE < len(posts) else None}

    def latest(self, con, sid, creator, most) -> tuple[list, int]:
        """(her newest pictures someone may see, how many locked ones to show beside them)."""
        posts = sorted(self._hers(con, creator, sid), key=lambda post: -(post["at"] or 0))
        few = [post for post in posts if post["pictures"]][:most]
        pictures = [picture for post in self._with_facts(few) for picture in post["pictures"]][:most]
        return pictures, min(most - len(pictures), sum(post["locked"] for post in posts))

    def one(self, con, sid, slug, post_id) -> dict | None:
        found = next((post for post in self._all(con, sid) if self._mark(post)[1:] == [slug, post_id]), None)
        return self._with_facts([found])[0] if found else None


def _closed(mark) -> str:
    return base64.urlsafe_b64encode(json.dumps(mark).encode()).decode()


def _opened(text) -> list:
    """ValueError for anything this site did not write."""
    mark = json.loads(base64.urlsafe_b64decode(text.encode()))
    if not isinstance(mark, list) or len(mark) != 3 or not isinstance(mark[0], int):
        raise ValueError("not a mark")
    return mark
