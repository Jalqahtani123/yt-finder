from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response

from ..core.deps import Ctx
from ..ops.health import health

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health_check(ctx: Ctx, response: Response) -> dict[str, Any]:
    result = health(ctx)
    if result["status"] == "down":
        response.status_code = 503
    return result
