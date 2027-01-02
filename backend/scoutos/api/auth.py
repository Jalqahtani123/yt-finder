from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..core import recovery
from ..core.activity import audit
from ..core.clock import iso, utcnow
from ..core.deps import AdminUser, AnyUser, Ctx, Db, user_from_cookie
from ..core.security import (
    SESSION_COOKIE,
    SESSION_TTL,
    Role,
    create_session_token,
    hash_password,
    verify_password,
)
from ..db.models import User, Workspace

router = APIRouter(prefix="/api/auth", tags=["auth"])
Username = Annotated[str, Field(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9_.-]+$")]
Password = Annotated[str, Field(min_length=10, max_length=200)]


class Credentials(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=200)


class NewAccount(BaseModel):
    username: Username
    password: Password


class NewUser(NewAccount):
    role: Role = Role.REVIEWER


class UserPatch(BaseModel):
    role: Role | None = None
    is_active: bool | None = None
    password: Password | None = None


class ResetRequest(BaseModel):
    username: str = Field("", max_length=60)


class Reset(ResetRequest):
    code: str = Field(max_length=60)
    password: Password


class PasswordChange(BaseModel):
    current_password: str
    new_password: Password


def user_out(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "is_active": user.is_active,
        "workspace_id": user.workspace_id,
        "last_login_at": iso(user.last_login_at),
        "created_at": iso(user.created_at),
    }


def sign_in(ctx, response: Response, user: User) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        create_session_token(ctx.crypto, user.id, user.session_version),
        max_age=SESSION_TTL,
        httponly=True,
        samesite="lax",
        secure=ctx.settings.cookie_secure or ctx.settings.public_base_url.startswith("https://"),
        path="/",
    )


def has_users(s) -> bool:
    return bool(s.scalar(select(func.count(User.id))))


def create_first_admin(ctx, db, response: Response, username: str, password: str) -> User:
    """Only the very first account can be created without signing in."""
    if has_users(db):
        raise HTTPException(409, "This instance already has an owner. Sign in instead.")
    user = User(username=username, password_hash=hash_password(password), role=Role.ADMIN, last_login_at=utcnow())
    db.add(user)
    db.flush()
    audit(db, user, "auth.setup", "user", user.id)
    sign_in(ctx, response, user)
    return user


@router.get("/state")
def state(request: Request, ctx: Ctx, db: Db) -> dict[str, Any]:
    user = user_from_cookie(ctx, db, request.cookies.get(SESSION_COOKIE))
    workspace = db.get(Workspace, user.workspace_id) if user and user.workspace_id else None
    return {
        "needs_setup": not has_users(db),
        "user": user_out(user) if user else None,
        "needs_onboarding": bool(user and not (workspace and workspace.onboarded)),
        "dry_run": ctx.settings.dry_run,
    }


@router.post("/setup", status_code=201)
def setup(body: NewAccount, response: Response, ctx: Ctx, db: Db) -> dict[str, Any]:
    user = create_first_admin(ctx, db, response, body.username, body.password)
    db.commit()
    return user_out(user)


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, ctx: Ctx, db: Db) -> dict[str, Any]:
    ip = request.client.host if request.client else "unknown"
    key = f"{ip}|{body.username.lower()}"
    if ctx.throttle.blocked(key):
        raise HTTPException(429, "Too many attempts. Wait five minutes and try again.")
    user = db.scalar(select(User).where(func.lower(User.username) == body.username.lower()))
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        ctx.throttle.fail(key)
        audit(db, None, "auth.failed", "user", body.username, ip=ip)
        db.commit()
        raise HTTPException(401, "Wrong username or password")
    ctx.throttle.reset(key)
    user.last_login_at = utcnow()
    if not user.workspace_id:
        user.workspace_id = db.scalar(select(Workspace.id).order_by(Workspace.id))
    audit(db, user, "auth.login", "user", user.id, ip=ip)
    db.commit()
    sign_in(ctx, response, user)
    return user_out(user)


@router.post("/reset/request", status_code=202)
def request_reset(body: ResetRequest, request: Request, ctx: Ctx, db: Db) -> dict[str, Any]:
    """Write a one-time code to the data folder. The answer is the same whether or not the account exists."""
    try:
        recovery.request(ctx, db, body.username, request.client.host if request.client else None)
    except recovery.RecoveryError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"file": recovery.FILE, "folder": recovery.folder_hint(ctx), "minutes": recovery.MINUTES}


@router.post("/reset")
def reset_password(body: Reset, request: Request, response: Response, ctx: Ctx, db: Db) -> dict[str, Any]:
    ip = request.client.host if request.client else "unknown"
    key = f"{ip}|reset code"
    if ctx.throttle.blocked(key):
        raise HTTPException(429, "Too many attempts. Wait five minutes and try again.")
    try:
        user = recovery.reset(ctx, db, body.code, body.password, body.username, ip)
    except recovery.RecoveryError as exc:
        ctx.throttle.fail(key)
        raise HTTPException(400, str(exc)) from exc
    ctx.throttle.reset(key)
    ctx.throttle.reset(f"{ip}|{user.username.lower()}")
    sign_in(ctx, response, user)
    return user_out(user)


@router.post("/logout", status_code=204)
def logout(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.post("/password", status_code=204)
def change_password(body: PasswordChange, response: Response, ctx: Ctx, db: Db, user: AnyUser) -> None:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Your current password is wrong")
    user.password_hash = hash_password(body.new_password)
    user.session_version += 1  # signs out every other device
    audit(db, user, "auth.password_changed", "user", user.id)
    db.commit()
    sign_in(ctx, response, user)


@router.get("/users")
def list_users(db: Db, _: AdminUser) -> list[dict[str, Any]]:
    return [user_out(u) for u in db.scalars(select(User).order_by(User.id))]


@router.post("/users", status_code=201)
def create_user(body: NewUser, db: Db, admin: AdminUser) -> dict[str, Any]:
    user = User(
        username=body.username,
        password_hash=hash_password(body.password),
        role=body.role,
        workspace_id=admin.workspace_id,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "That username is taken") from exc
    audit(db, admin, "user.create", "user", user.id, role=body.role)
    db.commit()
    return user_out(user)


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, db: Db, admin: AdminUser) -> dict[str, Any]:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Not found")
    loses_admin = user.role == Role.ADMIN and (body.is_active is False or body.role not in (None, Role.ADMIN))
    others = db.scalar(select(func.count(User.id)).where(User.role == Role.ADMIN, User.is_active, User.id != user.id))
    if loses_admin and not others:
        raise HTTPException(409, "Keep at least one active admin")
    before = {"role": user.role, "is_active": user.is_active}
    if body.role:
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.password:
        user.password_hash = hash_password(body.password)
    user.session_version += 1
    audit(db, admin, "user.update", "user", user.id, name=user.username, password_changed=bool(body.password),
          role=user.role, is_active=user.is_active, was={k: v for k, v in before.items() if v != getattr(user, k)})  # fmt: skip
    db.commit()
    return user_out(user)
