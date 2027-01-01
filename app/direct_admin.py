"""Portal routes of the 「真人聊天」 tab: the switch, the test accounts and the limits. What people write is not shown here."""
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import accounts, direct_settings as chat
from .access import audit


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StageForm(Form):
    stage: str = Field(max_length=20)


class TesterForm(Form):
    username: str = Field(max_length=40)


def register(application, *, base, db, current_admin):
    base += "/api/direct"

    def overview(con) -> dict:
        return {"stage": chat.stage(con), "testers": chat.testers(con), "limits": chat.limits(con).model_dump()}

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

    @application.put(base + "/limits", include_in_schema=False)
    def put_limits(payload: chat.Limits, request: Request):
        return change(request, "direct_limits", "", lambda con: chat.set_limits(con, payload))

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
