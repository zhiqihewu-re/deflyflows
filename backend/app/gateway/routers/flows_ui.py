"""Defly Flows session-only editor and read-only workspace index.

Only explicit, owner-scoped progress refreshes may contact the read-only bridge endpoint.
"""

import asyncio
import logging
import os
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.gateway.authz import require_permission
from app.gateway.deps import get_run_store, get_thread_store
from app.gateway.flows_documents import Mutation, Workspace
from app.gateway.flows_receipts import progress, receipts
from app.gateway.persistent_writes import run_drained_write
from app.gateway.routers.artifacts import reserve_artifact_write
from app.gateway.routers.auth import require_session_source
from deerflow.runtime import ConflictError
from deerflow.uploads.manager import list_files_in_dir
from deerflow.utils.thread_id import ThreadId
from deerflow.utils.time import coerce_iso

router = APIRouter(prefix="/api/flows-ui", tags=["flows-ui"])
logger = logging.getLogger(__name__)


def _owner(request: Request, response: Response) -> str:
    response.headers["Cache-Control"] = "private, no-store"
    require_session_source(request)
    if os.getenv("FLOWS_UI_ENABLED", "1").strip().lower() not in ("1", "true", "on"):
        raise HTTPException(404, "业务工作区未启用")
    return str(request.state.auth.require_user().id)


def _failed(exc: Exception) -> HTTPException:
    logger.error("Flows workspace unavailable (%s)", type(exc).__name__)
    return HTTPException(503, "工作区暂不可用，请稍后重试")


def _load(thread_id: str, owner: str, document_id: UUID | None = None) -> list[dict]:
    return Workspace(thread_id, owner).documents(document_id)


@router.get("/documents")
@require_permission("threads", "read", owner_check=True, require_existing=True)
async def documents(request: Request, response: Response, thread_id: ThreadId) -> dict:
    owner = _owner(request, response)
    try:
        items = await asyncio.to_thread(_load, thread_id, owner)
    except HTTPException:
        raise
    except Exception as exc:
        raise _failed(exc) from None
    return {"documents": sorted(items, key=lambda d: d["updated_at"], reverse=True)}


@router.get("/documents/{document_id}")
@require_permission("threads", "read", owner_check=True, require_existing=True)
async def history(request: Request, response: Response, thread_id: ThreadId, document_id: UUID) -> dict:
    owner = _owner(request, response)
    try:
        items = await asyncio.to_thread(_load, thread_id, owner, document_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise _failed(exc) from None
    if not items:
        raise HTTPException(404, "找不到文稿")
    return {"document": items[0], "history": items}


def _save(body: Mutation, owner: str) -> dict:
    return Workspace(body.thread_id, owner).save(body)


@router.post("/documents")
@require_permission("threads", "write")
@require_permission("threads", "read")
async def save(request: Request, response: Response, body: Mutation) -> dict:
    owner = _owner(request, response)
    store = get_thread_store(request)
    if not await store.check_access(body.thread_id, owner, require_existing=True):
        raise HTTPException(404, "找不到会话")
    try:
        async with reserve_artifact_write(request, body.thread_id, user_id=owner):
            if not await store.check_access(body.thread_id, owner, require_existing=True):
                raise HTTPException(404, "找不到会话")
            return await run_drained_write("Save Flows document", _save, (HTTPException,), body, owner)
    except ConflictError:
        raise HTTPException(409, "会话正在运行，请在结束后保存") from None
    except HTTPException:
        raise
    except Exception as exc:
        raise _failed(exc) from None


def _with_attention(review: dict) -> dict:
    """Available outputs alone can never settle the business review."""
    settled = review["status"] == "completed" and review["verified"] and review["overall_status"] in ("pass", "fail") and review["partial"] is False and review["gap_count"] == 0 and len(review["artifacts"]) == 2
    return {**review, "needs_attention": not review["sandbox"] and not settled}


def _inventory(thread_ids: list[str], owner: str, include_reviews: bool) -> tuple[list[dict], list[dict], list[dict], bool]:
    reviews = []
    files = []
    docs = []
    partial = False
    for thread_id in thread_ids:
        try:
            workspace = Workspace(thread_id, owner)
            for doc in workspace.documents():
                docs.append({key: doc[key] for key in ("id", "thread_id", "kind", "title", "revision", "updated_at", "status")})
            if include_reviews:
                projected, cut, _ = receipts(workspace)
                partial = partial or cut
                reviews.extend(_with_attention(item) for item in projected)
            for kind, directory in (("uploads", workspace.uploads), ("outputs", workspace.outputs)):
                entries = list_files_in_dir(directory)["files"]
                if len(entries) > 200:
                    partial = True
                for item in entries[:200]:
                    name = item["filename"]
                    files.append(dict(thread_id=thread_id, name=name, path=f"/mnt/user-data/{kind}/{name}", size=item["size"], updated_at=datetime.fromtimestamp(item["modified"], UTC).isoformat()))
        except Exception as exc:
            # A legacy thread, unreadable file or inaccessible directory must
            # not hide other work or be reported as an empty workspace.
            logger.warning("Skipping incomplete Flows inventory (%s)", type(exc).__name__)
            partial = True
    files.sort(key=lambda file: file["updated_at"], reverse=True)
    docs.sort(key=lambda doc: doc["updated_at"], reverse=True)
    reviews.sort(key=lambda review: review["updated_at"], reverse=True)
    return docs, files, reviews, partial


@router.get("/index")
@require_permission("threads", "read")
async def index(request: Request, response: Response, offset: int = Query(0, ge=0, le=2**31 - 1), limit: int = Query(40, ge=1, le=100)) -> dict:
    owner = _owner(request, response)
    rows = await get_thread_store(request).search(archived=False, exclude_managed_workers=True, user_id=owner, offset=offset, limit=limit + 1)
    titles = {}
    for row in rows[:limit]:
        title = row.get("display_name") or (row.get("metadata") or {}).get("title")
        titles[row["thread_id"]] = title if isinstance(title, str) and title else "未命名对话"
    runs = []
    docs, files, reviews, partial = await asyncio.to_thread(_inventory, list(titles), owner, request.state.auth.has_permission("runs", "read"))
    if titles and request.state.auth.has_permission("runs", "read"):
        try:
            statuses = await get_run_store(request).latest_statuses(list(titles), user_id=owner)
            for thread_id, latest in statuses.items():
                if thread_id in titles and latest.run_id:
                    runs.append(dict(thread_id=thread_id, run_id=latest.run_id, title=titles[thread_id], status=latest.execution_status() or latest.status, updated_at=coerce_iso(latest.execution_created_at or "")))
        except Exception as exc:
            logger.warning("Could not load Flows run statuses (%s)", type(exc).__name__)
            partial = True
    return {"documents": docs, "runs": runs, "reviews": reviews, "files": files, "partial": partial, "next_offset": offset + limit if len(rows) > limit else None}


@router.get("/reviews")
@require_permission("threads", "read", owner_check=True, require_existing=True)
@require_permission("runs", "read")
async def review_receipts(request: Request, response: Response, thread_id: ThreadId, refresh: bool = False, task_id: UUID | None = None) -> dict:
    owner = _owner(request, response)
    if refresh and not task_id:
        raise HTTPException(422, "请选择要查询的真实任务")
    try:
        items, partial, target = await asyncio.to_thread(lambda: receipts(Workspace(thread_id, owner), task_id))
    except HTTPException:
        raise
    except Exception as exc:
        raise _failed(exc) from None
    if refresh:
        if target is None:
            raise HTTPException(404, "找不到当前会话的真实审查任务")
        state = await progress(owner, thread_id, target)
        for item in items:
            if item["task_id"] == str(task_id) and not item["sandbox"]:
                item["status"] = state
                if state != "completed":
                    item.update(verified=False, overall_status=None, partial=None, issue_count=None, gap_count=None)
    return {"reviews": [_with_attention(item) for item in items], "partial": partial}
