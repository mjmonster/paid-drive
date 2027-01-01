"""Who may chat with a person (Facade): every route of the chat asks here and nowhere else. Plans, subscriptions that ended
and mutes are added here later (docs/CHAT_SYSTEM.md, section 10)."""
from . import direct_settings as settings, uploaders


def _open(con) -> bool:
    return settings.stage(con) == "test"


def answers_for(con, user_id) -> list:
    """The uploaders this account answers for, asked anew each time: who is removed loses the inbox at once."""
    return uploaders.pages_of(con, user_id) if user_id and _open(con) else []


def may_chat(con, user_id, creator_id) -> bool:
    """As a fan of this uploader. Nobody is a fan of a page they look after."""
    return bool(user_id) and _open(con) and settings.is_tester(con, user_id) and creator_id not in uploaders.pages_of(con, user_id)
