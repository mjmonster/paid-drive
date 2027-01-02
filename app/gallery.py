"""Posts without an uploader, and pictures the portal publishes for one (Repository). Every picture of both is free.

New posts always belong to an uploader and are kept in her page (app/page.py). Those without one are from before that: they
can be changed, hidden, deleted, or given to her."""
import json
import uuid

from . import page as pages
from .access import now

NOBODY = ""      # the collection of a picture that belongs to no uploader
MOST = 50


def _post(row) -> dict:
    return {"id": row["id"], "text": row["text"], "pictures": json.loads(row["pictures_json"]), "publish_at": row["publish_at"], "hidden": bool(row["hidden"]),
            **{key: row[key] for key in ("source", "account", "rights")}}


def listing(con) -> list:
    return [_post(row) for row in con.execute("SELECT * FROM gallery_posts ORDER BY publish_at DESC,rowid DESC")]


def out(con) -> list:
    """Id and time of those whose time has come and that are not hidden, newest first. Light: what is in them is read by ``some``."""
    return [dict(row) for row in con.execute("SELECT id,publish_at FROM gallery_posts WHERE publish_at<=? AND NOT hidden ORDER BY publish_at DESC,rowid DESC", (now(),))]


def some(con, post_ids) -> dict:
    """{id: post} of these, whole."""
    marks = ",".join("?" * len(post_ids))
    return {row["id"]: _post(row) for row in con.execute(f"SELECT * FROM gallery_posts WHERE id IN ({marks})", tuple(post_ids))}


def _checked(con, pictures) -> str:
    """ValueError unless each is a free picture uploaded for these posts."""
    if not 0 < len(pictures) <= MOST or len(set(pictures)) != len(pictures):
        raise ValueError(f"请选择 1 到 {MOST} 张不同的图片。")
    for media_id in pictures:
        if not con.execute("SELECT 1 FROM page_media WHERE id=? AND collection_id=? AND kind='public'", (media_id, NOBODY)).fetchone():
            raise ValueError("有一张图片不存在，请重新上传。")
    return json.dumps(pictures)


def publish(con, collection, text, pictures, publish_at) -> str:
    """A new free post on her page, with pictures that were uploaded here; its id. ``publish_at`` None: now."""
    _checked(con, pictures)
    if publish_at and publish_at > now() and publish_at % pages.LOOK_EVERY:
        raise ValueError("请选整点或半点，例如 20:00 或 20:30。")
    return pages.add_post(con, collection, text, [_hand_over(con, media_id, collection["id"]) for media_id in pictures], publish_at or now())


def change(con, post_id, text, pictures, publish_at) -> bool:
    return con.execute("UPDATE gallery_posts SET text=?,pictures_json=?,publish_at=? WHERE id=?", (text.strip(), _checked(con, pictures), publish_at or now(), post_id)).rowcount > 0


def hide(con, post_id, on) -> bool:
    return con.execute("UPDATE gallery_posts SET hidden=? WHERE id=?", (on, post_id)).rowcount > 0


def assign(con, post_id, collection) -> dict | None:
    """Give a post to an uploader: from now on it is a free post of her page (app/page.py), with the same id, words, time and
    pictures. What it was, or None when it is not here. ValueError when her page cannot take it."""
    post = some(con, [post_id]).get(post_id)
    if not post:
        return None
    remove(con, post_id)
    pictures = [_hand_over(con, media_id, collection["id"]) for media_id in post["pictures"]]
    pages.add_post(con, collection, post["text"], pictures, post["publish_at"], post_id, post["hidden"])
    return post


def _hand_over(con, media_id, collection_id) -> str:
    """A picture belongs to the page it is on. One that another post here shows too stays, and she gets a copy."""
    shared = con.execute("SELECT 1 FROM gallery_posts,json_each(pictures_json) WHERE value=?", (media_id,)).fetchone()
    return pages.copy_picture(con, media_id, collection_id) if shared else pages.move_picture(con, media_id, collection_id)


def remove(con, post_id) -> bool:
    return con.execute("DELETE FROM gallery_posts WHERE id=?", (post_id,)).rowcount > 0
