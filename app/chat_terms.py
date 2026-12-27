"""What everyone meets before the AI chat: the 18+ notice, the service agreement and the privacy policy.

One set for every uploader, because the site offers the chat, not she. The 18+ notice belongs to the chat; the website
itself has none. It asks and checks nothing: whether that is enough is an open question in docs/AI_COMPANION.md.
The usual texts are templates that say what the site really does today. If that changes, they must too. A lawyer has
not confirmed them.
"""
import json
import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from .access import now

PAYING = """每位UP主的 AI 分身需要分别解锁。解锁费一次付清，解锁后一直有效，并包含付款页面写明的回复条数。回复用完后可以购买回复套餐。解锁费和套餐都不会自动续费，只用于对应UP主的 AI 聊天，不包含微信和付费动态。付款后不退款。"""
# Before the unlock fee. Not true any more, so an agreement that still says it has to be confirmed again.
OLD_PAYING = "每位用户有一定条数的免费回复，用完后可以购买回复套餐。套餐一次付清，不会自动续费，只用于对应UP主的 AI 聊天，不包含微信和付费动态。付款后不退款。"

AGREEMENT = f"""一、这是什么
AI 分身是由人工智能扮演的聊天角色，不是UP主本人，本人看不到你们的聊天。

二、谁可以使用
仅限年满 18 周岁的用户。未满 18 周岁请不要使用。

三、AI 说的话
回复由 AI 生成，仅供娱乐，可能不准确，不能代替医生、律师、理财等专业意见。请不要只凭 AI 的回复做重要决定。

四、请不要这样使用
不要利用聊天制作、索取或传播违法和不良信息，包括色情、赌博、毒品、暴力、诈骗、危害国家安全、侵害他人权益的内容。本站不发布违法内容，发现后会停止服务，并依法处理。

五、付费
{PAYING}

六、保存好订单号
本站没有账号。换手机或清除浏览器后，需要凭订单号或你留下的邮箱联系客服。

七、服务变化
AI 分身可能调整、暂停或停止，我们会在页面上说明。

八、投诉和帮助
发现不当内容、付款问题或其他意见，请通过页面上的「联系客服」告诉我们。如果你正处在危险中，请立即拨打 120 或 110，心理援助热线是 12356。"""

PRIVACY = """一、我们保存什么
你和 AI 分身的聊天内容，AI 从聊天里记下的事（例如爱好、宠物），你的评分，使用次数，以及购买记录。如果你留下邮箱，也会保存邮箱。

二、用来做什么
让聊天能接着上次继续、统计有多少人使用、处理付款，以及在你联系客服时找到订单。邮箱只用来帮你找回订单。

三、谁会看到
聊天内容会发给 AI 模型服务商，由它生成回复。付款由支付平台处理。除此之外，我们不会把聊天内容提供给别人，法律另有规定的除外。UP主本人看不到你们的聊天。

四、请不要在聊天里说
身份证号、银行卡号、密码、住址等敏感信息。

五、你可以做什么
在聊天菜单里，随时可以复制或清空聊天，查看和删除 AI 记得的事。需要删除其他信息，请联系客服。

六、保存多久
保存到你删除为止。清空后，备份里的旧内容会再保留一段时间。

七、未成年人
AI 分身不向未满 18 周岁的人提供。发现后会停止服务。"""


def _words(longest):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=longest)]


class ChatTerms(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: _words(60) = "AI 聊天仅限年满 18 周岁的用户使用"
    text: _words(300) = "聊天服务需要年满 18 周岁。\n本站不发布违法内容和违法信息，聊天时也请遵守法律法规。"
    enter: _words(20) = "我已满 18 周岁，进入聊天"
    leave: _words(20) = "我未满 18 周岁，返回"
    farewell: _words(100) = "AI 聊天只对成年人开放。你可以继续浏览主页。"
    agreement: _words(10000) = AGREEMENT
    privacy: _words(10000) = PRIVACY


def load(con) -> dict:
    row = con.execute("SELECT content_json FROM chat_terms WHERE id=1").fetchone()
    terms = {**ChatTerms().model_dump(), **(json.loads(row["content_json"]) if row else {})}
    return {**terms, "agreement": terms["agreement"].replace(OLD_PAYING, PAYING)}


def confirmed(con) -> int | None:
    """When the admin last saved them; None if never, or if what was saved is no longer true."""
    row = con.execute("SELECT content_json,updated_at FROM chat_terms WHERE id=1").fetchone()
    return row["updated_at"] if row and OLD_PAYING not in json.loads(row["content_json"])["agreement"] else None


def store(con, terms: ChatTerms):
    """ValueError when it no longer says who may enter."""
    if not all(re.search(r"18|十八", text) for text in (terms.title, terms.enter, terms.leave)):
        raise ValueError("标题和两个按钮都要写明 18 岁。")
    con.execute("INSERT INTO chat_terms(id,content_json,updated_at) VALUES(1,?,?) "
                "ON CONFLICT(id) DO UPDATE SET content_json=excluded.content_json,updated_at=excluded.updated_at",
                (json.dumps(terms.model_dump(), ensure_ascii=False), now()))
