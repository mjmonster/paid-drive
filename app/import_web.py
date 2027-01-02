"""The addresses an agent uses with the import key (app/imports.py)."""
import asyncio

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import gallery, imports, page as pages
from .access import audit

BASE = "/api/import"


class ArticleForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(max_length=1000)
    account: str = Field(min_length=1, max_length=60)
    rights: str = Field(max_length=10)
    text: str = Field(max_length=pages.RICH)
    pictures: list[str] = Field(max_length=gallery.MOST)
    publish_at: int = Field(gt=0, lt=pages.LAST_MOMENT)


def register(application, *, db, limit):
    def check(request):
        kind, _, key = request.headers.get("authorization", "").partition(" ")
        with db.connection() as con:
            if kind != "Bearer" or not imports.opens(con, key.strip()):
                raise HTTPException(401, "导入密钥不正确，或已停用。请在后台「新版」里重新生成。")

    @application.get(BASE + "/posts", include_in_schema=False)
    def planned(request: Request):
        check(request)
        with db.connection() as con:
            return {"posts": imports.planned(con)}

    @application.post(BASE + "/pictures", include_in_schema=False)
    async def upload(request: Request):
        check(request)
        limit("import-pictures", 300, 3600)
        return {"id": await asyncio.to_thread(pages.keep_picture, db, gallery.NOBODY, "public", await request.body())}

    @application.post(BASE + "/posts", include_in_schema=False)
    def add(payload: ArticleForm, request: Request):
        check(request)
        with db.transaction() as con:
            try:
                post_id = imports.add(con, **payload.model_dump())
            except imports.Taken:
                raise HTTPException(409, "这篇文章已经导入过了。") from None
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            audit(con, "gallery_imported", post_id)
        return {"id": post_id, "publish_at": payload.publish_at}
