"""Articles of WeChat accounts as posts without an uploader: the import key, and where each post came from.

An agent (.agents/skills/wechat-import) holds the key. It opens the three addresses of app/import_web.py and nothing in the
portal (least privilege), so a leaked key can add free posts but never reads orders or changes a page.
"""
import hmac
import re
import secrets
from urllib.parse import parse_qs, urlsplit

from . import gallery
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


def add(con, *, source, account, rights, text, pictures, publish_at) -> str:
    source = address(source)
    if rights not in RIGHTS:
        raise ValueError("请先确认有权使用这篇文章的图片。")
    if not now() < publish_at <= now() + FARTHEST:
        raise ValueError("发布时间要在以后的 31 天内。")
    if con.execute("SELECT 1 FROM gallery_posts WHERE source=?", (source,)).fetchone():
        raise Taken
    return gallery.add(con, text, pictures, publish_at, source=source, account=account.strip(), rights=rights)


def planned(con) -> list:
    """What was imported, and when each comes out: enough to skip an article and to keep posts apart."""
    return [{"source": post["source"], "publish_at": post["publish_at"]} for post in gallery.listing(con) if post["source"]]
