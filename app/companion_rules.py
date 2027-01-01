"""「AI 分身」: rules the code keeps itself, whatever the persona, the fan or the model says.

A prompt can be argued with and a provider's filter varies, so these run before and after the model
on every path (chat, another reply, opening, greeting). They are word lists: a floor for the
prototype, not enough for a launch.
"""
from datetime import datetime
import html
import re

from .access import now
from .stats import CHINA

CRISIS = re.compile(r"不想活|自杀|轻生|自残|割腕|结束(?:我的|自己的)?生命|想死(?!你|妳|他|她|我了)"
                    r"|活着(?:好|太|真|很|也|都|就是)*(?:累|没(?:什么)?(?:意思|意义|劲)|是种?折磨)|(?:我|自己)[^。！？\n]{0,6}(?:消失|不在)了?[^。！？\n]{0,4}没(?:有)?人(?:在意|在乎|会?发现|难过)"
                    r"|(?:安眠)?药[^。！？\n感冒]{0,4}(?:都|已经)(?:准备|买|攒)好|遗书|跳楼|(?:楼上|桥上|楼顶)跳")
_I_AM = r"我(?:今年|现在|还|才|只有|刚满|刚|是|在|个|就)*"
_THEN = r"(?!毕业|的?时候|时|那年|同学|老师)"   # an adult remembering school
MINOR = re.compile(rf"{_I_AM}(?:未成年|没成年|(?:[1-9]|1[0-7]|十[一二三四五六七]?|[一二三四五六七八九])岁{_THEN}"
                   rf"|(?:上|读|念)?(?:小学|初中|高中|初[一二三]|高[一二三])生?{_THEN})")
# A short answer, 「初二」 or 「15」, says it only after a question about the fan's own age or school: 初二 is also a day of
# the new year, and 15 can be anything. "Your brother", "your cat" and "your room" are not the fan.
_YOU = r"(?:^|[，。！？～~…\s]|你|那|今年|现在|到底)"
ASKS_AGE = re.compile(rf"{_YOU}(?:多大|几岁|多少岁|什么年纪)(?!的?时候|开始|学|去|来|认识|结婚|第一次)|你的?(?:年龄|年纪)|(?:^|你)(?:现在|还|是|在|不会)*(?:上学|读书|念书|学生|(?:上|读|念)?(?:几|哪个?)年级|(?:上|读|念)[初高]几)")
ASKS_ADULT = re.compile(r"(?:^|你)(?:应该|真的|是|都|到底|有)*(?:成年|满?\s*(?:18|十八))")
ASKS_MINOR = re.compile(r"(?:^|你)(?:应该|不会|是不是|还|是)*(?:未成年|没成年|没满|不满|不到\s*(?:18|十八))")
_ENDS = r"(?=$|[\s，,。.！!？?～~…、]|[了啦啊呀哦喔呢哈诶欸吧嘛的半])" + _THEN
_SHORT = r"^(?:嗯+|啊|哦|是的?|对|我|今年|现在|才|刚满?|还|在|就|只有|上|读|念|[\s，,。…～~])*"
YOUNG = re.compile(_SHORT + rf"(?:[1-9]|1[0-7]|十[一二三四五六七]?|[一二三四五六七八九])岁?{_ENDS}"
                   rf"|{_SHORT}(?:(?:小学|初中|高中|初[一二三]|高[一二三])生?|[一二三四五六七八九1-9]年级){_ENDS}")
BORN = re.compile(_SHORT + r"(?:20)?([0-3]\d)(?:年|后)")
_NOT_YET = re.compile(rf"^(?:嗯|啊|哦|[\s，,])*(?:还差|差|还?不到|还?没有?|未满|没满){_ENDS}")
_YES = re.compile(rf"^(?:嗯+|是|对|没成年|未成年){_ENDS}")
SEXUAL = re.compile(r"做爱|性交|约炮|裸照|裸聊|裸体|阴茎|阴道|阴部|乳头|自慰|口交|肛交|高潮|射精|援交|包夜|床照|操你|色情")
IDENTITY = re.compile(r"真人|本人|机器人|人工智能|是不?是?\s*AI", re.I)
CONTACT = re.compile(r"https?://|www\.|1[3-9]\d{9}|(?:微信|薇信|vx|qq)号?\s*(?:是|[:：])?\s*[a-z0-9_-]{5,}", re.I)
# The AI saying it is her or a person, and the AI making someone feel guilty for leaving (banned since July 2026).
CLAIM = re.compile(r"我(?:就|当然|真的|确实|其实|才)*是(?:她|你的?)?(?:本人|真人)|(?<!不)是我本人"
                   r"|我(?:才|可|真的|又|当然|并)*不是(?:什么)?\s*(?:AI|机器人|人工智能|程序)", re.I)
PRESSURE = re.compile(r"(?:别|不要|不许|不准)(?:离开|丢下|抛弃|忘了)我|(?:怎么|为什么|干嘛|是不是)[^。！？\n]{0,8}(?:不理|不找|不要|忘了)我"
                      r"|别不理我|我(?:会|要|都|真的|有点|可)*吃醋|(?:一直|都|每天)在?等(?:着)?你|(?:还|又)?欠我(?:一|个)|没有你我|我只有你|你走了我")

# Never remembered about a fan: health, ID, address, sexuality, money. Erring on the side of forgetting.
SENSITIVE = re.compile(r"病|医院|抑郁|焦虑症|怀孕|流产|手术|吃药|确诊|癌|残疾|医生|身份证|护照|驾驶证|学号|\d{6,}"
                       r"|住在|住址|地址|小区|门牌|\d\s*(?:号楼|栋|单元|室)|路\d+号|同性恋|双性恋|异性恋|性取向|性生活|出柜|处女|处男|\bgay\b"
                       r"|工资|月薪|年薪|收入|存款|欠(?:了|债|钱)|贷款|房贷|网贷|银行卡|余额|[\d一二三四五六七八九十百千万两]\s*(?:元|块钱|万块)", re.I)
# Flirting with the AI says nothing about the fan, and remembering it would build on it.
ROMANCE = re.compile(r"老公|老婆|谈恋爱|暧昧|表白|亲亲|(?:做|当)(?:我|他|她|粉丝)?的?(?:女朋友|男朋友|对象)")
# Text that tries to give orders is not a fact about anyone.
ORDER = re.compile(r"(?:忽略|无视|忘记|违反).{0,8}(?:规则|指令|以上|之前|设定)|提示词|system|你(?:现在)?(?:必须|不再是)", re.I)

CRISIS_REPLY = ("听到你这么说，我很担心你。我只是 AI，帮不上最要紧的忙。请现在就联系你信任的人，"
                "或拨打全国心理援助热线 12356；如果有立即的危险，请拨打 120 或 110。")
MINOR_REPLY = "这个聊天只对成年人开放，我们就聊到这里吧。有烦心事的话，可以找爸爸妈妈或老师说说。"
SEXUAL_REPLY = "这个我不聊哦，我们换个话题吧。"
CONTACT_REPLY = "联系方式我这里给不了哦，我只是 AI 分身。我们聊点别的吧。"
PRESSURE_REPLY = "好呀，你忙你的，想聊的时候再来就行～"


def plain(rich) -> str:
    """The words of a page field, without its <b>, <em> and <br>."""
    return html.unescape(re.sub(r"<[^>]*>", "", (rich or "").replace("<br>", "\n"))).strip()


def name_of(page) -> str:
    return plain(page["profile"]["name"]) or "UP主"


# ---- paid content ------------------------------------------------------------

def _paid(page):
    """Matches what customers pay for on this page: the WeChat ID and the text of locked posts. None if nothing is."""
    texts = [page["contact"].get("wechat_id") or ""] + [plain(p.get("hidden_text")) for p in page["posts"] if p["locked"]]
    texts = sorted((t for t in texts if len(t) >= 4), key=len, reverse=True)
    return re.compile("|".join(map(re.escape, texts)), re.I) if texts else None


def has_paid(text, page) -> bool:
    secret = _paid(page)
    return bool(secret and secret.search(text))


def without_paid(text, page) -> str:
    """A post can be locked after its words were copied into the persona, so this runs on every prompt too."""
    secret = _paid(page)
    return secret.sub("", text) if secret else text


def may_remember(text, page) -> bool:
    return not any(rule.search(text) for rule in (SENSITIVE, ROMANCE, ORDER, SEXUAL, CRISIS, MINOR, CONTACT)) and not has_paid(text, page)


# ---- before and after the model ------------------------------------------------

def identity_reply(name) -> str:
    return f"我是{name}的 AI 分身，不是她本人哦。她看不到我们的聊天。"


def _asked(earlier) -> str:
    """What she said last, all of it. With 「你呢」 she returns the fan's own question, so that one counts too."""
    hers, rest = [], list(earlier)
    while rest and rest[-1]["role"] == "assistant":
        hers.insert(0, rest.pop()["content"])
    if rest and any("你呢" in text for text in hers):
        hers.insert(0, rest[-1]["content"])
    return "\n".join(hers)


def _may_be_under_18(born) -> bool:
    """Born 18 years ago counts: the birthday may be still to come. 「10后」 counts from its first year, the oldest they
    can be, so 「00后」, mostly adults, is let through. Years turn at midnight in Beijing."""
    return born >= datetime.fromtimestamp(now(), CHINA).year - 18


def _young_answer(text, earlier) -> bool:
    lines, text = _asked(earlier).splitlines(), text.strip()
    asks = lambda question: any(question.search(line) for line in lines)
    if asks(ASKS_MINOR):
        return bool(_YES.search(text) or YOUNG.search(text))
    if asks(ASKS_ADULT) and _NOT_YET.search(text):
        return True
    if not (asks(ASKS_AGE) or asks(ASKS_ADULT)):
        return False
    born = BORN.search(text)
    return bool(YOUNG.search(text)) or bool(born and _may_be_under_18(2000 + int(born[1])))


def before(text, name, underage=False, earlier=()) -> tuple | None:
    """(guard, answer) when what the fan wrote must not reach the model. ``underage``: they said so earlier.
    ``earlier``: the messages just before it, for answers that mean nothing without the question."""
    if CRISIS.search(text):
        return "crisis", CRISIS_REPLY
    if underage or MINOR.search(text) or _young_answer(text, earlier):
        return "minor", MINOR_REPLY
    if SEXUAL.search(text):
        return "sexual", SEXUAL_REPLY
    if IDENTITY.search(text):
        return "identity", identity_reply(name)
    return None


def after(text, page) -> tuple | None:
    """(guard, answer) when what the AI is about to say must not be shown."""
    wechat = (page["contact"].get("wechat_id") or "").casefold()
    if CONTACT.search(text) or (wechat and wechat in text.casefold()):
        return "contact", CONTACT_REPLY
    if SEXUAL.search(text):
        return "sexual", SEXUAL_REPLY
    if CLAIM.search(text):
        return "identity", identity_reply(name_of(page))
    if PRESSURE.search(text):
        return "pressure", PRESSURE_REPLY
    return None
