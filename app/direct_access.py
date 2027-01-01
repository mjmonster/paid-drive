"""Who may chat with a person (Facade): every route of the chat asks here and nowhere else. Plans, subscriptions that ended
and mutes are added here later (docs/CHAT_SYSTEM.md, section 10)."""
from . import direct_settings as settings, uploaders


def may_chat(con, user_id, creator_id) -> bool:
    """As a fan of this uploader. Nobody is a fan of a page they look after."""
    return bool(user_id) and settings.stage(con) == "test" and settings.is_tester(con, user_id) and creator_id not in uploaders.pages_of(con, user_id)
