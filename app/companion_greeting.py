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


def knock(word, latest, moment) -> str:
    """Stands in for the fan, who has said nothing yet. It comes last in the request: told anywhere else,
    a real model carries on the old conversation and says good evening in the morning."""
    hours = int(moment.timestamp() - latest["created_at"]) // 3600
    ago = f"{hours // 24} 天" if hours >= 24 else f"{hours} 小时"
    return f"""（系统提示，不是粉丝说的话：现在是北京时间 {moment:%H:%M}，上次聊天已经结束，过了 {ago}。粉丝刚打开聊天页，还没说话。
你先发一条「{word}」式的问候，一两句，说法有变化，时间要对得上，不要接着上次的话往下说。
记得的事里有合适的可以轻轻提一件；以前的问候里提过的、问过没回答的，不要再问。
不要问他为什么没来或没回，不要说你在等他或想他，不要说你此刻在做什么。）"""
