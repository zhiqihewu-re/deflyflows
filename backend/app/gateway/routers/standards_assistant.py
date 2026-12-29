"""Read-only standards trial, with the same owner gate as workspace documents."""

import asyncio
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.flows.apps.standards_assistant import lookup
from app.flows.detection.retrieval import Query
from app.gateway.authz import require_permission
from app.gateway.routers.auth import require_session_source
from deerflow.utils.thread_id import ThreadId

router = APIRouter(prefix="/api/flows-ui/standards", tags=["standards_assistant"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=500)
    day: date
    purpose: Literal["进场", "型式", "出厂"]
    material: Literal["水泥", "粉煤灰"]
    standard: str = Field(default="", max_length=80)
    role: str = Field(default="", max_length=32)
    location: str = Field(default="", max_length=80)
    row: str = Field(default="", max_length=80)
    column: str = Field(default="", max_length=80)
    snapshot_id: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")


class Expansion(Input):
    evidence_id: str = Field(pattern="^[0-9a-f]{64}$")


async def execute(request, response, thread_id, body):
    response.headers["Cache-Control"] = "private, no-store"
    require_session_source(request)
    owner = str(request.state.auth.require_user().id)
    q = Query(**body.model_dump(exclude={"snapshot_id", "evidence_id"}))
    try:
        return await asyncio.to_thread(lookup, owner, thread_id, q, body.snapshot_id, getattr(body, "evidence_id", None))
    except PermissionError:
        raise HTTPException(403, "forbidden") from None
    except Exception:
        raise HTTPException(503, "unavailable") from None


@router.post("/search")
@require_permission("threads", "read", owner_check=True, require_existing=True)
async def search(request: Request, response: Response, thread_id: ThreadId, body: Input) -> dict:
    return await execute(request, response, thread_id, body)


@router.post("/expand")
@require_permission("threads", "read", owner_check=True, require_existing=True)
async def expand(request: Request, response: Response, thread_id: ThreadId, body: Expansion) -> dict:
    return await execute(request, response, thread_id, body)
