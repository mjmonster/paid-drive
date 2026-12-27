"""「AI 分身」: how an uploader is introduced before a fan unlocks her (Value Object, checked and replaced whole).

Her card on the choosing page and her detail page read the same few words. The first version is a draft made from her
public bio; her page's tags are not used, because they were written for another purpose. Functions take an open connection.
"""
import json
import re
from typing import Annotated, Literal

from pydantic import Field

from . import companion_rules as rules
from .companion_look import Part, check_words, words

# This is an 18+ service: nothing may present her as younger, whatever a page says.
YOUNG = re.compile(r"未成年|小学|初中|高中|中学生|放学|校服|萝莉|少女|幼女|幼齿|(?<!\d)1[0-7]\s*岁")
PAYING = re.compile(r"收款|付款|付费|私信|微信")   # what her page says about buying is not about her
ON_CARD = 2   # tags shown on her card


class Said(Part):
    me: bool          # the fan's side; otherwise hers
    text: words(40)


class Intro(Part):
    media: str | None = Field(None, max_length=64)   # her own picture; none = her avatar
    y: int = Field(50, ge=0, le=100)                 # which part of it survives the crop
    line: words(20) = "什么都能聊，也爱听你说"
    tags: Annotated[list[words(10)], Field(min_length=1, max_length=5)] = ["好奇心强", "会讲冷笑话", "爱聊吃的"]
    bio: words(120) = "想聊天的时候，来找她的 AI 分身。吃的、天气、宠物、电影，想到什么说什么。"
    # Under her summary: a short sample of talking to her, or a text, a picture or nothing in its place. What is not shown is kept.
    show: Literal["chat", "text", "picture", "none"] = "chat"
    heading: words(20) = "和她聊天，大概是这样"
    chat: Annotated[list[Said], Field(min_length=1, max_length=6)] = [Said(me=True, text="我今天做饭了"), Said(me=False, text="真的假的，厨房还在吗"), Said(me=True, text="还在，就是有点糊")]
    note: words(200) = "想到什么说什么，不用准备开场白。"
    picture: str | None = Field(None, max_length=64)
    button: words(6) = "解锁"


def _allowed(text) -> bool:
    return not (YOUNG.search(text) or rules.SEXUAL.search(text) or rules.CONTACT.search(text) or rules.CLAIM.search(text))


def draft(page) -> dict:
    """What the admin starts from: her own bio, as many whole sentences as fit and are fit to use."""
    bio = ""
    for sentence in re.findall(r"[^。！？\n]+[。！？]?", rules.plain(page["profile"]["bio"])):
        if _allowed(sentence) and not PAYING.search(sentence) and not rules.has_paid(sentence, page) and len(bio + sentence.strip()) <= 120:
            bio += sentence.strip()
    return {**Intro().model_dump(), **({"bio": bio} if bio else {})}


def clean(intro: Intro, page, media_ids) -> dict:
    """What may be stored, or ValueError with a message for the admin."""
    if intro.show == "picture" and not intro.picture:
        raise ValueError("还没有上传要展示的图片。")
    if any(media and media not in media_ids for media in (intro.media, intro.picture)):
        raise ValueError("找不到这张图片，请重新上传。")
    if len(set(intro.tags)) != len(intro.tags):
        raise ValueError("标签重复了。")
    texts = [intro.line, *intro.tags, intro.bio, intro.heading, *(said.text for said in intro.chat), intro.note, intro.button]
    for text in texts:
        if YOUNG.search(text):
            raise ValueError(f"「{text[:12]}」会让人觉得她未成年，不能用在 18+ 的聊天里。")
        if rules.SEXUAL.search(text):
            raise ValueError(f"「{text[:12]}」不能用在这里。")
    check_words(texts, page)
    return intro.model_dump()


def load(con, creator_id, page) -> dict:
    row = con.execute("SELECT intro_json FROM personas WHERE creator_id=?", (creator_id,)).fetchone()
    saved = json.loads(row["intro_json"]) if row else {}
    talk = saved.pop("talk", None)   # until 2026-12-27: three texts, the fan speaking first
    if talk and "chat" not in saved:
        saved["chat"] = [{"me": n % 2 == 0, "text": text} for n, text in enumerate(talk)]
    return {**draft(page), **saved}


def store(con, creator_id, intro) -> bool:
    """False when she has no saved persona yet."""
    return con.execute("UPDATE personas SET intro_json=? WHERE creator_id=?", (json.dumps(intro, ensure_ascii=False), creator_id)).rowcount > 0
