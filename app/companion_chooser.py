"""「AI 分身」: the page where a fan chooses whom to talk to. One for the whole site; each card comes from her own settings."""
import json

from pydantic import Field

from . import companion, companion_chat, companion_intro as intros, companion_ready as ready, creators, page as pages
from .access import now
from .companion_look import Part, words


class Chooser(Part):
    on: bool = True                       # off: her page leads straight to her introduction
    title: words(12) = "选一位来聊"
    text: words(80) = "解锁一位，就能开始和她聊天。先看看，再决定。"
    order: list[str] = Field([], max_length=1000)     # uploader ids; anyone not named follows, as on 「UP主」
    hidden: list[str] = Field([], max_length=1000)


def load(con) -> dict:
    row = con.execute("SELECT content_json FROM companion_chooser WHERE id=1").fetchone()
    return {**Chooser().model_dump(), **(json.loads(row["content_json"]) if row else {})}


def store(con, chooser: Chooser):
    con.execute("INSERT INTO companion_chooser(id,content_json,updated_at) VALUES(1,?,?) "
                "ON CONFLICT(id) DO UPDATE SET content_json=excluded.content_json,updated_at=excluded.updated_at",
                (json.dumps(chooser.model_dump(), ensure_ascii=False), now()))


def roster(con, mode, model_name, catalog) -> list:
    """Every uploader in the order of the page, and for the admin why someone cannot be on it."""
    chooser = load(con)
    place = {creator_id: i for i, creator_id in enumerate(chooser["order"])}
    rows = []
    for c in creators.listing(con, mode):
        missing, tuning = ready.missing(con, c["id"], model_name), companion.tuning(con, c["id"])
        intro = intros.load(con, c["id"], pages.load(con, catalog.get(c["id"])))
        rows.append({"id": c["id"], "slug": c["slug"], "name": c["name"], "avatar": c["avatar"], "ready": not missing and companion.stage(con, c["id"]) != "off",
                     "open": c["public"] and not missing and companion.stage(con, c["id"]) != "off", "missing": missing or ("" if c["public"] else "公开主页"), "shown": c["id"] not in chooser["hidden"],
                     "unlock_cents": tuning["unlock_cents"], "unlock_replies": tuning["unlock_replies"],
                     "trial_rounds": tuning["trial_rounds"], "intro": intro,
                     "card": {"picture": intro["media"] or c["avatar"], "y": intro["y"], "line": intro["line"], "tags": intro["tags"][:intros.ON_CARD]}})
    return sorted(rows, key=lambda r: place.get(r["id"], len(place)))


def cards(con, roster, came_from, fan_of, for_fans, pass_of, subscribe) -> list:
    """Whom this visitor can choose. The uploader whose page they came from is always there, and first."""
    result = []
    for row in roster:
        first = row["id"] == came_from
        open_ = row["live"] if for_fans else row["ready"] if first else row["open"]   # her own page can be tried before it is public
        if not open_ or not (first or row["shown"]):
            continue
        tuning, fan, held = companion.tuning(con, row["id"]), fan_of(row["id"]), pass_of(row["id"])
        result.append({"slug": row["slug"], "name": row["name"], **row["card"], "unlock": companion.unlocking(tuning), "subscribe": subscribe(row["id"]), "unlocked": held.subscribed or bool(fan and fan["unlocked"]),
                       "left": companion_chat.left(fan, tuning, held) if fan else tuning["trial_rounds"] + held.left, "first": first})
    return sorted(result, key=lambda card: not card.pop("first"))
