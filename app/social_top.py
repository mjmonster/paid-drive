"""动态: the uploaders whose latest posts come before everyone else's (Repository). The admin chooses them in 「新版」."""
import json

from . import creators
from .access import now

MOST_UPLOADERS, MOST_POSTS, USUAL_POSTS = 10, 10, 3
NONE = {"creators": [], "posts": USUAL_POSTS}


def chosen(con, mode) -> dict:
    """{creators: [id], posts: how many of each}. Who is not public now is left out, and back on top when public again."""
    row = con.execute("SELECT top_json FROM social_settings WHERE id=1").fetchone()
    saved = {**NONE, **json.loads(row["top_json"])} if row else NONE
    public = {c["id"] for c in creators.public(con, mode)}
    return {**saved, "creators": [creator_id for creator_id in saved["creators"] if creator_id in public]}


def choose(con, mode, creator_ids, posts):
    if len(creator_ids) > MOST_UPLOADERS:
        raise ValueError(f"最多选 {MOST_UPLOADERS} 位UP主。")
    if not 1 <= posts <= MOST_POSTS:
        raise ValueError(f"每位放 1 到 {MOST_POSTS} 条。")
    if len(set(creator_ids)) != len(creator_ids) or not set(creator_ids) <= {c["id"] for c in creators.public(con, mode)}:
        raise ValueError("有一位UP主现在不公开，请刷新页面再选。")
    con.execute("INSERT INTO social_settings(id,top_json,updated_at) VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET top_json=excluded.top_json,updated_at=excluded.updated_at",
                (json.dumps({"creators": creator_ids, "posts": posts}), now()))
