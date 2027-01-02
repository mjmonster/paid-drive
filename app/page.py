"""The editable profile page shown for a collection.

Pure content rules (seed, validate, sanitise, project for a viewer) plus the few
SQLite reads/writes they need. HTTP concerns live in main.py / admin_web.py.

Content is stored as JSON keyed by collection id. Images uploaded for the page
are referenced by media id; collection images by item id. A *free* post may only
show the collection's free-preview items, so the existing media permission check
(preview index or purchase) stays the single gate for paid originals.
"""
from copy import deepcopy
from html import escape
from html.parser import HTMLParser
from types import MappingProxyType
import json
import re
import uuid

from fastapi import HTTPException

from . import image_storage
from .access import audit, now

SHORT, LINE, RICH = 40, 200, 3000
SUPPORT_TEXT = "遇到付款或访问问题，可通过微信联系我们，并提供订单和付款信息。"
MAX_POSTS, MAX_TAGS = 50, 12
MAX_HIGHLIGHTS = 4
HIGHLIGHT_ICONS = ("tag", "chat")
# The page's words while it sells by subscription (app/subscriptions.py). The price on the card is the lowest one.
SUBSCRIBE_DEFAULT = {"eyebrow": "订阅会员", "title": "订阅后，看全部付费动态", "text": "付一次用一段时间，不会自动续费。", "button": "查看订阅套餐", "lock_button": "订阅后查看",
                     "sheet_title": "选择订阅套餐", "sheet_text": "付款后立即生效，不会自动续费。", "done": "订阅成功", "chat_button": "订阅后聊天", "chat_text": "订阅后，每天都能和她聊。"}
# The editor's own words for posts with a publishing time; visitors never get them.
SCHEDULE_DEFAULT = {"button": "定时发布", "title": "定时发布", "text": "到时间后自动出现在主页，之前只有后台能看到。时间按北京时间，请选整点或半点。", "save": "确定", "now": "立即发布", "cancel": "取消",
                    "badge": "待发布", "queue": "等待发布的动态"}
PEERS_DEFAULT = {"title": "其他UP主", "note": "点一下，去他们主页看看"}
MAX_PAGE_BYTES = 2 * 1024 * 1024  # an admin page save: many posts, any number of pictures each
MAX_PRICE_CENTS = 100_000_000
EDITED_LABEL = "已编辑"
LOOK_EVERY = 1800   # seconds between two looks for posts that are due; the editor offers the same times (editor.js)
LAST_MOMENT = 4_102_444_800   # the year 2100: a publishing time beyond it was sent in milliseconds
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class _RichText(HTMLParser):
    """Rebuilds markup from tokens: only <b>, <em> and <br> survive, text is escaped."""
    INLINE = {"b": "b", "strong": "b", "em": "em", "i": "em"}
    BLOCK = {"div", "p", "li"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.open = [], []

    def handle_starttag(self, tag, attrs):
        if tag in self.INLINE:
            name = self.INLINE[tag]
            self.out.append(f"<{name}>")
            self.open.append(name)
        elif tag == "br" or (tag in self.BLOCK and self.out):
            self.out.append("<br>")

    def handle_startendtag(self, tag, attrs):
        if tag == "br":
            self.out.append("<br>")

    def handle_endtag(self, tag):
        name = self.INLINE.get(tag)
        if name in self.open:
            while self.open:
                closing = self.open.pop()
                self.out.append(f"</{closing}>")
                if closing == name:
                    break

    def handle_data(self, data):
        self.out.append(escape(_CONTROL.sub("", data), quote=False))

    def result(self):
        self.close()
        self.out.extend(f"</{name}>" for name in reversed(self.open))
        text = "".join(self.out)
        return re.sub(r"^(?:<br>)+|(?:<br>)+$", "", text)


def sanitize_rich(value) -> str:
    parser = _RichText()
    parser.feed(str(value or ""))
    return parser.result()


def _plain(value, limit, label):
    text = _CONTROL.sub("", str(value or "")).strip()
    if len(text) > limit:
        raise ValueError(f"{label}太长了（最多 {limit} 个字）。")
    return text


def _rich(value, limit, label):
    text = sanitize_rich(value)
    if len(text) > limit:
        raise ValueError(f"{label}太长了。")
    return text


def seed(collection) -> dict:
    """Starting content for a collection that has never been edited."""
    items = [item["id"] for item in collection["items"]]
    free, paid = items[:collection["preview_count"]], items[collection["preview_count"]:]
    name = collection.get("creator") or collection["title"]
    posts = []   # a creator made in the admin portal has no files: its posts are written in the editor
    if free:
        posts.append({"id": "p-free", "time": "", "text": "先看看这几张。", "locked": False, "hidden_text": "", "items": free})
    if paid:
        posts.append({"id": "p-paid-1", "time": "", "text": f"还有 {len(paid)} 张，付款后解锁。",
                      "locked": True, "hidden_text": "", "items": paid})
    return {
        "price_cents": collection["price_cents"],
        "cover": {"kicker": name, "status": "持续更新", "title": escape(collection["title"]),
                  "subtitle": collection.get("subtitle") or "", "image": None},
        "profile": {"name": name, "handle": "原创图片合集", "bio": escape(collection.get("description") or ""),
                    "tags": [], "avatar": None, "highlights": [], "highlights_on": True,
                    "side_button": {"label": "", "icon": None, "image": None},
                    "unlock_label": "解锁", "paid_label": "联系方式"},
        "peers": dict(PEERS_DEFAULT),
        "subscribe": dict(SUBSCRIBE_DEFAULT),
        "schedule": dict(SCHEDULE_DEFAULT),
        "offer": {"on": True, "eyebrow": "一次解锁", "title": f"一次付款，解锁全部 <em>{len(items)} 张</em>" if items else "一次付款，解锁全部内容",
                  "desc": "付款后可反复查看和下载。", "line": "", "price_note": "一次付清",
                  "tag": "可反复查看", "button": "解锁全部内容", "show_count": True,
                  "count_label": "人已解锁", "count_text": "", "dock_button": "解锁"},
        "feed": {"title": "最新动态", "note": "", "lock_button": "解锁查看", "edited_label": EDITED_LABEL},
        "checkout": {"title": "解锁全部内容", "subtitle": "付款后可反复查看和下载。", "note": "付款后立即解锁"},
        # Level 1 (content only); off until the admin sets content_price_cents.
        "content_price_cents": None,
        "checkout_content": {"title": "解锁付费内容", "subtitle": "付款后可查看全部动态，不含微信。", "note": "付款后立即解锁"},
        "posts": posts,
        "contact": {"title": "联系方式", "subtitle": "", "wechat_id": "", "qr": None, "notes": ""},
        "support": {"label": "联系客服", "title": "联系客服", "text": SUPPORT_TEXT, "qr": None},
        "footer": {"title": name, "text": "© 2026"},
    }


def _media(value, kinds, want, label):
    if value in (None, ""):
        return None
    if value not in kinds:
        raise ValueError(f"{label}图片不存在，请重新上传。")
    if kinds[value] != want:
        raise ValueError(f"{label}需要{'公开' if want == 'public' else '私密'}图片，请重新上传。")
    return value


def _post_items(items, number, locked, index, preview_count, media_kinds, video_kinds) -> list:
    """A post's pictures and videos: "<item id>" picks a collection picture, {"media": id} is an
    uploaded picture and {"video": id} an uploaded video (app/videos.py).
    Uploads follow the post: public in a free post, private (buyers only) in a locked one.
    In a locked post a picture may carry "preview": true, so anyone may see it; a collection
    picture marked so is written {"item": id, "preview": true}. A video marked so shows its poster
    only. Free posts drop the flag."""
    if not isinstance(items, list):
        raise ValueError(f"第 {number} 条动态的图片格式不正确。")
    clean, seen = [], set()
    for item in items:
        preview = locked and isinstance(item, dict) and item.get("preview") is True
        if isinstance(item, dict) and "media" in item:
            media = _media(item.get("media"), media_kinds, "private" if locked else "public", f"第 {number} 条动态的")
            if not media:
                raise ValueError(f"第 {number} 条动态里有一张图片不存在，请重新上传。")
            entry, key = {"media": media}, "media:" + media
            if preview:
                entry["preview"] = True
        elif isinstance(item, dict) and "video" in item:
            video = item.get("video")
            if not isinstance(video, str) or video not in video_kinds:
                raise ValueError(f"第 {number} 条动态里有一个视频不存在，请重新上传。")
            if video_kinds[video] != ("private" if locked else "public"):
                raise ValueError(f"第 {number} 条动态需要{'私密' if locked else '公开'}视频，请重新上传。")
            entry, key = {"video": video, **({"preview": True} if preview else {})}, "video:" + video
        else:
            item_id = item.get("item") if isinstance(item, dict) else item
            if not isinstance(item_id, str) or item_id not in index:
                raise ValueError(f"第 {number} 条动态里有一张图片已不在合集中。")
            if not locked and index[item_id] >= preview_count:
                raise ValueError(f"第 {number} 条是公开动态，只能放预览图片；付费图片请放进上锁的动态。")
            entry, key = ({"item": item_id, "preview": True} if preview else item_id), "item:" + item_id
        if key in seen:
            raise ValueError(f"第 {number} 条动态里有重复的图片或视频。")
        seen.add(key)
        clean.append(entry)
    return clean


def _moment(value, number):
    """Unix seconds, or None for a post that is out at once. A time gone by stays: it says when the post came out."""
    if value is not None and (type(value) is not int or not 0 < value < LAST_MOMENT):
        raise ValueError(f"第 {number} 条动态的发布时间不正确。")
    return value


def is_out(post) -> bool:
    """Whether anyone but the admin may know of this post. The one rule for it (a Specification);
    the timer below ends the wait, and the admin hides a post and shows it again."""
    return not post.get("waiting") and not post.get("hidden")


def _said(post) -> list:
    """What a reader gets from a post: its words and pictures, not how it is labelled, locked or previewed."""
    pictures = [{k: v for k, v in entry.items() if k != "preview"} if isinstance(entry, dict) else {"item": entry} for entry in post.get("items", [])]
    return [post.get("text") or "", post.get("hidden_text") or "", pictures]


def settled(posts, before) -> list:
    """The posts of a save, each with its time and whether it was edited, latest on top. ``before`` are the saved
    ones: a post that is new, or whose schedule was dropped, comes out now. Posts from before there were times have
    none; they stay below, in the admin's order. Edited means changed after it came out."""
    known, result = {post["id"]: post for post in before}, []
    for post in posts:
        old, at = known.get(post["id"]), post["publish_at"]
        if not at and (old is None or old.get("publish_at")):
            at = now()
        edited = None
        if old and not old.get("waiting") and not post.get("waiting"):    # also while it is hidden
            edited = old.get("edited_at") if _said(old) == _said(post) else now()
        result.append({**post, "publish_at": at, "edited_at": edited})
    return sorted(result, key=lambda post: -(post["publish_at"] or 0))


def with_unseen(content, known, before):
    """A save with the posts that were added while the editor was open (app/imports.py adds some): it sends the whole page,
    and would take them away unseen. ``known``: the ids it was opened with, None from an editor that does not say."""
    posts = content.get("posts")
    if known is None or not isinstance(posts, list):
        return content
    sent = {post.get("id") for post in posts if isinstance(post, dict)}
    return {**content, "posts": [*posts, *(post for post in before if post["id"] not in sent and post["id"] not in known)]}


def previews(content) -> tuple[set, set]:
    """(collection item ids, uploaded media and video ids) marked as previews in locked posts:
    anyone may load the picture, or the video's poster."""
    items, media = set(), set()
    for post in content.get("posts", []):
        if not post.get("locked") or not is_out(post):
            continue
        for entry in post.get("items", []):
            if isinstance(entry, dict) and entry.get("preview") is True:
                if "media" in entry:
                    media.add(entry["media"])
                elif "video" in entry:
                    media.add(entry["video"])
                elif "item" in entry:
                    items.add(entry["item"])
    return items, media


def _peers(value) -> dict:
    """Heading of the creator row. Who is in it is one shared list (app/creators.py)."""
    peers = value if isinstance(value, dict) else {}
    return {"title": _plain(peers.get("title"), SHORT, "其他UP主标题") or PEERS_DEFAULT["title"],
            "note": _plain(peers.get("note"), SHORT, "其他UP主备注")}


def _subscribe(value) -> dict:
    given = value if isinstance(value, dict) else {}
    longest = {"text": LINE, "sheet_text": LINE, "chat_text": LINE, "title": SHORT, "sheet_title": SHORT}
    return {name: _plain(given.get(name), longest.get(name, 16), "订阅文字") or usual for name, usual in SUBSCRIBE_DEFAULT.items()}


def _schedule(value) -> dict:
    given = value if isinstance(value, dict) else {}
    return {name: _plain(given.get(name), LINE if name == "text" else 16, "定时发布的文字") or usual for name, usual in SCHEDULE_DEFAULT.items()}


def _highlights(value) -> list:
    """Optional sell-point badges under the profile tags: {icon, title, sub}."""
    items = value if isinstance(value, list) else []
    if len(items) > MAX_HIGHLIGHTS:
        raise ValueError(f"卖点徽章最多 {MAX_HIGHLIGHTS} 个。")
    highlights = []
    for number, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError("卖点徽章格式不正确。")
        title = _plain(item.get("title"), SHORT, f"卖点{number}标题")
        sub = _plain(item.get("sub"), LINE, f"卖点{number}说明")
        if not title and not sub:
            continue
        icon = item.get("icon") if item.get("icon") in HIGHLIGHT_ICONS else "tag"
        highlights.append({"icon": icon, "title": title, "sub": sub})
    return highlights


def validate(content, collection, media_kinds, video_kinds=MappingProxyType({})) -> dict:
    """Return a clean copy of editor-submitted content, or raise ValueError (Chinese message)."""
    if not isinstance(content, dict):
        raise ValueError("页面内容格式不正确。")
    get = lambda key: content.get(key) if isinstance(content.get(key), dict) else {}
    cover, profile, offer, feed, contact, footer, checkout, checkout_content = (get(k) for k in (
        "cover", "profile", "offer", "feed", "contact", "footer", "checkout", "checkout_content"))
    price = content.get("price_cents")   # None: not priced yet; only a creator that is not active may stay so
    if price is not None and (type(price) is not int or not 1 <= price <= MAX_PRICE_CENTS):
        raise ValueError("价格需在 0.01 元到 100 万元之间。")
    # Level 1 ("content": paid posts only) must cost less than level 2 (posts + WeChat); empty = off.
    content_price = content.get("content_price_cents")
    if content_price is not None and (price is None or type(content_price) is not int or not 1 <= content_price < price):
        raise ValueError("只解锁内容的价格需低于解锁微信的价格（可留空表示不提供）。")
    tags = profile.get("tags") or []
    if not isinstance(tags, list) or len(tags) > MAX_TAGS:
        raise ValueError(f"标签最多 {MAX_TAGS} 个。")
    side = profile.get("side_button") if isinstance(profile.get("side_button"), dict) else {}
    support = content["support"] if isinstance(content.get("support"), dict) else {"text": SUPPORT_TEXT}

    index = {item["id"]: i for i, item in enumerate(collection["items"])}
    posts_in = content.get("posts") or []
    if not isinstance(posts_in, list) or len(posts_in) > MAX_POSTS:
        raise ValueError(f"动态最多 {MAX_POSTS} 条。")
    posts, seen = [], set()
    for number, post in enumerate(posts_in, 1):
        if not isinstance(post, dict):
            raise ValueError("动态格式不正确。")
        locked = post.get("locked") is True
        items = _post_items(post.get("items"), number, locked, index, collection["preview_count"], media_kinds, video_kinds)
        post_id = str(post.get("id") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", post_id) or post_id in seen:
            post_id = "p-" + uuid.uuid4().hex[:12]
        seen.add(post_id)
        posts.append({"id": post_id, "time": _plain(post.get("time"), SHORT, "动态时间"),
                      "text": _rich(post.get("text"), RICH, "动态正文"), "locked": locked,
                      "hidden_text": _rich(post.get("hidden_text"), RICH, "付费正文"), "items": list(items),
                      "note": _plain(post.get("note"), SHORT, "上锁动态小字"), "pinned": post.get("pinned") is True,
                      "publish_at": (moment := _moment(post.get("publish_at"), number)), "waiting": (moment or 0) > now(), "hidden": post.get("hidden") is True})
    # The pinned post keeps its place here; the page shows it in its own section on top (render.js).
    if sum(post["pinned"] for post in posts) > 1:
        raise ValueError("只能置顶一条动态。")

    return {
        "price_cents": price,
        "cover": {"kicker": _plain(cover.get("kicker"), SHORT, "封面小字"), "status": _plain(cover.get("status"), SHORT, "封面状态"),
                  "title": _rich(cover.get("title"), LINE, "封面标题"), "subtitle": _plain(cover.get("subtitle"), LINE, "封面副标题"),
                  "image": _media(cover.get("image"), media_kinds, "public", "封面")},
        "profile": {"name": _plain(profile.get("name"), SHORT, "名字"), "handle": _plain(profile.get("handle"), SHORT, "名字下方小字"),
                    "bio": _rich(profile.get("bio"), RICH, "简介"),
                    "tags": [t for t in (_plain(t, 20, "标签") for t in tags) if t],
                    "avatar": _media(profile.get("avatar"), media_kinds, "public", "头像"),
                    "highlights": _highlights(profile.get("highlights")),
                    "highlights_on": profile.get("highlights_on") is not False,   # pages saved before the switch: on
                    "side_button": {"label": _plain(side.get("label"), 12, "头像旁按钮"),
                                    "icon": _media(side.get("icon"), media_kinds, "public", "头像旁按钮图标"),
                                    "image": _media(side.get("image"), media_kinds, "public", "头像旁按钮弹窗")},
                    "unlock_label": _plain(profile.get("unlock_label"), 12, "头像旁解锁按钮") or "解锁",
                    "paid_label": _plain(profile.get("paid_label"), 12, "付款后头像旁按钮") or "联系方式"},
        "peers": _peers(content.get("peers")),
        "subscribe": _subscribe(content.get("subscribe")),
        "schedule": _schedule(content.get("schedule")),
        "offer": {"on": offer.get("on") is not False,   # pages saved before the switch: on
                  "eyebrow": _plain(offer.get("eyebrow"), SHORT, "价格卡小标签"), "title": _rich(offer.get("title"), LINE, "价格卡标题"),
                  "desc": _plain(offer.get("desc"), LINE, "价格卡说明"), "line": _plain(offer.get("line"), LINE, "价格卡补充"),
                  "price_note": _plain(offer.get("price_note"), SHORT, "价格备注"), "tag": _plain(offer.get("tag"), SHORT, "价格卡角标"),
                  "button": _plain(offer.get("button"), 20, "按钮文字") or "解锁", "show_count": offer.get("show_count") is not False,
                  "count_label": _plain(offer.get("count_label"), 12, "解锁人数文字") or "人已解锁",
                  "count_text": _plain(offer.get("count_text"), SHORT, "价格卡人数文字"),
                  "dock_button": _plain(offer.get("dock_button"), 12, "底栏按钮") or "解锁"},
        "feed": {"title": _plain(feed.get("title"), SHORT, "动态标题"), "note": _plain(feed.get("note"), SHORT, "动态备注"),
                 "lock_button": _plain(feed.get("lock_button"), 16, "上锁动态按钮") or "解锁查看",
                 "edited_label": _plain(feed.get("edited_label", EDITED_LABEL), 12, "编辑过的标记")},
        "content_price_cents": content_price,
        "checkout_content": {"title": _plain(checkout_content.get("title"), SHORT, "内容付款弹窗标题") or "解锁付费内容",
                             "subtitle": _plain(checkout_content.get("subtitle"), LINE, "内容付款弹窗说明"),
                             "note": _plain(checkout_content.get("note"), LINE, "内容付款弹窗提示")},
        "checkout": {"title": _plain(checkout.get("title"), SHORT, "付款弹窗标题") or "解锁全部内容",
                     "subtitle": _plain(checkout.get("subtitle"), LINE, "付款弹窗说明"),
                     "note": _plain(checkout.get("note"), LINE, "付款弹窗提示")},
        "posts": posts,
        "contact": {"title": _plain(contact.get("title"), SHORT, "联系方式标题"), "subtitle": _plain(contact.get("subtitle"), LINE, "联系方式说明"),
                    "wechat_id": _plain(contact.get("wechat_id"), 64, "微信号"),
                    "qr": _media(contact.get("qr"), media_kinds, "private", "联系方式二维码"),
                    "notes": _rich(contact.get("notes"), RICH, "联系方式备注")},
        # Shown to everyone (it is how buyers without access get help), so its QR is public.
        "support": {"label": _plain(support.get("label"), 12, "客服按钮") or "联系客服",
                    "title": _plain(support.get("title"), SHORT, "客服弹窗标题") or "联系客服",
                    "text": _plain(support.get("text"), LINE, "客服弹窗说明"),
                    "qr": _media(support.get("qr"), media_kinds, "public", "客服二维码")},
        "footer": {"title": _plain(footer.get("title"), SHORT, "页脚标题"), "text": _rich(footer.get("text"), LINE, "页脚文字")},
    }


def _still_present(entry, present, videos) -> bool:
    """Uploaded pictures always are; a video once converted; a collection picture while it is
    in this version of the collection."""
    if isinstance(entry, dict):
        if "video" in entry:
            return entry["video"] in videos
        return entry["item"] in present if "item" in entry else True
    return entry in present


def for_viewer(content, collection, unlocked: bool, payer_count: int, wechat: bool | None = None,
               peers=(), for_sale: bool = True, videos=MappingProxyType({}), subscribe=MappingProxyType({"on": False, "wechat_alone": True, "plans": [], "mine": []})) -> dict:
    """What a browser may see: paid text and paid image ids once unlocked (either level);
    the contact card only at the WeChat level (``wechat`` defaults to ``unlocked``).
    ``videos`` is {id: {seconds, cover}} of the converted ones; each says whether this browser may play it.
    ``subscribe``: whether the page sells by subscription, and which.
    ``peers`` is the shared creator row; without ``for_sale`` the page offers no purchase."""
    wechat = unlocked if wechat is None else wechat
    view = deepcopy(content)
    present = {item["id"] for item in collection["items"]}
    view.pop("schedule", None)
    view["posts"] = [post for post in view["posts"] if is_out(post)]
    for post in view["posts"]:
        post["items"] = [item for item in post["items"] if _still_present(item, present, videos)]
        for item in post["items"]:
            if isinstance(item, dict) and "video" in item:
                item.update(videos[item["video"]], playable=unlocked or not post["locked"])
        if post["locked"] and not unlocked:
            shown = [item for item in post["items"] if isinstance(item, dict) and item.get("preview") is True]
            hidden = [item for item in post["items"] if item not in shown]
            post["locked_count"] = len(hidden)
            # Which of the hidden tiles are videos, so the lock can say so; no ids and no covers.
            post["locked_videos"] = [i for i, item in enumerate(hidden) if isinstance(item, dict) and "video" in item]
            post["items"] = shown
            del post["hidden_text"]
    if not wechat:
        view["contact"] = None
    if view["profile"].get("highlights_on") is False:
        view["profile"]["highlights"] = []
    view["peers"] = {**_peers(view.get("peers", PEERS_DEFAULT)), "items": list(peers)}
    view["subscribe"] = {**_subscribe(view.get("subscribe")), **subscribe}
    view["for_sale"] = for_sale
    view["payer_count"] = payer_count if view["offer"]["show_count"] else None
    # Free text set by the admin; "{n}" stands for the real number of paid, unrevoked orders.
    view["offer"]["count_text"] = view["offer"].get("count_text", "").replace("{n}", f"{payer_count:,}")
    return view


# ---- storage -------------------------------------------------------------

def saved(con, collection_id) -> str | None:
    """A page as it is kept. The same text is the same page, so it also says whether anything changed."""
    row = con.execute("SELECT content_json FROM pages WHERE collection_id=?", (collection_id,)).fetchone()
    return row and row["content_json"]


def opened(text, collection) -> dict:
    """What ``saved`` gave, ready to use."""
    if text is None:
        return seed(collection)
    content = json.loads(text)
    return {**content, "feed": {"edited_label": EDITED_LABEL, **content["feed"]}, "subscribe": _subscribe(content.get("subscribe")), "schedule": _schedule(content.get("schedule"))}   # pages saved before there were any


def load(con, collection) -> dict:
    return opened(saved(con, collection["id"]), collection)


def store(con, collection_id, content):
    con.execute("INSERT INTO pages(collection_id,content_json,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(collection_id) DO UPDATE SET content_json=excluded.content_json,updated_at=excluded.updated_at",
                (collection_id, json.dumps(content, ensure_ascii=False), now()))


def add_post(con, collection, text, pictures, publish_at, post_id=None, hidden=False) -> str:
    """One more free post on a page, from plain text and uploaded public pictures; its id, a new one unless given. The rest of the page stays as it is."""
    content = load(con, collection)
    if len(content["posts"]) >= MAX_POSTS:
        raise ValueError(f"她的主页已经有 {MAX_POSTS} 条动态，放不下了。请先在后台删除旧的。")
    if not pictures:
        raise ValueError("请至少选择一张图片。")
    post = {"id": post_id or "p-" + uuid.uuid4().hex[:12], "time": "", "text": _rich(escape(text.strip(), quote=False).replace("\n", "<br>"), RICH, "动态正文"), "locked": False, "hidden_text": "",
            "items": _post_items([{"media": media_id} for media_id in pictures], 1, False, {}, 0, media_kinds(con, collection["id"]), {}),
            "note": "", "pinned": False, "publish_at": publish_at, "waiting": publish_at > now(), "hidden": hidden, "edited_at": None}
    content["posts"] = sorted([post, *content["posts"]], key=lambda one: -(one.get("publish_at") or 0))
    store(con, collection["id"], content)
    return post["id"]


def price_cents(con, collection) -> int:
    return load(con, collection)["price_cents"]


def media_kinds(con, collection_id) -> dict:
    return {r["id"]: r["kind"] for r in con.execute("SELECT id,kind FROM page_media WHERE collection_id=?", (collection_id,))}


def payer_count(con, collection_id, mode) -> int:
    # Distinct people: someone who bought content and later WeChat, or subscribed as well, counts once. A subscription
    # counts on every page whose posts or WeChat it opens, and like a purchase it still counts when it is over.
    return con.execute("SELECT COUNT(*) FROM (SELECT COALESCE(up.user_id,o.user_id,o.session_id) FROM purchases p JOIN orders o ON o.id=p.order_id LEFT JOIN user_purchases up ON up.purchase_id=p.id "
                       "WHERE p.collection_id=? AND o.mode=? AND o.status='paid' AND p.revoked_at IS NULL "
                       "UNION SELECT s.user_id FROM subscriptions s WHERE (s.creator_id IS NULL OR s.creator_id=?) AND s.mode=? AND s.status='paid' AND s.revoked_at IS NULL "
                       "AND EXISTS (SELECT 1 FROM json_each(s.features_json) WHERE value IN ('posts','wechat')))",
                       (collection_id, mode, collection_id, mode)).fetchone()[0]


IMAGE_SIGNATURES = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"),
                    (b"GIF87a", "image/gif"), (b"GIF89a", "image/gif"))
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def sniff_image(data: bytes):
    """Trust the bytes, never the declared type. SVG and HTML are refused."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return next((mime for magic, mime in IMAGE_SIGNATURES if data.startswith(magic)), None)


def keep_picture(db, collection_id, kind, data) -> str:
    """Store an upload and answer its id. The one place uploads go through. Packing takes a moment: call it in a thread."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "图片不能超过 5 MB。")
    mime = sniff_image(data)
    if not mime:
        raise HTTPException(415, "只支持 JPG、PNG、WebP 或 GIF 图片。")
    data, mime = image_storage.compact(data, mime)
    media_id = uuid.uuid4().hex
    with db.transaction() as con:
        con.execute("INSERT INTO page_media(id,collection_id,kind,mime,data,created_at) VALUES(?,?,?,?,?,?)", (media_id, collection_id, kind, mime, data, now()))
    return media_id


def picture(con, media_id) -> tuple[bytes, str] | None:
    """A stored picture as browsers open it, and its type. The one place they are read, as `keep_picture` is for writing:
    who changes how they are kept changes these two."""
    row = con.execute("SELECT data,mime FROM page_media WHERE id=?", (media_id,)).fetchone()
    return image_storage.restore(row["data"], row["mime"]) if row else None


def move_picture(con, media_id, collection_id) -> str:
    """To another page. Its id stays, and so does every address of it."""
    con.execute("UPDATE page_media SET collection_id=? WHERE id=?", (collection_id, media_id))
    return media_id


def copy_picture(con, media_id, collection_id) -> str:
    """For another page, exactly as it is kept; the id of the copy."""
    copy = uuid.uuid4().hex
    con.execute("INSERT INTO page_media(id,collection_id,kind,mime,data,created_at) SELECT ?,?,kind,mime,data,created_at FROM page_media WHERE id=?", (copy, collection_id, media_id))
    return copy


# ---- committed starting page (content/pages/<collection id>.json) ----------
# Image slots hold {"file": "<collection id>/<name>.<ext>"} relative to content/pages/.
# It is imported once, when the collection has no saved page; later admin edits
# live in the database and are never overwritten by a redeploy.

MEDIA_SLOTS = ((("cover", "image"), "public"), (("profile", "avatar"), "public"),
               (("profile", "side_button", "icon"), "public"), (("profile", "side_button", "image"), "public"),
               (("support", "qr"), "public"), (("contact", "qr"), "private"))


def media_slots(content):
    """Every image slot in a page: the fixed ones, then each post's uploads (private when locked)."""
    yield from MEDIA_SLOTS
    posts = content.get("posts") if isinstance(content, dict) else None
    for i, post in enumerate(posts if isinstance(posts, list) else []):
        items = post.get("items") if isinstance(post, dict) else None
        for j, item in enumerate(items if isinstance(items, list) else []):
            if isinstance(item, dict):
                yield ("posts", i, "items", j, "media"), "private" if post.get("locked") is True else "public"
_EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}


def _get(node, path):
    for key in path:
        if isinstance(node, dict):
            node = node.get(key)
        elif isinstance(node, list) and isinstance(key, int) and key < len(node):
            node = node[key]
        else:
            return None
    return node


def _put(node, path, value):
    for key in path[:-1]:
        node = node[key] if isinstance(node, list) else node.setdefault(key, {})
    node[path[-1]] = value


def _seed_image(pages_root, relative):
    root = pages_root.resolve()
    path = (root / str(relative or "")).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"page image not found inside content/pages: {relative}")
    data = path.read_bytes()
    mime = sniff_image(data) if len(data) <= MAX_UPLOAD_BYTES else None
    if not mime:
        raise ValueError(f"page image must be JPG, PNG, WebP or GIF up to 5 MB: {relative}")
    return mime, data


def publish_due(db) -> int:
    """Bring out every waiting post whose time has come; how many. Safe to repeat, and late is no problem."""
    count = 0
    with db.transaction() as con:
        for row in con.execute("SELECT collection_id,content_json FROM pages").fetchall():
            content = json.loads(row["content_json"])
            due = [post for post in content["posts"] if post.get("waiting") and post["publish_at"] <= now()]
            if not due:
                continue
            for post in due:
                post["waiting"] = False
                audit(con, "post_published", f"{row['collection_id']} {post['id']}")
            store(con, row["collection_id"], content)
            count += len(due)
    return count


def until_next_look() -> int:
    """Seconds to the next full or half hour by the clock (Beijing's is a whole number of hours from UTC),
    so a post planned for 20:00 is out at 20:00 and not up to half an hour later."""
    return LOOK_EVERY - now() % LOOK_EVERY


def import_seed(db, collection, content_root) -> bool:
    pages_root = content_root / "pages"
    seed_file = pages_root / f"{collection['id']}.json"
    if not seed_file.is_file():
        return False
    with db.transaction() as con:
        if con.execute("SELECT 1 FROM pages WHERE collection_id=?", (collection["id"],)).fetchone():
            return False
        raw = json.loads(seed_file.read_text("utf-8"))
        kinds = {}
        for path, kind in list(media_slots(raw)):
            ref = _get(raw, path)
            if isinstance(ref, dict):
                mime, data = _seed_image(pages_root, ref.get("file"))
                media_id = uuid.uuid4().hex
                con.execute("INSERT INTO page_media(id,collection_id,kind,mime,data,created_at) VALUES(?,?,?,?,?,?)",
                            (media_id, collection["id"], kind, mime, data, now()))
                kinds[media_id] = kind
                _put(raw, path, media_id)
        store(con, collection["id"], validate(raw, collection, kinds))  # ValueError rolls everything back
    return True


def export_seed(con, collection, content_root):
    """Write the collection's current page (text + images) as its committed starting page.
    Videos are left out: they are too big for git and stay on the server."""
    cid = collection["id"]
    out = deepcopy(load(con, collection))
    for post in out["posts"]:
        post["items"] = [item for item in post["items"] if not (isinstance(item, dict) and "video" in item)]
    folder = content_root / "pages" / cid
    folder.mkdir(parents=True, exist_ok=True)
    for path, _kind in list(media_slots(out)):
        media_id = _get(out, path)
        if not media_id:
            continue
        data, mime = picture(con, media_id)
        name = "-".join(map(str, path)) + _EXTENSIONS[mime]
        (folder / name).write_bytes(data)
        _put(out, path, {"file": f"{cid}/{name}"})
    target = content_root / "pages" / f"{cid}.json"
    target.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return target
