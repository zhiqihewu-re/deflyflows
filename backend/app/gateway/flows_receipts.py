"""Read-only projections for reports receipts. Never infer a task from an output filename."""

import hashlib
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.gateway.flows_documents import Workspace

_DIGEST = re.compile(r"[a-f0-9]{64}")
_STATUSES = {"accepted", "processing", "running", "completed", "failed", "timeout"}
_MAX_RECEIPTS = 100


def _status(value: str) -> str:
    return "accepted" if value == "submitted" else value if value in _STATUSES else "uncertain"


def _count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _outputs(folder: Path, task: str, sandbox: bool, receipt: dict) -> tuple[list[dict], bool]:
    # Only fixed, task-derived basenames. A sandbox or a legacy receipt has
    # no signed-off content digest. It can never establish business findings.
    stem = f"reports-{'sandbox' if sandbox else 'review'}-{task}"
    hashes = receipt.get("output_hashes") or {}
    artifacts, verified = [], False
    for ext in (".json", ".pdf"):
        name = stem + ext
        path = folder / name
        if path.is_symlink() or not path.is_file():
            continue
        size = path.stat().st_size
        if not 0 < size <= 25 * 1024**2:
            continue
        if hashes:
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != hashes.get(name):
                    continue
            if not sandbox and ext == ".json":
                verified = True
        artifacts.append({"name": name, "size": size, "path": f"/mnt/user-data/outputs/{name}"})
    return artifacts, verified


def _project(workspace: Workspace, path: Path, sandbox: bool) -> tuple[dict, str | None]:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("Invalid receipt")
    receipt = json.loads(path.read_text(encoding="utf-8"))
    task = None if receipt.get("pending") else str(UUID(receipt["task_id"]))
    status = _status(receipt.get("status", "accepted")) if task else "uncertain"
    artifacts, verified = _outputs(workspace.outputs, task, sandbox, receipt) if task else ([], False)
    verified = verified and status == "completed"
    names = [name for name in receipt.get("source_names", []) if isinstance(name, str) and 0 < len(name) <= 255 and not any(c in name for c in "/\\:\x00")][:12]
    label = "模拟审查" if sandbox else "报告审查"
    title = names[0] if len(names) == 1 else f"{names[0]} 等 {len(names)} 份资料" if names else label
    result = receipt if verified else {}
    overall = result.get("overall_status")
    issues = result.get("issue_count")
    if isinstance(issues, dict):
        issues = issues.get("total")
    public = {
        "thread_id": workspace.thread_id,
        "task_id": task,
        "title": title,
        "source_names": names,
        "updated_at": datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
        "sandbox": sandbox,
        "status": status,
        "artifacts": artifacts,
        "verified": verified,
        "overall_status": overall if overall in {"pass", "fail", "insufficient_evidence"} else None,
        "issue_count": _count(issues),
        "gap_count": _count(result.get("gap_count")),
        "partial": result.get("partial") if isinstance(result.get("partial"), bool) else None,
    }
    return public, receipt.get("ticket")


def receipts(workspace: Workspace, refresh_id: UUID | None = None) -> tuple[list[dict], bool, dict | None]:
    items, truncated, refresh = [], False, None
    for sandbox in (False, True):
        directory = workspace.db.parent / (".reports-sandbox" if sandbox else ".reports-review")
        if directory.is_symlink():
            truncated = True
            continue
        if not directory.is_dir():
            continue
        for path in directory.iterdir():
            if not _DIGEST.fullmatch(path.name):
                continue
            if len(items) >= _MAX_RECEIPTS:
                truncated = True
                break
            try:
                item, ticket = _project(workspace, path, sandbox)
            except (ValueError, TypeError, AttributeError, KeyError, OSError, RecursionError):
                truncated = True
                continue
            if refresh_id and not sandbox and item["task_id"] == str(refresh_id) and isinstance(ticket, str) and _DIGEST.fullmatch(ticket):
                refresh = {"task_id": item["task_id"], "ticket": ticket, "digest": path.name}
            items.append(item)
    items.sort(key=lambda x: x["updated_at"], reverse=True)
    return items, truncated, refresh


async def progress(owner: str, thread_id: str, target: dict) -> str:
    token = os.getenv("FLOWS_REPORTS_TOKEN", "")
    if os.getenv("FLOWS_ENV") != "dev" or len(token) < 32:
        raise HTTPException(503, "当前环境未启用真实审查进度查询")
    scope = hashlib.sha256(json.dumps([owner, thread_id, target["digest"]]).encode()).hexdigest()
    try:
        async with httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False) as client:
            response = await client.post("http://reports-bridge:8090/review/progress", headers={"X-Flows-Token": token, "X-Flows-Scope": scope}, json={"task_id": target["task_id"], "ticket": target["ticket"], "scope": scope})
            response.raise_for_status()
            payload = response.json()
            if payload["task_id"] != target["task_id"] or payload.get("sandbox") or _status(payload["status"]) == "uncertain":
                raise ValueError()
            return _status(payload["status"])
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
        raise HTTPException(502, "未能核实最新进度，请稍后查询原任务") from None
