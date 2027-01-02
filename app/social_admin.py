"""Portal routes of the 「新版」 tab: the new app's switch, its texts, pictures published for an uploader, and the older posts without one."""
import asyncio
import uuid

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import account_words, backgrounds, creators, gallery, imports, page as pages, social_stats, social_top, social_words as words
from .access import audit, now
from .companion_rules import plain


EVERY_TEXT = words.TEXTS + words.PORTAL_TEXTS


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StageForm(Form):
    stage: str = Field(max_length=20)


class WordsForm(Form):
    words: dict[str, str]


class TopForm(Form):
    creators: list[str] = Field(max_length=200)
    posts: int


class HiddenForm(Form):
    on: bool


class AssignForm(Form):
    creator_id: str = Field(max_length=100)


class DecisionForm(Form):
    ok: bool


class GalleryForm(Form):
    text: str = Field(max_length=pages.RICH)
    pictures: list[str] = Field(max_length=gallery.MOST)
    publish_at: int | None = Field(default=None, gt=0, lt=pages.LAST_MOMENT)


class PublishForm(GalleryForm):
    creator_id: str = Field(max_length=100)


def register(application, *, base, mode, db, catalog, current_admin, limit):
    base += "/api/social"

    def imported(con, names) -> list:
        return [{**post, "text": plain(post["text"]), "name": names.get(post["creator_id"], post["creator_id"])} for post in imports.on_pages(con)]

    def overview(con) -> dict:
        key, names = words.preview_key(con), {c["id"]: c["name"] for c in creators.names(con)}
        return {"stage": words.stage(con), "accounts_open": account_words.is_open(con), "preview": f"/?preview={key}" if key else None, "import_key_at": imports.key_made_at(con), "words": words.load(con, EVERY_TEXT),
                "top": social_top.chosen(con, mode), "top_most": {"creators": social_top.MOST_UPLOADERS, "posts": social_top.MOST_POSTS},
                "imported": imported(con, names),
                "uploaders": [{"id": c["id"], "name": c["name"]} for c in creators.public(con, mode)],
                "backgrounds": [{**waiting, "name": names.get(waiting["creator_id"], waiting["creator_id"])} for waiting in backgrounds.waiting(con)],
                "fields": [{"name": t.name, "group": t.group, "label": t.label, "usual": t.usual, "longest": t.longest} for t in EVERY_TEXT]}

    def change(request, event, reference, work, answer=overview):
        """One change in one transaction, with who made it. ``work`` answers False when there was nothing to change."""
        session = current_admin(request, write=True)
        with db.transaction() as con:
            try:
                if work(con) is False:
                    raise HTTPException(404, "没有找到，可能已经变了，请刷新。")
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            audit(con, event, f"{reference} by {session['username']}")
            return answer(con)

    @application.get(base, include_in_schema=False)
    def get_social(request: Request):
        current_admin(request)
        with db.connection() as con:
            return overview(con)

    @application.put(base + "/stage", include_in_schema=False)
    def put_stage(payload: StageForm, request: Request):
        return change(request, "social_stage", payload.stage, lambda con: words.switch(con, payload.stage))

    @application.put(base + "/words", include_in_schema=False)
    def put_words(payload: WordsForm, request: Request):
        return change(request, "social_words", "", lambda con: words.store(con, payload.words))

    @application.put(base + "/top", include_in_schema=False)
    def put_top(payload: TopForm, request: Request):
        return change(request, "social_top", ",".join(payload.creators), lambda con: social_top.choose(con, mode, payload.creators, payload.posts))

    @application.put(base + "/backgrounds/{creator_id}", include_in_schema=False)
    def decide_background(creator_id: str, payload: DecisionForm, request: Request):
        return change(request, "background_" + ("agreed" if payload.ok else "refused"), creator_id, lambda con: backgrounds.decide(con, creator_id, payload.ok))

    @application.post(base + "/import-key", include_in_schema=False)
    def new_import_key(request: Request):
        made = []
        answer = change(request, "import_key_made", "", lambda con: made.append(imports.new_key(con)))
        return {**answer, "key": made[0]}

    @application.delete(base + "/import-key", include_in_schema=False)
    def end_import_key(request: Request):
        return change(request, "import_key_ended", "", imports.end_key)

    # ---- publishing for an uploader, and the posts without one ------------------------------------------------------
    def hers(con, creator_id) -> dict:
        if creator_id not in {c["id"] for c in creators.public(con, mode)}:
            raise ValueError("请选择一位UP主。选过还看到这句话，说明她现在不公开，请刷新页面。")
        return catalog.get(creator_id)

    def posts(con) -> dict:
        return {"posts": gallery.listing(con), "now": now()}

    @application.get(base + "/gallery", include_in_schema=False)
    def get_gallery(request: Request):
        current_admin(request)
        with db.connection() as con:
            return posts(con)

    @application.post(base + "/gallery", include_in_schema=False)
    def publish_post(payload: PublishForm, request: Request):
        """Every new post belongs to an uploader; this tab lists only the older ones without."""
        return change(request, "post_added", payload.creator_id, lambda con: gallery.publish(con, hers(con, payload.creator_id), payload.text, payload.pictures, payload.publish_at), posts)

    @application.put(base + "/gallery/{post_id}/hidden", include_in_schema=False)
    def hide_post(post_id: str, payload: HiddenForm, request: Request):
        return change(request, "gallery_hidden" if payload.on else "gallery_shown", post_id, lambda con: gallery.hide(con, post_id, payload.on), posts)

    @application.put(base + "/gallery/{post_id}", include_in_schema=False)
    def change_post(post_id: str, payload: GalleryForm, request: Request):
        return change(request, "gallery_changed", post_id, lambda con: gallery.change(con, post_id, payload.text, payload.pictures, payload.publish_at), posts)

    @application.delete(base + "/gallery/{post_id}", include_in_schema=False)
    def remove_post(post_id: str, request: Request):
        return change(request, "gallery_removed", post_id, lambda con: gallery.remove(con, post_id), posts)

    @application.post(base + "/gallery/{post_id}/assign", include_in_schema=False)
    def assign_post(post_id: str, payload: AssignForm, request: Request):
        """From now on it is edited and deleted on her page."""
        def assign(con):
            if not imports.assign(con, post_id, hers(con, payload.creator_id)):
                return False
            social_stats.assigned(con, post_id, payload.creator_id)
        return change(request, "gallery_assigned", f"{post_id} to {payload.creator_id}", assign,
                      lambda con: {**posts(con), "imported": imported(con, {c["id"]: c["name"] for c in creators.names(con)})})

    @application.post(base + "/pictures", include_in_schema=False)
    async def upload(request: Request):
        current_admin(request, write=True)
        limit("admin-upload:" + (request.client.host if request.client else "unknown"), 120, 3600)
        media_id = await asyncio.to_thread(pages.keep_picture, db, gallery.NOBODY, "public", await request.body())
        return {"id": media_id, "src": f"/page-media/{media_id}"}
