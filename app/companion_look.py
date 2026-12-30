"""「AI 分身」: how her chat looks and what its page says (Value Object: a look is checked whole and replaced whole).

Set per uploader by the admin. Three parts: the chat's background, the words around the chat, and the small box
on her profile page. Sizes and places are pixels on a page 390 wide, as in the design; the page scales them.
Functions take an open connection, like app/page.py.
"""
import json
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from . import companion_rules as rules

PAGE_WIDTH, PLACEABLE = 390, 780   # how far across and down the small box may be put
# name: (label, from, to). A dimming layer lies over them, so white words stay readable.
GRADIENTS = {"night": ("夜蓝", "#1b1d26", "#3a4260"), "dusk": ("暮粉", "#7a4358", "#d98f86"), "mist": ("晨雾", "#5c6b78", "#a9b6bd"),
             "peach": ("蜜桃", "#a8553a", "#f0b294"), "pine": ("松林", "#24382f", "#5f7d68"), "tea": ("奶茶", "#6b5648", "#c2a78f")}
FREE = "{免费条数}"   # replaced by the number of free messages before unlocking, where the admin allows any
# Usual texts that are not used any more: free replies, and no refunds. Saved as they stood, they are read as today's.
RETIRED = {f"先免费聊 {FREE} 条，之后可以购买回复。": "聊天需要先解锁。付款遇到问题，可以联系客服。", "聊天需要先解锁。解锁费和回复套餐付款后不退款。": "聊天需要先解锁。付款遇到问题，可以联系客服。", f"先免费聊 {FREE} 条": "和她的 AI 分身聊聊天",
           "免费体验已经用完。想继续聊的话，可以购买回复：": "回复用完了。想继续和她聊，可以买回复：", "单独收费，可试聊": "单独收费，和微信分开",
           "开始之前": "AI 聊天说明"}   # a page of its own until 2026-12-30, now behind a link in the 18+ notice

NAME = "{名字}"            # replaced by her name

Source = Literal["cover", "upload", "gradient"]
Gradient = Literal[tuple(GRADIENTS)]


def words(longest):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=longest)]


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Background(Part):
    source: Source = "cover"
    media: str | None = Field(None, max_length=64)
    gradient: Gradient = "night"
    x: int = Field(17, ge=0, le=100)      # the part of the picture that survives the crop
    y: int = Field(50, ge=0, le=100)
    blur: int = Field(0, ge=0, le=20)
    dim: int = Field(18, ge=0, le=70)
    bubbles: Literal["light", "dark"] = "light"


class Texts(Part):
    title: words(20) = "AI 聊天说明"
    lines: Annotated[list[words(200)], Field(min_length=5, max_length=5)] = [
        "和你聊天的是 AI，不是她本人，她看不到你们的聊天。",
        "她的回复由 AI 生成，仅供娱乐，可能不准确，不能代替医生、律师等专业意见。",
        "请文明聊天，遵守法律法规。不要聊色情、赌博、毒品、暴力、诈骗等违法内容，违规会停止服务。",
        "聊天需要先解锁。付款遇到问题，可以联系客服。",
        "聊天会保存，并发给 AI 模型服务商处理。你可以随时复制或清空。"]
    placeholder: words(20) = "说点什么…"
    about: words(500) = f"她是 AI，不是{NAME}本人。\n回复由人工智能生成，可能不准确。\n她会记得你说过的一些事，你可以随时在菜单里查看或删除。"
    ended: words(80) = "回复用完了。想继续和她聊，可以买回复："


class Box(Part):
    on: bool = False
    x: int = Field(202, ge=0, le=PAGE_WIDTH)
    y: int = Field(102, ge=0, le=PLACEABLE)
    w: int = Field(170, ge=124, le=280)
    h: int = Field(62, ge=52, le=160)
    title: words(30) = "AI 分身来了"
    text: words(80) = "和她的 AI 分身聊聊天"
    paid_text: words(80) = "单独收费，和微信分开"
    is_new: bool = True
    follow: bool = False                  # stays on the screen while the page scrolls
    source: Source = "cover"
    media: str | None = Field(None, max_length=64)
    gradient: Gradient = "night"


class Look(Part):
    background: Background = Background()
    texts: Texts = Texts()
    box: Box = Box()


def check_words(texts, page):
    """These are read as hers, so what she may not say in the chat may not stand here either. (Naming forbidden
    subjects is the point of the third line, so the sexual-words rule does not apply.)"""
    for text in texts:
        if rules.CONTACT.search(text) or rules.has_paid(text, page):
            raise ValueError(f"「{text[:12]}…」里有联系方式或付费内容，请删掉。")
        if rules.CLAIM.search(text) or rules.PRESSURE.search(text):
            raise ValueError(f"「{text[:12]}…」像是在冒充本人，或者让人内疚，请修改。")


def clean(look: Look, page, media_ids) -> dict:
    """What may be stored, or ValueError with a message for the admin."""
    for part, name in ((look.background, "聊天背景"), (look.box, "小方框")):
        if part.source == "upload" and part.media not in media_ids:
            raise ValueError(f"「{name}」还没有上传图片。")
    box, texts = look.box, look.texts
    if box.x + box.w > PAGE_WIDTH or box.y + box.h > PLACEABLE:
        raise ValueError("小方框超出了页面，请移回来。")
    if not re.search(r"AI|人工智能", texts.lines[0], re.I):
        raise ValueError("第一条必须写明对方是 AI。")
    if not re.search(r"违法|法律|法规", texts.lines[2]):
        raise ValueError("第三条必须提醒遵守法律。")
    if not re.search(r"AI|人工智能", texts.about, re.I):
        raise ValueError("「关于 AI 分身」必须写明她是 AI。")
    check_words([texts.title, texts.about, *texts.lines, texts.placeholder, texts.ended, box.title, box.text, box.paid_text], page)
    return look.model_dump()


def load(con, creator_id) -> dict:
    """As saved; anything added since then, or never set, has its usual value."""
    row = con.execute("SELECT look_json FROM personas WHERE creator_id=?", (creator_id,)).fetchone()
    saved = json.loads(row["look_json"]) if row else {}
    look = {part: {name: saved.get(part, {}).get(name, value) for name, value in usual.items()} for part, usual in Look().model_dump().items()}
    today = lambda text: RETIRED.get(text, text)
    look["texts"].update(title=today(look["texts"]["title"]), ended=today(look["texts"]["ended"]), lines=[today(line) for line in look["texts"]["lines"]])
    look["box"].update(text=today(look["box"]["text"]), paid_text=today(look["box"]["paid_text"]))
    return look


def store(con, creator_id, look) -> bool:
    """False when she has no saved persona yet."""
    return con.execute("UPDATE personas SET look_json=? WHERE creator_id=?", (json.dumps(look, ensure_ascii=False), creator_id)).rowcount > 0


def gradients() -> dict:
    return {name: {"label": label, "from": start, "to": end} for name, (label, start, end) in GRADIENTS.items()}
