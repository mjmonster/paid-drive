"""Creators: everyone with a page (/c/<slug>), managed in the admin portal's 「UP主」 tab.

A creator is a collection plus a status (State pattern):
  draft    being set up: shown in demo mode only, never for sale
  active   public, listed in every page's creator row, for sale
  removed  hidden and not for sale; earlier buyers keep their access
Names and avatars are read from each creator's own page, so the row has no copies to
keep in step. Functions take an open connection, like app/page.py.
"""
import json
import re
import uuid

from . import page as pages
from .access import now

SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}")  # same shape as catalog.SAFE_ID
STATUSES = ("draft", "active", "removed")
UNFINISHED = "占位符"  # the marker the editor highlights in text still to be replaced


# ---- rules ---------------------------------------------------------------

def visible(status: str, mode: str) -> bool:
    """May someone who has not bought anything open this creator's page?"""
    return status == "active" or (status == "draft" and mode == "demo")


def for_sale(collection, content) -> bool:
    return collection["status"] == "active" and content["price_cents"] is not None


def missing(content) -> list:
    """What must still be filled in before the page can be sold."""
    contact, gaps = content["contact"], []
    if content["price_cents"] is None:
        gaps.append("价格")
    if not content["profile"]["name"]:
        gaps.append("名字")
    if not (contact.get("wechat_id") or contact.get("qr")):
        gaps.append("联系方式（微信号或二维码）")
    if UNFINISHED in json.dumps(content, ensure_ascii=False):
        gaps.append(f"标着「{UNFINISHED}」的文字")
    return gaps


# ---- reads ---------------------------------------------------------------

_LISTING = ("SELECT c.id,c.slug,c.status,c.chat_on,v.manifest_json,"
            "json_extract(p.content_json,'$.profile.name') page_name,"
            "json_extract(p.content_json,'$.profile.avatar') avatar "
            "FROM creators c JOIN collection_versions v ON v.collection_id=c.id AND v.version=c.version "
            "LEFT JOIN pages p ON p.collection_id=c.id ORDER BY c.position,c.id")


def _name(row) -> str:
    manifest = json.loads(row["manifest_json"])
    return row["page_name"] or manifest.get("creator") or manifest["title"]


def row(con, mode, exclude_id) -> list:
    """The shared creator row as shown on ``exclude_id``'s page."""
    return [{"name": _name(r), "slug": r["slug"], "avatar": r["avatar"]} for r in con.execute(_LISTING)
            if r["id"] != exclude_id and visible(r["status"], mode)]


def public(con, mode) -> list:
    """Everyone a visitor may see, in the admin's order."""
    return [{"id": r["id"], "name": _name(r), "slug": r["slug"], "avatar": r["avatar"]} for r in con.execute(_LISTING) if visible(r["status"], mode)]


def at(con, mode, slug) -> dict | None:
    """Who a visitor finds at this address, a former one included: links that were shared keep working."""
    found = con.execute("SELECT creator_id FROM creator_slugs WHERE slug=?", (slug,)).fetchone()
    return next((c for c in public(con, mode) if found and c["id"] == found["creator_id"]), None)


def names(con) -> list:
    """Everyone's id, name, link and face, also those not public. Light: no page is loaded."""
    return [{"id": r["id"], "name": _name(r), "slug": r["slug"], "avatar": r["avatar"]} for r in con.execute(_LISTING)]


def listing(con, mode) -> list:
    """Every creator, for the admin."""
    result = []
    for r in con.execute(_LISTING).fetchall():
        manifest = json.loads(r["manifest_json"])
        content = pages.load(con, manifest)
        result.append({"id": r["id"], "slug": r["slug"], "status": r["status"], "title": manifest["title"], "name": _name(r), "avatar": r["avatar"],
                       "price_cents": content["price_cents"], "missing": missing(content), "public": visible(r["status"], mode), "chat_on": bool(r["chat_on"])})
    return result


def status(con, creator_id) -> str | None:
    found = con.execute("SELECT status FROM creators WHERE id=?", (creator_id,)).fetchone()
    return found["status"] if found else None


def chat_on(con, creator_id) -> bool:
    """Whether she has chat at all. The AI chat and the chat with a person each have a switch of their own below this one,
    and ask here first; every button, plan and list that leads to a chat asks them."""
    found = con.execute("SELECT chat_on FROM creators WHERE id=?", (creator_id,)).fetchone()
    return bool(found and found["chat_on"])


# ---- changes (ValueError carries the message for the admin) ----------------

def _claim_slug(con, creator_id, slug):
    if not SLUG.fullmatch(slug):
        raise ValueError("主页链接只能用小写英文字母、数字、- 和 _，例如 xiaoxia。")
    con.execute("INSERT OR IGNORE INTO creator_slugs(slug,creator_id) VALUES(?,?)", (slug, creator_id))
    if con.execute("SELECT creator_id FROM creator_slugs WHERE slug=?", (slug,)).fetchone()[0] != creator_id:
        raise ValueError(f"主页链接 /c/{slug} 已被使用（包括别人用过的旧链接），请换一个。")


def _insert(con, collection, status, source):
    position = con.execute("SELECT COALESCE(MAX(position),0)+1 FROM creators").fetchone()[0]
    con.execute("INSERT INTO creators(id,version,slug,status,position,source,created_at) VALUES(?,?,?,?,?,?,?)",
                (collection["id"], collection["version"], collection["slug"], status, position, source, now()))
    _claim_slug(con, collection["id"], collection["slug"])


def create(con, name, slug) -> str:
    """A new draft with an empty page: its pictures are uploaded in the editor, not read from files."""
    name = pages._plain(name, pages.SHORT, "名字")
    if not name:
        raise ValueError("请填写名字。")
    slug = str(slug or "").strip().lower()
    if con.execute("SELECT 1 FROM creator_slugs WHERE slug=?", (slug,)).fetchone():
        raise ValueError(f"主页链接 /c/{slug} 已被使用（包括别人用过的旧链接），请换一个。")
    collection = {"id": "c-" + uuid.uuid4().hex[:12], "slug": slug, "version": "v1", "title": name, "creator": name,
                  "subtitle": "", "description": "", "currency": "CNY", "price_cents": None, "preview_count": 0, "items": []}
    con.execute("INSERT INTO collection_versions(collection_id,version,manifest_json,content_hash) VALUES(?,?,?,?)",
                (collection["id"], collection["version"], json.dumps(collection), "admin"))
    _insert(con, collection, "draft", "admin")
    return collection["id"]


def change_slug(con, creator_id, slug):
    slug = str(slug or "").strip().lower()
    _claim_slug(con, creator_id, slug)
    con.execute("UPDATE creators SET slug=? WHERE id=?", (slug, creator_id))


def change_status(con, collection, status):
    if status not in STATUSES:
        raise ValueError("状态不正确。")
    if status == "active" and collection["status"] != "active":
        gaps = missing(pages.load(con, collection))
        if gaps:
            raise ValueError("启用前请先填好：" + "、".join(gaps) + "。")
    con.execute("UPDATE creators SET status=? WHERE id=?", (status, collection["id"]))


def switch_chat(con, creator_id, on):
    """Changes nothing else: what she had set up, and what was said and paid, is there again when it is switched on."""
    con.execute("UPDATE creators SET chat_on=? WHERE id=?", (on, creator_id))


def reorder(con, ids) -> bool:
    """False when ``ids`` is not exactly today's list (someone else changed it meanwhile)."""
    if sorted(ids) != sorted(r["id"] for r in con.execute("SELECT id FROM creators")):
        return False
    con.executemany("UPDATE creators SET position=? WHERE id=?", [(i, cid) for i, cid in enumerate(ids, 1)])
    return True


# ---- collections.json ------------------------------------------------------

def sync_file_entry(con, collection):
    """First sight: add it (a price makes it active). Later the admin's slug, status and order win."""
    found = con.execute("SELECT source FROM creators WHERE id=?", (collection["id"],)).fetchone()
    status = "draft" if collection["price_cents"] is None else "active"
    if not found:
        _insert(con, collection, status, "file")
        return
    _claim_slug(con, collection["id"], collection["slug"])
    con.execute("UPDATE creators SET version=? WHERE id=?", (collection["version"], collection["id"]))
    if found["source"] == "admin":   # it was taken out of the file and is back
        con.execute("UPDATE creators SET source='file',status=? WHERE id=?", (status, collection["id"]))


def detach_missing(con, ids):
    """Taken out of collections.json: hidden once; from then on only the admin decides."""
    for r in con.execute("SELECT id FROM creators WHERE source='file'").fetchall():
        if r["id"] not in ids:
            con.execute("UPDATE creators SET source='admin',status='removed' WHERE id=?", (r["id"],))
