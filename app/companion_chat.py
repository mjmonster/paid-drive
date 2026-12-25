"""「AI 分身」 conversation: one message in, one safe reply out."""
from . import companion, companion_rules as rules
from .chat_model import Filtered

MAX_MESSAGE = 300   # characters; with MAX_TURNS it keeps a request under the site's 16 KB limit
MAX_TURNS = 12
SUBJECT = 3   # how many of the latest messages decide what is being talked about


async def reply(model, persona, page, messages) -> dict:
    """The AI's next message. ``guard`` names the rule that replaced it, or None."""
    stopped = rules.before(messages, rules.name_of(page))
    if not stopped:
        try:
            talk = "\n".join(m["content"] for m in messages[-SUBJECT:])
            text = await model.answer([{"role": "system", "content": companion.prompt(persona, page, talk)}, *messages])
        except Filtered:
            text, stopped = "", ("provider", rules.SEXUAL_REPLY)
        stopped = stopped or rules.after(text, page)
    guard, text = stopped or (None, text)
    return {"reply": text[:MAX_MESSAGE], "guard": guard}
