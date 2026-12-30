"""「AI 分身」 conversation: what happens when a fan opens the chat, writes, or asks for another reply.

Template: every path goes rules -> model -> rules (`_generate`), and only what passed is kept.
The database is never held open while waiting for the model.
"""
from dataclasses import dataclass
import json

from . import companion, companion_fans as fans, companion_greeting as greeting, companion_memory as memory, companion_rules as rules, companion_visitors as visitors, subscriptions
from .chat_model import Filtered, ModelError
from .subscriptions import Pass

MAX_MESSAGE = 300   # characters, for both sides
SUBJECT = 3         # how many of the latest messages decide what is being talked about


class Gone(Exception):
    """What this reply belonged to was changed or erased while the model was answering."""


@dataclass(frozen=True)
class Speaker:
    """Whose AI version is talking: her saved persona, her page and what the admin tuned."""
    persona: dict
    version: int
    page: dict
    tuning: dict
    mode: str


def _turns(said) -> list:
    """The conversation as providers accept it: the sides alternate."""
    turns = []
    for message in said:
        if turns and turns[-1]["role"] == message["role"]:
            turns[-1]["content"] += "\n" + message["content"]
        else:
            turns.append({"role": message["role"], "content": message["content"]})
    return turns


async def _generate(model, speaker, said, notes=()) -> dict:
    """The model's next message after ``said``, checked. ``guard`` names the rule that replaced it, or None."""
    said, opened_with = list(said), []
    while said and said[0]["role"] == "assistant":   # some providers insist that the fan speaks first
        opened_with.append(said.pop(0)["content"])
    if opened_with:
        notes = [*notes, "【你在这段聊天的开头先说过】\n" + json.dumps(opened_with, ensure_ascii=False)]
    talk = "\n".join(m["content"] for m in said[-SUBJECT:])
    system = companion.prompt(speaker.persona, speaker.page, talk, notes)
    try:
        text = await model.answer([{"role": "system", "content": system}, *_turns(said)],
                                  temperature=speaker.tuning["temperature"])
    except Filtered:
        return {"reply": rules.SEXUAL_REPLY, "guard": "provider"}
    guard, text = rules.after(text, speaker.page) or (None, text)
    return {"reply": text[:MAX_MESSAGE], "guard": guard}


def _check_same(con, before):
    """An answer based on memory that was corrected or erased meanwhile could bring the old detail back."""
    fan = fans.get(con, before["id"])
    if not fan or fan["revision"] != before["revision"]:
        raise Gone


ENDED = {"guard": "trial", "reply": "", "id": None}   # said by the page, not in her voice: nobody is to be coaxed back


def pass_of(con, mode, fan) -> Pass:
    """What the fan's account has for this chat by subscription."""
    visitor = fan["visitor"] and visitors.get(con, fan["visitor"])
    return subscriptions.chat_pass(con, mode, visitor["user_id"], fan["creator_id"]) if visitor else Pass()


def left(fan, tuning, held=Pass()) -> int | None:
    """Replies this fan still has: today's of a subscription, free and paid; None when they have no limit."""
    return held.left + max(0, tuning["trial_rounds"] - fan["rounds"]) + fan["paid_left"] if fan["on_trial"] else None


def may_enter(fan, tuning, held=Pass(), talked=False) -> bool:
    """Whether the chat opens at all. Someone who has talked may always come back to read it, unlocked or not."""
    return not fan["on_trial"] or bool(fan["unlocked"] or held.subscribed or talked or fan["rounds"] or left(fan, tuning, held))


def _spend(con, fan, speaker) -> bool:
    """Take one reply: today's first, because they are gone tomorrow. False when none is left (e.g. two messages at once)."""
    visitor = fan["visitor"] and visitors.get(con, fan["visitor"])
    return bool(visitor and subscriptions.use_reply(con, speaker.mode, visitor["user_id"], fan["creator_id"])) or fans.use_round(con, fan["id"], speaker.tuning["trial_rounds"])


def _keep(con, fan, speaker, model, result) -> dict:
    return {**result, "id": fans.say(con, fan["id"], "assistant", result["reply"], model.name, speaker.version)}


async def opened(db, model, speaker, fan):
    """The fan opened the chat: her opening message if nothing was said yet, or a greeting when one is due."""
    moment = memory.beijing()
    today = moment.date().isoformat()
    with db.transaction() as con:
        fan = fans.get(con, fan["id"]) or fan
        said, notes = fans.messages(con, fan["id"]), memory.notes(con, fan)
        if not said:
            if not fan["underage"]:
                fans.say(con, fan["id"], "assistant", companion.opening(speaker.persona, speaker.page), None, speaker.version)
                fans.claim_greeting(con, fan["id"], today)
            return
        word = left(fan, speaker.tuning, pass_of(con, speaker.mode, fan)) != 0 and greeting.due(fan, said[-1], moment)
        if not word or not fans.claim_greeting(con, fan["id"], today):
            return
    recent = [m for m in said if m["id"] > fan["settled_to"]]
    knock = {"role": "user", "content": greeting.knock(word, said[-1], moment)}
    try:
        result = await _generate(model, speaker, [*recent, knock], notes)
    except ModelError:   # the chat still opens; the next visit today may try again
        with db.transaction() as con:
            fans.release_greeting(con, fan["id"])
        return
    if result["guard"]:
        return
    with db.transaction() as con:
        now = fans.get(con, fan["id"])
        if now and now["revision"] == fan["revision"] and fans.messages(con, fan["id"], 1)[-1]["id"] == said[-1]["id"]:
            fans.greeted(con, fan["id"])
            _keep(con, fan, speaker, model, result)


async def answer(db, model, speaker, fan, text) -> dict:
    """{reply, guard, id}. An exchange a rule stopped is not kept, so it has no id."""
    with db.transaction() as con:
        stopped = rules.before(text, rules.name_of(speaker.page), fan["underage"], fans.messages(con, fan["id"], 6))
        fans.heard(con, fan["id"])
        if stopped and stopped[0] == "minor":
            fans.mark_underage(con, fan["id"])
    if stopped:
        return {"guard": stopped[0], "reply": stopped[1], "id": None}
    with db.connection() as con:
        if left(fan, speaker.tuning, pass_of(con, speaker.mode, fan)) == 0:   # after the rules: someone in danger is always answered
            return ENDED
        said, notes = memory.recent(con, fan), memory.notes(con, fan)
    result = await _generate(model, speaker, [*said, {"role": "user", "content": text}], notes)
    if result["guard"]:
        return {**result, "id": None}
    with db.transaction() as con:
        _check_same(con, fan)
        if not _spend(con, fan, speaker):
            return ENDED
        fans.say(con, fan["id"], "user", text)
        return _keep(con, fan, speaker, model, result)


async def another(db, model, speaker, fan) -> dict | None:
    """A different answer in place of the last one, which stays if this fails or breaks a rule. None: nothing to replace."""
    with db.connection() as con:
        said, notes, held = memory.recent(con, fan), memory.notes(con, fan), pass_of(con, speaker.mode, fan)
    if len(said) < 2 or said[-1]["role"] != "assistant" or said[-2]["role"] != "user":
        return None
    if left(fan, speaker.tuning, held) == 0:
        return ENDED
    *said, old = said
    stopped = rules.before(said[-1]["content"], rules.name_of(speaker.page), fan["underage"], said[:-1])
    if stopped:
        return {"guard": stopped[0], "reply": stopped[1], "id": None}
    note = "【给粉丝最后那句话换一个回复。直接说新的内容，角度和句式都不同，不要提到你在换说法或刚才说过什么。原来的回复是】\n" + json.dumps(old["content"], ensure_ascii=False)
    result = await _generate(model, speaker, said, [*notes, note])
    if result["guard"]:
        return {**result, "id": None}
    with db.transaction() as con:
        _check_same(con, fan)
        if not fans.unsay(con, old["id"]):
            raise Gone
        if not _spend(con, fan, speaker):
            raise Gone   # rolls back: the old reply stays
        return _keep(con, fan, speaker, model, result)
