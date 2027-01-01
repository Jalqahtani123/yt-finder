"""One search over everything a person might be looking for."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query

from ..core.deps import Viewer
from ..leads.search import KINDS, search

router = APIRouter(prefix="/api", tags=["search"])


@router.get("/search")
def find(
    c: Viewer,
    q: Annotated[str, Query(max_length=100)] = "",
    types: Annotated[str, Query(max_length=60)] = ",".join(KINDS),
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> dict[str, Any]:
    """Up to `limit` of each type: creators, every other lead, notes and drafts that wait to be sent."""
    kinds = [kind.strip() for kind in types.split(",") if kind.strip()]
    if unknown := set(kinds) - set(KINDS):
        raise HTTPException(422, f"There is no type called {sorted(unknown)[0]}")
    return {"items": search(c.db, c.ws, q, kinds, limit)}
