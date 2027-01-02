"""Posts of the site itself, without an uploader (Repository). There is nobody to subscribe to, so every picture is free."""
import json
import uuid

from .access import now

NOBODY = ""      # the collection of a picture that belongs to no uploader
MOST = 50


def _post(row) -> dict:
    return {"id": row["id"], "text": row["text"], "pictures": json.loads(row["pictures_json"]), "publish_at": row["publish_at"],
            **{key: row[key] for key in ("source", "account", "rights")}}


def listing(con) -> list:
    return [_post(row) for row in con.execute("SELECT * FROM gallery_posts ORDER BY publish_at DESC,rowid DESC")]


def out(con) -> list:
    """Id and time of those whose time has come, newest first. Light: what is in them is read by ``some``."""
    return [dict(row) for row in con.execute("SELECT id,publish_at FROM gallery_posts WHERE publish_at<=? ORDER BY publish_at DESC,rowid DESC", (now(),))]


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


def add(con, text, pictures, publish_at, *, source=None, account=None, rights=None) -> str:
    """``source``, ``account``, ``rights``: of an imported article (app/imports.py), for the admin alone."""
    post_id = uuid.uuid4().hex[:16]
    con.execute("INSERT INTO gallery_posts(id,text,pictures_json,publish_at,source,account,rights) VALUES(?,?,?,?,?,?,?)",
                (post_id, text.strip(), _checked(con, pictures), publish_at or now(), source, account, rights))
    return post_id


def change(con, post_id, text, pictures, publish_at) -> bool:
    return con.execute("UPDATE gallery_posts SET text=?,pictures_json=?,publish_at=? WHERE id=?", (text.strip(), _checked(con, pictures), publish_at or now(), post_id)).rowcount > 0


def remove(con, post_id) -> bool:
    return con.execute("DELETE FROM gallery_posts WHERE id=?", (post_id,)).rowcount > 0
