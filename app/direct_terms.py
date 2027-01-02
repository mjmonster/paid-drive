"""The notice before someone's first message to a person, and the agreement behind it (Repository).

A template that says what the site really does today; no lawyer has confirmed it. What someone agrees to is kept word for
word under a fingerprint of the words, so changing any of them, in the portal or here, asks everyone again by itself.
"""
import hashlib
import json
import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .access import now

AGREEMENT = """一、谁在回复
回复你的是人，不是 AI：UP主本人，或协助她管理主页的工作人员。回复可能要等一会儿，不保证每条都回。

二、谁可以使用
仅限年满 18 周岁的用户。未满 18 周岁请不要使用。发现后会关闭聊天。

三、谁能看到你们的聊天
管理这个主页的人能看到，包括以后接手的人。有人举报，或涉及安全、未成年人时，本站客服会查看相关的消息。其他人看不到。法律另有规定的除外。

四、请不要这样使用
不要发送违法和不良信息，包括色情、赌博、毒品、暴力、诈骗、侵害他人权益的内容。不要骚扰对方。不要发送联系方式、链接、身份证号、银行卡号、密码、住址。系统会自动检查消息，不合适的发不出去。

五、我们保存什么，保存多久
你和对方写的消息、时间和由哪个账号发送，以及你同意这份协议的时间。消息没有通过自动检查时，不保存内容，只记录原因、次数和时间，30 天后删除。一个对话的最后一条消息过去 {天数} 天后，整个对话会自动删除。有举报还没处理完的，处理完再删除。备份里的旧内容会再保留一段时间。

六、举报
点消息旁边的「…」可以举报。客服核实后，可能删除消息，或禁止发言。

七、需要帮助时
如果你正处在危险中，请立即拨打 120 或 110，心理援助热线是 12356。其他问题，请联系客服。"""


def _words(longest):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=longest)]


class DirectTerms(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: _words(40) = "聊天仅限年满 18 周岁的用户使用"
    text: _words(400) = "回复你的是人：UP主本人，或协助她的工作人员。管理这个主页的人能看到你们的聊天；有人举报或涉及安全时，客服也会查看。\n请不要发送联系方式、证件、住址等个人信息。"
    enter: _words(20) = "同意协议且年满 18 周岁"     # pressing it is the consent, so it has to say so
    leave: _words(20) = "我未满 18 周岁，返回"
    link: _words(20) = "聊天协议和隐私说明"
    agreement: _words(10000) = AGREEMENT
    keep_days: int = Field(default=365, strict=True, ge=180, le=3650)   # after the last message of a conversation


_LABELS = {"title": ("标题", 0, "必须写明 18 岁"), "text": ("说明", 4, "必须写明谁回复、谁能看到"), "enter": ("同意按钮", 0, "必须写明「同意」和 18 岁，点它就是同意"), "leave": ("返回按钮", 0, "必须写明 18 岁"),
           "link": ("协议的链接名字", 0, ""), "agreement": ("协议和隐私说明", 16, "{天数} 会换成下面的保存天数，必须保留")}
FIELDS = [{"name": name, "label": label, "rows": rows, "help": help, "longest": next(m.max_length for m in DirectTerms.model_fields[name].metadata if getattr(m, "max_length", None))}
          for name, (label, rows, help) in _LABELS.items()]


def load(con) -> DirectTerms:
    row = con.execute("SELECT content_json FROM direct_terms WHERE id=1").fetchone()
    return DirectTerms(**json.loads(row["content_json"])) if row else DirectTerms()


def store(con, terms: DirectTerms):
    """ValueError when it no longer says what someone agrees to."""
    if not all("18" in words for words in (terms.title, terms.enter, terms.leave)):
        raise ValueError("标题和两个按钮都要写明 18 岁。")
    if "同意" not in terms.enter:
        raise ValueError("同意按钮必须写明「同意」，因为点它就是同意协议。")
    if "回复" not in terms.text or not re.search("看到|查看", terms.text):
        raise ValueError("说明里必须写明谁回复、谁能看到聊天。")
    if "{天数}" not in terms.agreement:
        raise ValueError("协议里必须保留 {天数}，写明消息保存多久。")
    con.execute("INSERT INTO direct_terms(id,content_json,updated_at) VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET content_json=excluded.content_json,updated_at=excluded.updated_at", (terms.model_dump_json(), now()))


def _content(terms) -> str:
    return json.dumps(terms.model_dump(), ensure_ascii=False, sort_keys=True)


def fingerprint(terms) -> str:
    return hashlib.sha256(_content(terms).encode()).hexdigest()[:32]


def shown(terms) -> dict:
    """What someone reads before the first message, with the real number of days."""
    return {"id": fingerprint(terms), **terms.model_dump(exclude={"keep_days"}), "agreement": terms.agreement.replace("{天数}", str(terms.keep_days))}


def keep(con, terms):
    """These words, readable later: someone agreed to them."""
    con.execute("INSERT OR IGNORE INTO direct_agreements(id,content_json,created_at) VALUES(?,?,?)", (fingerprint(terms), _content(terms), now()))
