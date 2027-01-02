"""Who may chat with a person (Facade): every route of the chat asks here and nowhere else (docs/CHAT_SYSTEM.md, section 10)."""
from . import creators, direct_messages as messages, direct_people as people, direct_settings as settings, direct_terms as terms, phones, subscriptions, uploaders

NONE, MINOR, OFF, OFFER, ENDED, NOTICE, MUTED, PHONE, OPEN = "none", "minor", "off", "offer", "ended", "notice", "muted", "phone", "open"
READS = (OFF, ENDED, MUTED, PHONE, OPEN)      # sees what was said
FIRST = (MINOR, OFFER, NOTICE)         # sees something else in its place


def answers_for(con, user_id) -> list:
    """The uploaders this account answers for, asked anew each time: who is removed, or has no chat any more, loses the inbox at once."""
    return [page for page in uploaders.pages_of(con, user_id) if creators.chat_on(con, page)] if user_id and settings.stage(con) != "off" else []


def for_sale(con, user_id, creator_id) -> bool:
    """Whether a plan with the chat is offered to them for her."""
    return any(subscriptions.PERSON in p["features"] for p in subscriptions.on_sale(con, creator_id, user_id))


def standing(con, mode, user_id, creator_id) -> str:
    """Where a fan stands with this uploader, the first that fits.
    NONE: no chat at all, also when her chat is switched off altogether. MINOR: closed, everywhere. OFF: she takes part no more; what was said can be read.
    OFFER: needs a plan that includes it. ENDED: had one; reads, and can renew. NOTICE: first has to agree to the words as
    they are now. MUTED: reads only. PHONE: reads, and first has to add a phone number. OPEN: reads and writes."""
    if not user_id:   # a guest sees the button once it is open to everyone; the window then asks for the login
        return OFFER if settings.stage(con) == "on" and settings.uploader_on(con, creator_id) and for_sale(con, None, creator_id) else NONE
    if not settings.is_open_to(con, user_id) or not creators.chat_on(con, creator_id) or creator_id in uploaders.pages_of(con, user_id):   # nobody is a fan of a page they look after
        return NONE
    if people.is_minor(con, user_id):
        return MINOR
    talked = messages.of_fan(con, user_id, creator_id) is not None
    if not settings.uploader_on(con, creator_id):
        return OFF if talked else NONE
    if not any(subscriptions.PERSON in s["features"] for s in subscriptions.active(con, mode, user_id, creator_id)):
        if talked:
            return ENDED
        return OFFER if for_sale(con, user_id, creator_id) else NONE
    if people.agreed_to(con, user_id) != terms.fingerprint(terms.load(con)):
        return NOTICE
    if people.muted(con, user_id):
        return MUTED
    return PHONE if phones.needed(con, user_id) and not phones.last4(con, user_id) else OPEN


def may_chat(con, mode, user_id, creator_id) -> bool:
    """Whether the chat with her is there for them at all: her button, her row in the list, the red number."""
    return standing(con, mode, user_id, creator_id) not in (NONE, MINOR)
