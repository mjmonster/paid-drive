"""Portal routes of the 「真人聊天」 tab: the switch, the test accounts and the limits. What people write is not shown here."""
from typing import Annotated

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from . import accounts, creators, direct_cases as cases, direct_messages as messages, direct_people as people, direct_refusals as refusals, direct_settings as chat, direct_terms as terms, phones, subscriptions
from .access import audit


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StageForm(Form):
    stage: str = Field(max_length=20)


class Switch(Form):
    on: bool


class BannedForm(Form):
    words: str = Field(max_length=5000)


class MuteForm(Form):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]   # they will read it


class RemoveForm(Form):
    message_id: int = Field(ge=1, lt=2**63)


class TesterForm(Form):
    username: str = Field(max_length=40)


def register(application, *, base, settings, db, current_admin):
    base += "/api/direct"

    def overview(con) -> dict:
        names, plans = {c["id"]: c["name"] for c in creators.names(con)}, subscriptions.plans(con)
        return {"stage": chat.stage(con), "phones_open": phones.stage(con) == "on", "testers": chat.testers(con), "limits": chat.limits(con).model_dump(),
                "terms": {"id": terms.fingerprint(terms.load(con)), **terms.load(con).model_dump()}, "fields": terms.FIELDS,
                "uploaders": [{"id": c["id"], "name": c["name"], "on": chat.set_on(con, c["id"]), "chat_on": creators.chat_on(con, c["id"]), "answering": chat.answering(con, c["id"]), **messages.figures(con, c["id"]),
                               "subscribers": subscriptions.holders(con, settings.app_mode, subscriptions.PERSON, c["id"]),
                               "plans": sum(subscriptions.PERSON in p["features"] and p["on_sale"] and p["creator_id"] in (None, c["id"]) for p in plans)}
                              for c in creators.names(con) if creators.status(con, c["id"]) != "removed"],
                "banned": chat.banned(con), "people": people.restricted(con), "blocked": refusals.listing(con), "cases": [{**case, "uploader": names.get(case["creator_id"])} for case in cases.listing(con)]}

    def change(request, event, reference, work):
        """One change in one transaction, with who made it. ``work`` answers False when there was nothing to change."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            try:
                if work(con) is False:
                    raise HTTPException(404, "没有找到，可能已经变了，请刷新。")
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            audit(con, event, f"{reference} by {session['username']}")
            return overview(con)

    @application.get(base, include_in_schema=False)
    def get_direct(request: Request):
        current_admin(request)
        with db.connection() as con:
            return overview(con)

    @application.put(base + "/stage", include_in_schema=False)
    def put_stage(payload: StageForm, request: Request):
        return change(request, "direct_stage", payload.stage, lambda con: chat.switch(con, payload.stage))

    @application.put(base + "/uploaders/{creator_id}", include_in_schema=False)
    def switch_uploader(creator_id: str, payload: Switch, request: Request):
        """Her chat, for who has a plan with it. Off: what was said can still be read."""
        def switch(con):
            if creators.status(con, creator_id) in (None, "removed"):
                return False
            chat.switch_uploader(con, creator_id, payload.on)
        return change(request, "direct_uploader_on" if payload.on else "direct_uploader_off", creator_id, switch)

    @application.put(base + "/limits", include_in_schema=False)
    def put_limits(payload: chat.Limits, request: Request):
        return change(request, "direct_limits", "", lambda con: chat.set_limits(con, payload))

    @application.put(base + "/banned", include_in_schema=False)
    def put_banned(payload: BannedForm, request: Request):
        return change(request, "direct_banned", "", lambda con: chat.set_banned(con, payload.words))

    @application.put(base + "/terms", include_in_schema=False)
    def put_terms(payload: terms.DirectTerms, request: Request):
        """Everyone is asked again when a word changed."""
        return change(request, "direct_terms", "", lambda con: terms.store(con, payload))

    @application.post(base + "/testers", include_in_schema=False)
    def add_tester(payload: TesterForm, request: Request):
        def add(con):
            user = accounts.named(con, payload.username)
            if not user:
                raise HTTPException(404, "没有这个用户名的账号。")
            chat.add_tester(con, user["id"])
        return change(request, "direct_tester_added", payload.username.strip(), add)

    @application.delete(base + "/testers/{user_id}", include_in_schema=False)
    def remove_tester(user_id: str, request: Request):
        return change(request, "direct_tester_removed", user_id, lambda con: chat.remove_tester(con, user_id))

    # ---- what has to be looked at ---------------------------------------------------------------
    def known(con, user_id) -> str:
        if not accounts.get(con, user_id):
            raise HTTPException(404, "没有找到这个用户。")
        return user_id

    def case_of(con, case_id) -> dict:
        found = cases.get(con, case_id)
        if not found:
            raise HTTPException(404, "没有找到，可能已经处理过了，请刷新。")
        return found

    @application.post(base + "/cases/{case_id}/look", include_in_schema=False)
    def look_at_case(case_id: str, request: Request):
        """The only way the portal shows what people wrote. A POST, because every look is written down."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            found = cases.look(con, case_of(con, case_id))
            audit(con, "direct_case_looked", f"{case_id} by {session['username']}")
            return {"messages": found}

    @application.post(base + "/cases/{case_id}/remove", include_in_schema=False)
    def remove_message(case_id: str, payload: RemoveForm, request: Request):
        admin = current_admin(request, write=True)["username"]

        def remove(con):
            return messages.holds(con, case_of(con, case_id)["conversation_id"], payload.message_id) and messages.remove(con, payload.message_id, admin)
        return change(request, "direct_message_removed", f"{payload.message_id} in {case_id}", remove)

    @application.post(base + "/cases/{case_id}/close", include_in_schema=False)
    def close_case(case_id: str, request: Request):
        admin = current_admin(request, write=True)["username"]
        return change(request, "direct_case_closed", case_id, lambda con: cases.close(con, case_id, admin))

    @application.post(base + "/people/{user_id}/mute", include_in_schema=False)
    def mute(user_id: str, payload: MuteForm, request: Request):
        """They read on, and write to nobody, until this is taken back."""
        admin = current_admin(request, write=True)["username"]
        return change(request, "direct_muted", user_id, lambda con: people.mute(con, known(con, user_id), payload.reason, admin))

    @application.delete(base + "/people/{user_id}/mute", include_in_schema=False)
    def unmute(user_id: str, request: Request):
        return change(request, "direct_unmuted", user_id, lambda con: people.mute(con, known(con, user_id), None, None))

    @application.post(base + "/people/{user_id}/adult", include_in_schema=False)
    def undo_minor(user_id: str, request: Request):
        """It was a mistake. What the AI chat knows is not changed here."""
        return change(request, "direct_minor_undone", user_id, lambda con: people.set_minor(con, known(con, user_id), False))
