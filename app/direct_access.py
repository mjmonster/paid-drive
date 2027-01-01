"""Who may chat with a person (Facade): every route of the chat asks here and nowhere else. Plans and subscriptions that
ended are added here later (docs/CHAT_SYSTEM.md, section 10)."""
from . import direct_people as people, direct_settings as settings, direct_terms as terms, uploaders

NONE, MINOR, NOTICE, MUTED, OPEN = "none", "minor", "notice", "muted", "open"


def _open(con) -> bool:
    return settings.stage(con) == "test"


def answers_for(con, user_id) -> list:
    """The uploaders this account answers for, asked anew each time: who is removed loses the inbox at once."""
    return uploaders.pages_of(con, user_id) if user_id and _open(con) else []


def standing(con, user_id, creator_id) -> str:
    """Where a fan stands with this uploader. NONE: no chat at all. MINOR: closed, everywhere. NOTICE: first has to agree
    to the words as they are now. MUTED: reads only. OPEN: reads and writes."""
    if not user_id or not _open(con) or not settings.is_tester(con, user_id) or creator_id in uploaders.pages_of(con, user_id):   # nobody is a fan of a page they look after
        return NONE
    if people.is_minor(con, user_id):
        return MINOR
    if people.agreed_to(con, user_id) != terms.fingerprint(terms.load(con)):
        return NOTICE
    return MUTED if people.muted(con, user_id) else OPEN


def may_chat(con, user_id, creator_id) -> bool:
    """Whether the chat with her is there for them at all: her button, her row in the list, the red number."""
    return standing(con, user_id, creator_id) not in (NONE, MINOR)
