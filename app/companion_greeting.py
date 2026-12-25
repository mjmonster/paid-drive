"""「AI 分身」 greetings: whether a good morning or good evening may wait when the chat is opened.

Only inside the chat page, and only when the fan opens it: nothing is ever sent to them elsewhere.
"""
WINDOWS = ((6, 11, "早安"), (18, 22, "晚上好"))   # Beijing hours [from, to); none late at night
MOST_UNANSWERED = 3
STILL_TALKING = 3 * 3600   # seconds since the last message


def due(fan, latest, moment) -> str | None:
    """The kind of greeting for a fan who opens the chat at ``moment`` (Beijing); ``latest`` is the last message."""
    if not fan["greetings"] or fan["underage"] or fan["unanswered"] >= MOST_UNANSWERED:
        return None
    if fan["greeted_on"] == moment.date().isoformat() or moment.timestamp() - latest["created_at"] < STILL_TALKING:
        return None
    return next((word for start, end, word in WINDOWS if start <= moment.hour < end), None)


def note(word) -> str:
    return f"""【这一次】粉丝刚打开聊天页，还没说话。你先发一条「{word}」式的问候，一两句，每次换个说法。
记得的事里有合适的（例如最近的面试）可以问一句，没有就随便聊聊。
不要问他为什么没来或没回，不要说你在等他或想他，不要说你此刻在做什么。"""
