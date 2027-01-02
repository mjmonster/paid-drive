"""Articles of WeChat accounts as free posts on the page of an uploader: the import key, and where each post came from.

An agent (.agents/skills/wechat-import) holds the key. It opens the few addresses of app/import_web.py and nothing in the
portal (least privilege), so a leaked key can add free posts but never reads orders or changes what is on a page.
"""
import hmac
import re
import secrets
from urllib.parse import parse_qs, urlsplit

from . import creators, gallery, page as pages
from .access import now, token_hash

# Who said the pictures may be used: they are the site owner's; the account agreed, also to taking its mark off; it agreed to reposting.
RIGHTS = ("own", "agreed", "repost")
FARTHEST = 31 * 86400


class Taken(Exception):
    """This article is a post already."""


def new_key(con) -> str:
    """Ends the key before it. Only its hash is kept, so it can be shown this once."""
    key = "pdi_" + secrets.token_urlsafe(32)
    con.execute("INSERT INTO social_settings(id,words_json,import_key,import_key_at,updated_at) VALUES(1,'{}',?,?,?) ON CONFLICT(id) DO UPDATE SET import_key=excluded.import_key,import_key_at=excluded.import_key_at",
                (token_hash(key), now(), now()))
    return key


def end_key(con):
    con.execute("UPDATE social_settings SET import_key=NULL,import_key_at=NULL WHERE id=1")


def key_made_at(con) -> int | None:
    row = con.execute("SELECT import_key_at FROM social_settings WHERE id=1").fetchone()
    return row["import_key_at"] if row else None


def opens(con, key: str) -> bool:
    row = con.execute("SELECT import_key FROM social_settings WHERE id=1").fetchone()
    return bool(row and row["import_key"]) and hmac.compare_digest(token_hash(key), row["import_key"])


def address(link: str) -> str:
    """One way to write an article's link, without what only says how it was shared. ValueError when it is no article."""
    parts = urlsplit(link.strip())
    if parts.scheme in ("http", "https") and parts.netloc == "mp.weixin.qq.com":
        if re.fullmatch(r"/s/[\w-]{8,64}", parts.path, re.ASCII):
            return "https://mp.weixin.qq.com" + parts.path
        asked = parse_qs(parts.query)
        if parts.path == "/s" and all(re.fullmatch(r"[\w=+/-]{1,64}", asked.get(name, [""])[0], re.ASCII) for name in ("__biz", "mid", "idx", "sn")):
            return "https://mp.weixin.qq.com/s?" + "&".join(f"{name}={asked[name][0]}" for name in ("__biz", "mid", "idx", "sn"))
    raise ValueError("这不是公众号文章的链接。")


def uploader(con, mode, slug) -> str:
    """The id of the public uploader at this address. ValueError when there is none, or nobody was named."""
    if not slug:
        raise ValueError("每条动态都要属于一位UP主，请指定是哪一位。")
    found = creators.at(con, mode, slug)
    if not found:
        raise ValueError("没有找到这位UP主，或者主页没有公开。")
    return found["id"]


def uploaders(con, mode, catalog) -> list:
    """Who a post can be for, and how many more posts each page holds."""
    return [{"slug": her["slug"], "name": her["name"], "room": max(0, pages.MAX_POSTS - len(pages.load(con, catalog.get(her["id"]))["posts"]))} for her in creators.public(con, mode)]


def on_pages(con) -> list:
    """Imported posts that are still on an uploader's page, newest first. Read from the page, so one deleted in the editor is gone here too."""
    return [dict(row) for row in con.execute(
        "SELECT i.source,i.account,i.rights,i.creator_id,json_extract(p.value,'$.text') text,json_extract(p.value,'$.publish_at') publish_at "
        "FROM imported_posts i JOIN pages g ON g.collection_id=i.creator_id JOIN json_each(g.content_json,'$.posts') p ON json_extract(p.value,'$.id')=i.post_id ORDER BY publish_at DESC")]


def add(con, *, source, account, rights, text, pictures, publish_at, collection) -> str:
    """``collection``: of the uploader whose post it becomes."""
    source = address(source)
    if rights not in RIGHTS:
        raise ValueError("请先确认有权使用这篇文章的图片。")
    if not now() < publish_at <= now() + FARTHEST:
        raise ValueError("发布时间要在以后的 31 天内。")
    if any(post["source"] == source for post in planned(con)):
        raise Taken
    post_id = pages.add_post(con, collection, text, pictures, publish_at)
    _came_from(con, collection["id"], post_id, source, account.strip(), rights)
    return post_id


def _came_from(con, creator_id, post_id, source, account, rights):
    con.execute("INSERT OR REPLACE INTO imported_posts(source,creator_id,post_id,account,rights) VALUES(?,?,?,?,?)", (source, creator_id, post_id, account, rights))


def assign(con, post_id, collection) -> bool:
    """Give a post without an uploader to one (gallery.assign). Where an imported one came from goes with it."""
    post = gallery.assign(con, post_id, collection)
    if post and post["source"]:
        _came_from(con, collection["id"], post_id, post["source"], post["account"], post["rights"])
    return post is not None


def planned(con) -> list:
    """What was imported, and when each comes out: enough to skip an article that is a post already."""
    return [{"source": post["source"], "publish_at": post["publish_at"]} for post in [*gallery.listing(con), *on_pages(con)] if post["source"]]
