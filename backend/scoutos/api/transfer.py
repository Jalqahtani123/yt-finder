"""Export everything, import it elsewhere. Importing is also possible while there is no account yet."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from ..core.activity import audit
from ..core.deps import AdminUser, Ctx, Db, admin_user, user_from_cookie
from ..core.security import SESSION_COOKIE, verify_password
from ..db.models import User
from ..ops import transfer
from ..ops.transfer import TransferError
from .auth import has_users

router = APIRouter(prefix="/api/transfer", tags=["transfer"])


class ExportIn(BaseModel):
    password: str = Field(max_length=200)


class ApplyIn(BaseModel):
    token: str = Field(max_length=60)


def _importer(request: Request, ctx: Ctx, db: Db) -> User | None:
    """An administrator, or anyone while there is no account. That is the same rule as for creating the first one."""
    if not has_users(db):
        return None
    user = user_from_cookie(ctx, db, request.cookies.get(SESSION_COOKIE))
    if not user:
        raise HTTPException(401, "Sign in to continue")
    return admin_user(user)


Importer = Annotated[User | None, Depends(_importer)]


@router.get("/status")
def status(ctx: Ctx) -> dict[str, Any]:
    """Lets the page notice that ScoutOS has restarted, and whether the import worked. Shows nothing else."""
    return {"instance": ctx.instance, "last_import": ctx.services.get("last_import")}


@router.post("/export")
def export(body: ExportIn, ctx: Ctx, db: Db, user: AdminUser) -> dict[str, Any]:
    """The file holds the key to every saved credential, so a signed-in browser alone is not enough to get it."""
    key = f"export|{user.id}"
    if ctx.throttle.blocked(key):
        raise HTTPException(429, "Too many attempts. Wait five minutes and try again.")
    if not verify_password(body.password, user.password_hash):
        ctx.throttle.fail(key)
        raise HTTPException(400, "That is not your password")
    ctx.throttle.reset(key)
    audit(db, user, "data.export")
    db.commit()
    try:
        return transfer.export(ctx)
    except TransferError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/export/{token}")
def download(token: str, ctx: Ctx, user: AdminUser) -> FileResponse:
    path = transfer.exported(ctx.settings, token)
    if not path:
        raise HTTPException(404, "This download has expired. Export again")
    return FileResponse(path, media_type="application/zip", filename=path.name, headers={"Cache-Control": "no-store"})


async def _form_file(request: Request, most: int) -> UploadFile:
    """The one file of a form, without taking in more than `most` bytes."""

    async def capped() -> AsyncIterator[bytes]:
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > most + 2**20:  # the form around the file is small
                raise transfer.TooLarge("The file is larger than this server accepts")
            yield chunk

    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise HTTPException(400, "Send the file as a form with one file in it")
    try:
        form = await MultiPartParser(request.headers, capped(), max_files=1, max_fields=5).parse()
    except MultiPartException as exc:
        raise HTTPException(400, "Send the file as a form with one file in it") from exc
    file = next((value for value in form.values() if isinstance(value, UploadFile)), None)
    if not file:
        raise HTTPException(400, "Choose a file first")
    return file


@router.post("/inspect")
async def inspect(request: Request, ctx: Ctx, user: Importer) -> dict[str, Any]:
    """Look into an export before anything is decided. It is never unpacked into the data folder, and nothing here
    changes: to import it, it is uploaded again."""
    try:
        with transfer.uploading():
            file = await _form_file(request, ctx.settings.import_max_mb * 2**20)
            try:
                return await asyncio.to_thread(transfer.inspect, ctx, file.file)
            finally:
                await file.close()
    except transfer.Busy as exc:
        raise HTTPException(409, str(exc)) from exc
    except transfer.TooLarge as exc:
        raise HTTPException(413, str(exc)) from exc
    except TransferError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/import")
async def upload(request: Request, ctx: Ctx, db: Db, user: Importer) -> dict[str, Any]:
    """Check an export sent as the request body. Nothing changes until it is confirmed."""
    db.rollback()
    try:
        with transfer.uploading():
            try:
                path = await transfer.receive(ctx, request.stream())
                bundle = await asyncio.to_thread(transfer.check, ctx, path)
            except BaseException:  # also when the browser goes away in the middle
                transfer.discard(ctx.settings)
                raise
    except transfer.Busy as exc:
        raise HTTPException(409, str(exc)) from exc
    except TransferError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"token": bundle.token, **bundle.summary, "dry_run": ctx.settings.dry_run}


@router.post("/import/apply", status_code=202)
def apply(body: ApplyIn, request: Request, tasks: BackgroundTasks, ctx: Ctx, db: Db, user: Importer) -> dict[str, Any]:
    """Save the current data, then restart with the imported data in its place."""
    if user:
        audit(db, user, "data.import")
        db.commit()
    try:
        saved = transfer.apply(ctx, body.token, occupied=user is not None)
    except TransferError as exc:
        raise HTTPException(409, str(exc)) from exc
    restart = getattr(request.app.state, "restart", None)
    if restart:
        tasks.add_task(restart)
    return {"saved": saved, "instance": ctx.instance, "restarting": bool(restart)}


@router.delete("/import", status_code=204)
def cancel(ctx: Ctx, user: Importer) -> None:
    ctx.services.pop("import", None)
    transfer.discard(ctx.settings)
