"""「AI 分身」 conversation: what happens when a fan writes, or asks for another reply.

Template: every path goes rules -> model -> rules (`_generate`), and only what passed is kept.
The database is never held open while waiting for the model.
"""
from dataclasses import dataclass
import json

from . import companion, companion_fans as fans, companion_memory as memory, companion_rules as rules
from .chat_model import Filtered

MAX_MESSAGE = 300   # characters, for both sides
SUBJECT = 3         # how many of the latest messages decide what is being talked about


class Gone(Exception):
    """What this reply belonged to was changed or erased while the model was answering."""


@dataclass(frozen=True)
class Speaker:
    """Whose AI version is talking: her saved persona and her page."""
    persona: dict
    version: int
    page: dict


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
    talk = "\n".join(m["content"] for m in said[-SUBJECT:])
    system = companion.prompt(speaker.persona, speaker.page, talk, notes)
    try:
        text = await model.answer([{"role": "system", "content": system}, *_turns(said)])
    except Filtered:
        return {"reply": rules.SEXUAL_REPLY, "guard": "provider"}
    guard, text = rules.after(text, speaker.page) or (None, text)
    return {"reply": text[:MAX_MESSAGE], "guard": guard}


def _check_same(con, before):
    """An answer based on memory that was corrected or erased meanwhile could bring the old detail back."""
    fan = fans.get(con, before["id"])
    if not fan or fan["revision"] != before["revision"]:
        raise Gone


def _keep(con, fan, speaker, model, result) -> dict:
    return {**result, "id": fans.say(con, fan["id"], "assistant", result["reply"], model.name, speaker.version)}


async def answer(db, model, speaker, fan, text) -> dict:
    """{reply, guard, id}. An exchange a rule stopped is not kept, so it has no id."""
    stopped = rules.before(text, rules.name_of(speaker.page), fan["underage"])
    if stopped:
        if stopped[0] == "minor":
            with db.transaction() as con:
                fans.mark_underage(con, fan["id"])
        return {"guard": stopped[0], "reply": stopped[1], "id": None}
    with db.connection() as con:
        said, notes = memory.recent(con, fan), memory.notes(con, fan)
    result = await _generate(model, speaker, [*said, {"role": "user", "content": text}], notes)
    if result["guard"]:
        return {**result, "id": None}
    with db.transaction() as con:
        _check_same(con, fan)
        fans.say(con, fan["id"], "user", text)
        return _keep(con, fan, speaker, model, result)


async def another(db, model, speaker, fan) -> dict | None:
    """A different answer in place of the last one, which stays if this fails or breaks a rule. None: nothing to replace."""
    with db.connection() as con:
        said, notes = memory.recent(con, fan), memory.notes(con, fan)
    if len(said) < 2 or said[-1]["role"] != "assistant" or said[-2]["role"] != "user":
        return None
    *said, old = said
    stopped = rules.before(said[-1]["content"], rules.name_of(speaker.page), fan["underage"])
    if stopped:
        return {"guard": stopped[0], "reply": stopped[1], "id": None}
    note = "【粉丝想换一个回复。下面这条已经说过，换个角度，不要重复】\n" + json.dumps(old["content"], ensure_ascii=False)
    result = await _generate(model, speaker, said, [*notes, note])
    if result["guard"]:
        return {**result, "id": None}
    with db.transaction() as con:
        _check_same(con, fan)
        if not fans.unsay(con, old["id"]):
            raise Gone
        return _keep(con, fan, speaker, model, result)
