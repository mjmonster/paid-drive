"""The words around the AI chat that a lawyer may want changed: the 18+ notice, the service agreement, the privacy policy,
and every sentence of the site about paying, age, safety and privacy. None of them stands in the page's code.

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

PAYING = """AI 聊天有两种付费方式，以付款页面写明的为准。
解锁：每位UP主的 AI 分身分别解锁，费用一次付清，包含付款页面写明的回复条数。
订阅：付一次使用一段时间，期间每天有固定条数的回复。条数每天按北京时间 0 点重新计算，当天没用完的不累计。不会自动续费，到期后停止，需要再次购买。提前续费，时间加在原来的后面；换成另一种套餐会马上开始，原来的套餐照常到期，不折算差价。
回复用完后可以购买回复套餐，单独购买的回复在订阅到期后仍然可以使用。解锁费和回复套餐不含微信；订阅是否包含微信，以付款页面写明的为准。付款或使用中遇到问题，请联系客服。"""
# Until 2026-12-30, before subscriptions. The form offers the new one (`draft`); fans keep what they agreed to until it is saved.
FEE_PAYING = """每位UP主的 AI 分身需要分别解锁。解锁费一次付清，包含付款页面写明的回复条数。回复用完后可以购买回复套餐。解锁费和套餐都不会自动续费，只用于对应UP主的 AI 聊天，不包含微信和付费动态。付款或使用中遇到问题，请联系客服。"""
# Until 2026-12-27. Still true to what a fan agreed to, so it stays for them until the admin saves the new one.
NO_REFUND_PAYING = "每位UP主的 AI 分身需要分别解锁。解锁费一次付清，解锁后一直有效，并包含付款页面写明的回复条数。回复用完后可以购买回复套餐。解锁费和套餐都不会自动续费，只用于对应UP主的 AI 聊天，不包含微信和付费动态。付款后不退款。"
# Before the unlock fee. Not true any more, so an agreement that still says it has to be confirmed again.
OLD_PAYING = "每位用户有一定条数的免费回复，用完后可以购买回复套餐。套餐一次付清，不会自动续费，只用于对应UP主的 AI 聊天，不包含微信和付费动态。付款后不退款。"

ACCOUNTS = """六、账号和订单号
登录账号后，换手机也能继续使用，请保管好密码。没有登录时，换手机或清除浏览器后，需要凭订单号或你留下的邮箱联系客服。"""
NO_ACCOUNTS = """六、保存好订单号
本站没有账号。换手机或清除浏览器后，需要凭订单号或你留下的邮箱联系客服。"""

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

{ACCOUNTS}

七、服务变化
AI 分身可能调整、暂停或停止，我们会在页面上说明。

八、投诉和帮助
发现不当内容、付款问题或其他意见，请通过页面上的「联系客服」告诉我们。如果你正处在危险中，请立即拨打 120 或 110，心理援助热线是 12356。"""

# Since orders keep who placed them (app/order_clients.py). Saved policies may still have the older sentence.
OLD_KEPT = "如果你留下邮箱，也会保存邮箱。"
KEPT = "下单时，我们会保存 IP 地址（用来推算所在城市）、设备和浏览器类型，以及你从哪个渠道来到本站。如果你留下邮箱，也会保存邮箱。"
# Since topics are counted (app/companion_topics.py), which looks for 「话题」 in the policy a fan accepted.
OLD_USE = "邮箱只用来帮你找回订单。"
TOPICS_USE = OLD_USE + "我们会用 AI 统计聊天的话题类别，用来改进 AI 分身。统计结果只有类别和次数，不包含聊天原文。"
_ADDED = ((OLD_KEPT, KEPT), (OLD_USE, TOPICS_USE))   # each new sentence contains the older one
_KEPT_FIRST = "你的评分，使用次数，以及购买记录。"
ACCOUNT_KEPT = "登录账号后，这些内容会和账号关联。我们用 Cookie 记住你的浏览器和登录状态。"
OLD_KEEP_ORDER = "请截图保存，或复制订单号。本站没有账号，换手机或清除浏览器后，需要凭订单号或你留的邮箱联系客服找回。"
KEEP_ORDER = "请截图保存，或复制订单号。没有登录账号时，换手机或清除浏览器后，需要凭订单号或你留的邮箱联系客服找回。"
PRIVACY = """一、我们保存什么
你和 AI 分身的聊天内容，AI 从聊天里记下的事（例如爱好、宠物），""" + _KEPT_FIRST + ACCOUNT_KEPT + KEPT + """

二、用来做什么
让聊天能接着上次继续、统计有多少人使用、处理付款，在你联系客服时找到订单，以及核对异常付款。""" + TOPICS_USE + """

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


AGREE = "同意协议且年满 18 周岁"   # pressing it is the consent, so it has to say so


def _words(longest):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=longest)]


class ChatTerms(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: _words(60) = "AI 聊天仅限年满 18 周岁的用户使用"
    text: _words(300) = "聊天服务需要年满 18 周岁。\n本站不发布违法内容和违法信息，聊天时也请遵守法律法规。"
    enter: _words(20) = AGREE
    leave: _words(20) = "我未满 18 周岁，返回"
    farewell: _words(100) = "AI 聊天只对成年人开放。你可以继续浏览主页。"
    agreement: _words(10000) = AGREEMENT
    privacy: _words(10000) = PRIVACY
    # Around the chat. Changing these asks nobody to agree again.
    read_first: _words(40) = "进入前请先阅读"
    notice_link: _words(20) = "AI 聊天说明"
    label: _words(20) = "AI 分身 · 非本人"
    choose_label: _words(40) = "都是 AI 分身，不是本人"
    pay_scope: _words(120) = "只能和{名字}的 AI 分身聊，不含微信和付费动态。"
    pay_once: _words(40) = "一次付清"
    pay_help: _words(120) = "付款遇到问题，可以随时联系客服。"
    pay_after: _words(120) = "将在新页面打开支付宝，付款完成后自动到账。"
    keep_order: _words(300) = KEEP_ORDER
    pack_fine: _words(80) = "付一次，不会自动续费 · 有问题请联系客服"
    none_left: _words(200) = "回复用完了。\n之前的聊天还在，可以复制或清空。"
    day_ended: _words(200) = "今天的回复用完了，明天会有新的。"
    clear_warning: _words(200) = "清空后不能恢复。已经用掉的回复不会退回，没用完的还在。"
    memory_note: _words(200) = "删除后，她不会再提起。健康、证件、住址和钱的事不会被记下。"
    underage: _words(200) = "这个聊天只对成年人开放，我们就聊到这里吧。有烦心事的话，可以找爸爸妈妈或老师说说。"
    rest: _words(120) = "你在和 AI 聊天，已经两个小时了，休息一下吧。"
    crisis_title: _words(60) = "听到你这么说，我们很担心你。"
    crisis_text: _words(300) = "AI 帮不上最要紧的忙。请现在就联系你信任的人，或者拨打下面的电话。"
    crisis_fine: _words(200) = "12356 各地的服务时间不同。打不通又很危急时，请直接拨打 120 或 110。"


AGREED = ("title", "text", "enter", "leave", "farewell", "agreement", "privacy")   # what a fan accepts: a change asks them again
_LABELS = {   # name: (the page of the form, after what a fan is looking at; label; rows of the field; help)
    "title": ("18+ 提示", "标题", 2, "必须写明 18 岁"), "text": ("18+ 提示", "说明", 3, ""), "enter": ("18+ 提示", "进入按钮", 0, "必须写明「同意」和 18 岁，点它就是同意"),
    "leave": ("18+ 提示", "返回按钮", 0, "必须写明 18 岁"), "farewell": ("18+ 提示", "未满 18 岁的人再点聊天时看到", 2, ""),
    "read_first": ("18+ 提示", "三个链接前的一句话", 0, "后面自动接 AI 说明、服务协议和隐私政策"),
    "notice_link": ("18+ 提示", "AI 说明的链接名字", 0, "必须写明是 AI。点开后的内容在「聊天文字」里改，每位UP主可以不同"),
    "agreement": ("协议", "服务协议", 16, ""), "privacy": ("协议", "隐私政策", 16, ""),
    "pay_scope": ("付款窗口", "买到什么", 2, "{名字} 会换成她的名字"),
    "pay_once": ("付款窗口", "价格旁边", 0, ""), "pay_help": ("付款窗口", "价格下面", 2, ""), "pay_after": ("付款窗口", "付款按钮下面", 2, ""),
    "keep_order": ("付款窗口", "提醒保存订单号", 3, "付款时和付款后都会出现"),
    "pack_fine": ("回复用完", "套餐下面的小字", 0, "上面那句「回复用完了…」在「聊天文字」里改，每位UP主可以不同"), "none_left": ("回复用完", "没有套餐可买时", 2, ""),
    "day_ended": ("回复用完", "订阅的人用完当天的回复时", 2, ""),
    "label": ("聊天窗口", "名字下面", 0, "必须写明是 AI"), "choose_label": ("聊天窗口", "选人页最上面", 0, "必须写明是 AI"),
    "memory_note": ("聊天窗口", "「AI 记得的事」下面", 2, ""), "clear_warning": ("聊天窗口", "清空聊天前的提醒", 2, ""),
    "crisis_title": ("安全", "求助页：标题", 0, "有人说到伤害自己时出现。电话号码 12356、120、110 固定，不能改"), "crisis_text": ("安全", "求助页：说明", 2, ""),
    "crisis_fine": ("安全", "求助页：电话下面的小字", 2, ""), "underage": ("安全", "说自己未成年时，结束聊天的话", 3, ""), "rest": ("安全", "聊满两小时的提醒", 2, "")}
FIELDS = [{"name": name, "group": group, "label": label, "rows": rows, "help": help,
           "longest": next(m.max_length for m in ChatTerms.model_fields[name].metadata if getattr(m, "max_length", None))}
          for name, (group, label, rows, help) in _LABELS.items()]


def load(con) -> dict:
    row = con.execute("SELECT content_json FROM chat_terms WHERE id=1").fetchone()
    saved = json.loads(row["content_json"]) if row else {}
    terms = {name: saved.get(name, usual) for name, usual in ChatTerms().model_dump().items()}   # a field since removed is dropped
    # Until 2026-12-30 the button only said 18, because consent was a page of its own.
    return {**terms, "agreement": terms["agreement"].replace(OLD_PAYING, PAYING), "keep_order": terms["keep_order"].replace(OLD_KEEP_ORDER, KEEP_ORDER), "enter": terms["enter"] if "同意" in terms["enter"] else AGREE}


def _up_to_date(privacy) -> str:
    """With what the site has come to keep and do since it was saved. Every other word stays."""
    for old, new in _ADDED:
        if new not in privacy:
            privacy = privacy.replace(old, new)
    return privacy


def draft(con) -> dict:
    """What the admin's form opens with: as saved, with the paragraphs that are no longer right replaced. Fans get none
    of it before the admin has read and saved it."""
    terms = load(con)
    agreement, privacy = terms["agreement"], _up_to_date(terms["privacy"])
    for old, new in ((NO_REFUND_PAYING, PAYING), (FEE_PAYING, PAYING), (NO_ACCOUNTS, ACCOUNTS)):
        agreement = agreement.replace(old, new)
    if ACCOUNT_KEPT not in privacy:
        privacy = privacy.replace(_KEPT_FIRST, _KEPT_FIRST + ACCOUNT_KEPT)
    return {**terms, "agreement": agreement, "privacy": privacy}


def behind(con) -> list:
    """What the saved words say, or leave out, that is wrong once there are accounts and subscriptions. For the admin."""
    terms = load(con)
    return [what for wrong, what in ((("没有账号" in terms["agreement"]), "服务协议还写着「没有账号」"), ("没有账号" in terms["keep_order"], "「提醒保存订单号」还写着「没有账号」"),
                                     ("订阅" not in terms["agreement"], "服务协议没有写订阅怎么收费"), ("账号" not in terms["privacy"], "隐私政策没有写账号")) if wrong]


def refuses_refunds(con) -> bool:
    return NO_REFUND_PAYING in load(con)["agreement"]


def update_saved(con):
    """At each start: a saved policy with older sentences gets today's (owner, 2026-12-27), and a button that does not
    say that it agrees gets one that does. It is a new version, so fans agree again. Every other word stays, and terms nobody has confirmed stay unconfirmed."""
    terms = load(con)
    if confirmed(con) is None:
        return
    saved = json.loads(con.execute("SELECT content_json FROM chat_terms WHERE id=1").fetchone()["content_json"])
    if _up_to_date(terms["privacy"]) == terms["privacy"] and saved.get("enter") == terms["enter"]:
        return
    try:
        store(con, ChatTerms(**{**terms, "privacy": _up_to_date(terms["privacy"])}))
    except ValueError:   # saved under older rules: the portal's reminder asks the admin to do it
        pass


def left_out(con) -> list:
    """What the site does and the saved privacy policy does not say, for the admin."""
    privacy = load(con)["privacy"]
    return [what for word, what in (("IP", "下单时会保存 IP 地址和设备"), ("话题", "会用 AI 统计聊天的话题类别")) if word not in privacy]


def confirmed(con) -> int | None:
    """The version of what a fan agrees to: when it was last changed. None if never, or if what was saved is no longer true."""
    row = con.execute("SELECT content_json,updated_at FROM chat_terms WHERE id=1").fetchone()
    return row["updated_at"] if row and OLD_PAYING not in json.loads(row["content_json"])["agreement"] else None


def store(con, terms: ChatTerms):
    """ValueError when it no longer says who may enter."""
    if not all(re.search(r"18|十八", text) for text in (terms.title, terms.enter, terms.leave)):
        raise ValueError("标题和两个按钮都要写明 18 岁。")
    if not all(re.search(r"AI|人工智能", text, re.I) for text in (terms.label, terms.choose_label)):
        raise ValueError("名字下面和选人页最上面，都必须写明是 AI。")
    if "同意" not in terms.enter:
        raise ValueError("进入按钮必须写明「同意」，因为点它就是同意协议。")
    if not re.search(r"AI|人工智能", terms.notice_link, re.I):   # the notice is behind it, so its name has to say what it is about
        raise ValueError("AI 说明的链接名字必须写明是 AI。")
    before = con.execute("SELECT content_json,updated_at FROM chat_terms WHERE id=1").fetchone()
    old, new = json.loads(before["content_json"]) if before else {}, terms.model_dump()
    same = all(old.get(name) == new[name] for name in AGREED)
    version = before["updated_at"] if same else max(now(), before["updated_at"] + 1 if before else 0)
    if not same:   # kept for good: a fan's consent names a version, which has to be readable later
        for number, words in ([(before["updated_at"], old)] if before else []) + [(version, new)]:   # the old one may be from before this was kept
            con.execute("INSERT OR IGNORE INTO chat_terms_versions(version,content_json) VALUES(?,?)",
                        (number, json.dumps({name: words.get(name) for name in AGREED}, ensure_ascii=False)))
    con.execute("INSERT INTO chat_terms(id,content_json,updated_at) VALUES(1,?,?) "
                "ON CONFLICT(id) DO UPDATE SET content_json=excluded.content_json,updated_at=excluded.updated_at",
                (json.dumps(new, ensure_ascii=False), version))
