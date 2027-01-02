"""动态: the posts of every uploader in one list, as one visitor may see them.

What is locked is decided where it always was: `unlocked` says what someone opened, `page.for_viewer` takes out the rest.
Here posts are only put together, so a locked picture is a number and nothing else.

Every post is put in order, but only those that are sent are written out: there may be thousands, and 20 are sent.
"""
import base64
from dataclasses import dataclass
import json

from . import creators, gallery, page as pages, picture_facts, social_top, subscriptions
from .companion_rules import plain
from .unlocks import unlocked

PAGE = 20
NOBODY = "-"   # in an address, where an uploader's name would be; no uploader can have it


def how_sold(con, collection, content) -> str | None:
    """'plans' to subscribe, 'once' for the sale on her own page, None when nothing is on sale."""
    if subscriptions.subscribing(con, collection["id"]):
        return "plans" if subscriptions.on_sale(con, collection["id"]) else None
    return "once" if creators.for_sale(collection, content) else None


@dataclass(frozen=True)
class _View:
    """One uploader's posts for someone who has, or has not, unlocked them."""
    posts: list          # with a picture to see, newest first
    locked: int          # locked pictures in all posts, also in those without one to see
    content: dict        # what `how_sold` asks for


class _Views:
    """Reading a page of thousands of posts takes long, so what came out is kept (Memoization) with all it was made from.
    That is compared each time, so nothing has to be thrown away when a page is saved. One per page, version and
    whether it is unlocked: what a subscriber sees never stands where a stranger's view is looked up."""

    def __init__(self):
        self._kept = {}

    def of(self, text, current, collection, unlocked, ready) -> _View:
        key, made_from = (collection["id"], collection["version"], unlocked), (text, collection["items"], ready)
        if text is None:                                     # never edited: a few posts made from the files
            return self._make(text, current, collection, unlocked, ready)
        before, view = self._kept.get(key, (None, None))
        if before != made_from:
            view = self._make(text, current, collection, unlocked, ready)
            self._kept[key] = made_from, view
        return view

    @staticmethod
    def _make(text, current, collection, unlocked, ready) -> _View:
        content = pages.opened(text, current)
        posts = pages.for_viewer(content, collection, unlocked, 0, videos=ready)["posts"]
        shown = sorted((post for post in posts if post["items"]), key=_age)      # one preview is enough
        return _View(shown, sum(post.get("locked_count", 0) for post in posts), {"price_cents": content["price_cents"]})


@dataclass(frozen=True)
class _Hers:
    """An uploader, and her posts as this visitor may see them."""
    creator: dict
    current: dict        # her collection as it is on sale
    collection: dict     # the version this visitor sees
    has: bool
    view: _View


class Feed:
    def __init__(self, db, catalog, videos, mode):
        self.db, self.catalog, self.videos, self.mode = db, catalog, videos, mode
        self.views = _Views()

    # ---- pictures ---------------------------------------------------------------------
    def _uploaded(self, media_id):
        with self.db.connection() as con:
            return pages.picture(con, media_id)[0]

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
    def _hers(self, con, creator, sid) -> _Hers:
        current = self.catalog.get(creator["id"])
        held = unlocked(con, sid, creator["id"], self.mode)
        collection = self.catalog.get(creator["id"], held.version) if held.posts else current
        view = self.views.of(pages.saved(con, creator["id"]), current, collection, held.posts, self.videos.ready(con, creator["id"]))
        return _Hers(creator, current, collection, held.posts, view)

    def _written(self, con, few) -> list:
        """Posts as the page gets them. ``few`` are (uploader or None, post) pairs: call it only for what is sent."""
        whole = gallery.some(con, [post["id"] for her, post in few if not her])
        sells, index = {}, {}
        for her in {id(her): her for her, _ in few if her}.values():
            sells[her.creator["id"]] = how_sold(con, her.current, her.view.content)
            index[her.creator["id"]] = {item["id"]: item for item in her.collection["items"]}

        def hers(her, post):
            own = her.creator["id"]
            return {"id": post["id"], "creator": {**{key: her.creator[key] for key in ("name", "slug", "avatar")}, "sells": sells[own], "has": her.has},
                    "text": "\n".join(filter(None, (plain(post["text"]), plain(post.get("hidden_text"))))),
                    "at": post.get("publish_at"), "time": post["time"], "locked": post.get("locked_count", 0),
                    "pictures": [self._picture(entry, her.collection, index[own]) for entry in post["items"]]}

        def nobodys(post):
            return {"id": post["id"], "creator": None, "text": post["text"], "at": post["publish_at"], "time": "", "locked": 0,
                    "pictures": [self._picture({"media": media_id}, None, {}) for media_id in post["pictures"]]}

        return self._with_facts([hers(her, post) if her else nobodys(whole[post["id"]]) for her, post in few if her or post["id"] in whole])

    def _all(self, con, sid) -> tuple[list, int]:
        """((uploader or None, post) pairs, how many of them are on top). On top: the latest few of each uploader the admin chose
        (app/social_top.py). Both parts are newest first. Posts from before posts had a time come last, in the admin's order."""
        top, first, rest = social_top.chosen(con, self.mode), [], [(None, post) for post in gallery.out(con)]
        for creator in creators.public(con, self.mode):
            her = self._hers(con, creator, sid)
            pairs = [(her, post) for post in her.view.posts]
            most = top["posts"] if creator["id"] in top["creators"] else 0
            first += pairs[:most]
            rest += pairs[most:]
        return [*sorted(first, key=_pair_age), *sorted(rest, key=_pair_age)], len(first)

    def page(self, con, sid, after=None) -> dict:
        """``after``: where the page before ended. Found by the post itself, so a new post on top moves nothing. When it is
        gone, by its part and time: a post may then be sent twice, which the page leaves out, but none is skipped."""
        (posts, on_top), start = self._all(con, sid), 0
        marks = [[int(n >= on_top), post.get("publish_at") or 0, her.creator["slug"] if her else NOBODY, post["id"]] for n, (her, post) in enumerate(posts)]
        if after:
            seen = _opened(after)
            start = marks.index(seen) + 1 if seen in marks else next((n for n, (part, at, *_) in enumerate(marks) if (part, -at) >= (seen[0], -seen[1])), len(posts))
        end = start + PAGE
        return {"posts": self._written(con, posts[start:end]), "next": _closed(marks[end - 1]) if end < len(posts) else None}

    def latest(self, con, sid, creator, most) -> tuple[list, int]:
        """(her newest pictures someone may see, how many locked ones to show beside them)."""
        her = self._hers(con, creator, sid)
        few = self._written(con, [(her, post) for post in her.view.posts[:most]])
        pictures = [picture for post in few for picture in post["pictures"]][:most]
        return pictures, min(most - len(pictures), her.view.locked)

    def one(self, con, sid, slug, post_id) -> dict | None:
        creator = None if slug == NOBODY else creators.at(con, self.mode, slug)
        if not creator and slug != NOBODY:
            return None
        if not creator and not any(post["id"] == post_id for post in gallery.out(con)):    # given to an uploader since the link was shared
            creator = next((c for c in creators.public(con, self.mode) if any(post["id"] == post_id for post in self._hers(con, c, sid).view.posts)), None)
        her = creator and self._hers(con, creator, sid)
        found = next((post for post in (her.view.posts if her else gallery.out(con)) if post["id"] == post_id), None)
        return next(iter(self._written(con, [(her, found)])), None) if found else None


def _age(post) -> int:
    return -(post.get("publish_at") or 0)


def _pair_age(pair) -> int:
    return _age(pair[1])


def _closed(mark) -> str:
    return base64.urlsafe_b64encode(json.dumps(mark).encode()).decode()


def _opened(text) -> list:
    """ValueError for anything this site did not write."""
    mark = json.loads(base64.urlsafe_b64decode(text.encode()))
    if not isinstance(mark, list) or len(mark) != 4 or not all(isinstance(number, int) for number in mark[:2]):
        raise ValueError("not a mark")
    return mark
