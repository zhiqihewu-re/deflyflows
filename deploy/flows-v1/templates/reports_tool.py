"""Authenticated thread file handoff for the native DeerFlow reports subagent."""
import asyncio
import base64
import hashlib
import json
import os
import uuid
from pathlib import Path

import httpx
from langchain_core.tools import tool
from deerflow.config.paths import get_paths
from deerflow.runtime.user_context import resolve_runtime_owner
from deerflow.tools.types import Runtime

PREFIX = "/mnt/user-data/uploads/"
NOTICE = "仅为 reports 开发沙箱模拟结果，未实际审查原件，不可作为检测结论。沙箱不生成标注原件。"
locks = [asyncio.Lock() for _ in range(32)]


def read_upload(folder, filename):
    name = filename.removeprefix(PREFIX)
    if not name.lower().endswith(".pdf") or any(c in name for c in "/\\:\x00") or name.startswith("."):
        raise ValueError()
    source = folder / name
    if source.is_symlink() or not source.is_file() or source.resolve().parent != folder.resolve():
        raise ValueError()
    if source.stat().st_size > 25 * 1024**2:
        raise ValueError()
    data = source.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise ValueError()
    return data


def publish(folder, payload, digest):
    task = str(uuid.UUID(payload["task_id"]))
    result = payload["result"]
    pdf = base64.b64decode(payload["pdf"], validate=True)
    if payload["sandbox"] is not True or result["task_id"] != task or not pdf.startswith(b"%PDF-"):
        raise ValueError()
    folder.mkdir(exist_ok=True, parents=True)
    if folder.is_symlink():
        raise ValueError()
    stem = "reports-sandbox-" + task
    receipt = dict(notice=NOTICE, sandbox=True, task_id=task, source_sha256=digest, simulated_result=result)
    for suffix, data in [(".pdf", pdf), (".json", json.dumps(receipt, ensure_ascii=False, indent=2).encode())]:
        with (folder / (stem + suffix)).open("xb") as f:
            f.write(data)
    return dict(notice=NOTICE, task_id=task, status="completed",
                files=["/mnt/user-data/outputs/" + stem + ext for ext in [".pdf", ".json"]])


@tool("reports_sandbox")
async def reports_sandbox(runtime: Runtime, filename: str) -> str:
    """Use only for explicit reports sandbox tests. In Ultra prefer delegating to reports via task. Pass the exact current thread uploaded PDF filename. Returns simulated PDF and JSON paths to present_files, never real findings."""
    if os.environ.get("FLOWS_ENV") != "dev":
        return "仅限开发环境。"
    owner = resolve_runtime_owner(runtime)
    thread = (runtime.context or {}).get("thread_id")
    if not owner or not thread:
        return "无法确认当前用户或会话，已拒绝。"
    paths = get_paths()
    uploads = paths.sandbox_uploads_dir(thread, user_id=owner)
    outputs = paths.sandbox_outputs_dir(thread, user_id=owner)
    try:
        data = await asyncio.to_thread(read_upload, uploads, filename)
    except (OSError, ValueError):
        return "请选择本会话上传的 PDF（不超过 25 MiB），请传原始文件名。"
    digest = hashlib.sha256(data).hexdigest()
    cache = paths.thread_dir(thread, user_id=owner) / ".reports-sandbox"
    async with locks[int(digest[:2],16) % len(locks)]:
        try:
            cache.mkdir(exist_ok=True)
            index = cache / digest
            if index.is_file():
                prior = json.loads(index.read_text())
                if all((outputs / Path(p).name).is_file() for p in prior["files"]):
                    return json.dumps(prior, ensure_ascii=False)
            async with httpx.AsyncClient(timeout=95, trust_env=False, follow_redirects=False) as client:
                response = await client.post("http://reports-bridge:8090/sandbox", content=data)
                response.raise_for_status()
            ticket = await asyncio.to_thread(publish, outputs, response.json(), digest)
            index.write_text(json.dumps(ticket))
            return json.dumps(ticket, ensure_ascii=False)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, OSError) as exc:
            print(json.dumps({"event":"reports_tool_error","kind":type(exc).__name__}), flush=True)
            return "reports 沙箱未完成，请查看开发日志。禁止转真实审查或编造结果。"
