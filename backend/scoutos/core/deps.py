"""Request dependencies: context, session user, workspace and role checks."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..context import AppContext
from ..db.models import User, Workspace
from .activity import audit
from .security import SESSION_COOKIE, Role, read_session_token


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def get_db(ctx: Annotated[AppContext, Depends(get_ctx)]) -> Iterator[Session]:
    """Endpoints commit explicitly, so a response is never sent before its data is durable."""
    session = ctx.db.sessions()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


Ctx = Annotated[AppContext, Depends(get_ctx)]
Db = Annotated[Session, Depends(get_db)]


def user_from_cookie(ctx: AppContext, s: Session, cookie: str | None) -> User | None:
    parsed = read_session_token(ctx.crypto, cookie) if cookie else None
    if not parsed:
        return None
    user = s.get(User, parsed[0])
    return user if user and user.is_active and user.session_version == parsed[1] else None


@dataclass
class Current:
    ctx: AppContext
    db: Session
    user: User
    workspace: Workspace
    ip: str | None

    @property
    def ws(self) -> int:
        return self.workspace.id

    def audit(self, action: str, entity_type: str = "", entity_id=None, **detail) -> None:
        audit(self.db, self.user, action, entity_type, entity_id, ip=self.ip, **detail)

    def get[T](self, model: type[T], entity_id: int) -> T:
        """Load a row that belongs to the current workspace, or 404."""
        row = self.db.get(model, entity_id)
        if row is None or row.workspace_id != self.workspace.id:  # type: ignore[attr-defined]
            raise HTTPException(404, "Not found")
        return row


def current_user(request: Request, ctx: Ctx, db: Db) -> User:
    user = user_from_cookie(ctx, db, request.cookies.get(SESSION_COOKIE))
    if not user:
        raise HTTPException(401, "Sign in to continue")
    return user


def require(role: Role):
    def dependency(request: Request, ctx: Ctx, db: Db, user: Annotated[User, Depends(current_user)]) -> Current:
        if Role(user.role).rank < role.rank:
            raise HTTPException(403, f"This needs the {role.value} role")
        workspace = db.get(Workspace, user.workspace_id) if user.workspace_id else None
        if not workspace:
            raise HTTPException(409, "Create a workspace first")
        return Current(ctx, db, user, workspace, request.client.host if request.client else None)

    return dependency


Viewer = Annotated[Current, Depends(require(Role.READ_ONLY))]
Reviewer = Annotated[Current, Depends(require(Role.REVIEWER))]
Admin = Annotated[Current, Depends(require(Role.ADMIN))]


def admin_user(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != Role.ADMIN:
        raise HTTPException(403, "This needs the ADMIN role")
    return user


AdminUser = Annotated[User, Depends(admin_user)]
AnyUser = Annotated[User, Depends(current_user)]
