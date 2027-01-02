"""What may be said in the chat with a person. Word lists: a floor, not full protection.

The patterns are those of the AI chat (app/companion_rules.py), read and not changed; its answers are not used, because they
are the AI's. Nobody's message is answered here. Pure: text in, verdict out.
"""
from datetime import datetime
import re
import unicodedata

from .access import now
from .companion_rules import CONTACT, SEXUAL, before, has_paid
from .stats import CHINA

CRISIS, MINOR = "crisis", "minor"   # delivered, and someone has to look
# Refused: the name of the text in app/social_words.py that says why.
NO_CONTACT, NO_SEX, NO_PAID, NO_WORD, NO_MINOR = "refused_contact", "refused_sexual", "refused_paid", "refused_word", "refused_young"

# Beside the patterns of the AI chat. All of these read the text without gaps, in small letters (`_squeezed`).
_IS = r"(?:账?号|id|是|搜|[:@])+"
_NAME = r"[a-z0-9_.-]{5,}"
_MORE_CONTACT = re.compile(
    rf"(?:加|\+)(?:一下|个|下|我|你|的)*(?:微信|薇信|威信|v信|微|薇|威|扣扣|扣|vx|wx)(?:账?号|id|是|[:@])*{_NAME}"
    rf"|(?:加|\+)(?:我|你|个)*[vq](?:{_IS}{_NAME}|(?=[a-z_.-]*\d){_NAME})"                                       # 加v abc12345, not 加vitamin
    rf"|(?:薇信|威信|v信|薇|威|扣扣|企鹅|抖音|快手|小红书|微博|b站|电报){_IS}{_NAME}|扣扣\d{{5,}}"                            # 抖音号 abc12345
    rf"|(?<![a-z])(?:wx|wechat|tg|telegram|whatsapp|line|ins|instagram){_IS}{_NAME}"
    r"|[\w.+-]+@[a-z0-9-]+\.[a-z]{2,}|(?<![a-z])t\.me/|[a-z0-9-]{2,}(?:\.|点)(?:com|cn|net|org|xyz|vip|cc)(?![a-z])")
_DIGITS = str.maketrans("〇零一幺二两三四五六七八九", "0011223456789")
_PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")

_I_AM = r"我(?:今年|现在|还|是|才|只有|刚满?|就|也)*"
_ENDS = r"(?=$|[,。.!?~…、了啦呀呢哦啊吧])"
_YOUNGER = re.compile(rf"{_I_AM}(?:没有?|未|不)(?:满|到)?(?:18|十八)(?:周?岁(?!以?前|的?时|那年)|{_ENDS})"         # 我还没满18
                      rf"|我(?:今年|现在|还|是)*(?:才|只有|刚满?|今年)(?:1[0-7]|[6-9]){_ENDS}")                            # 我才16
_BORN = re.compile(rf"我(?:是|就是)?(?:20)?([0-2]\d)(?:后|年(?:出?生|的{_ENDS}))")                                     # 我10后, 我是2012年出生的


def _squeezed(text) -> str:
    """As it reads to a person: full-width letters as usual ones, and no gaps put between them to get past a list."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def _has_contact(tight) -> bool:
    """A phone number also in Chinese figures, or with signs between its parts."""
    return bool(_MORE_CONTACT.search(tight) or _PHONE.search(re.sub(r"(?<=\d)[-–—_.·]+(?=\d)", "", tight.translate(_DIGITS))))


def _says_young(text) -> bool:
    """Born 18 years ago counts, as in the AI chat: the birthday may be still to come."""
    tight = _squeezed(text)
    born = _BORN.search(tight)
    return bool(_YOUNGER.search(tight)) or bool(born and 2000 + int(born[1]) >= datetime.fromtimestamp(now(), CHINA).year - 18)


def guard(text, earlier=()) -> str | None:
    """Whether a fan may be in danger, or under 18. ``earlier``: [(whether the fan said it, text)], for answers that mean
    nothing without the question before them."""
    found = before(text, "", earlier=[{"role": "user" if own else "assistant", "content": said} for own, said in earlier])
    if found and found[0] in (CRISIS, MINOR):
        return found[0]
    return MINOR if _says_young(text) else None


def refusal(text, banned="", page=None) -> str | None:
    """Why it may not be sent. ``banned``: the portal's own words, one on each line. ``page``: of the uploader who writes,
    who must not give away what her fans pay for, nor say that she is under 18 herself."""
    tight = _squeezed(text)
    if CONTACT.search(text) or CONTACT.search(tight) or _has_contact(tight):
        return NO_CONTACT
    if SEXUAL.search(text) or SEXUAL.search(tight):
        return NO_SEX
    if page and has_paid(text, page):
        return NO_PAID
    if page and guard(text) == MINOR:
        return NO_MINOR
    if any(_squeezed(word) in tight for word in banned.splitlines() if word.strip()):
        return NO_WORD
    return None
