"""What may be said in the chat with a person. Word lists: a floor, not full protection.

The patterns are those of the AI chat (app/companion_rules.py), read and not changed; its answers are not used, because they
are the AI's. Nobody's message is answered here. Pure: text in, verdict out.
"""
import re
import unicodedata

from .companion_rules import CONTACT, SEXUAL, before, has_paid

CRISIS, MINOR = "crisis", "minor"   # delivered, and someone has to look
# Refused: the name of the text in app/social_words.py that says why.
NO_CONTACT, NO_SEX, NO_PAID, NO_WORD = "refused_contact", "refused_sexual", "refused_paid", "refused_word"


def _squeezed(text) -> str:
    """As it reads to a person: full-width letters as usual ones, and no gaps put between them to get past a list."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def guard(text, earlier=()) -> str | None:
    """Whether a fan may be in danger, or under 18. ``earlier``: [(whether the fan said it, text)], for answers that mean
    nothing without the question before them."""
    found = before(text, "", earlier=[{"role": "user" if own else "assistant", "content": said} for own, said in earlier])
    return found[0] if found and found[0] in (CRISIS, MINOR) else None


def refusal(text, banned="", page=None) -> str | None:
    """Why it may not be sent. ``banned``: the portal's own words, one on each line. ``page``: of the uploader who writes,
    who must not give away what her fans pay for."""
    tight = _squeezed(text)
    if CONTACT.search(text) or CONTACT.search(tight):
        return NO_CONTACT
    if SEXUAL.search(text) or SEXUAL.search(tight):
        return NO_SEX
    if page and has_paid(text, page):
        return NO_PAID
    if any(_squeezed(word) in tight for word in banned.splitlines() if word.strip()):
        return NO_WORD
    return None
