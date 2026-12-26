"""Development-only Defly adapter. No proxying arbitrary URLs or IDs."""
import asyncio
import hmac
import hashlib
import base64
import json
import os
import re
import uuid
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request

if os.environ.get("FLOWS_ENV") != "dev":
    raise RuntimeError("development only")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
LIMIT = 25 * 1024**2
KEY = Path("/run/secrets/reports").read_text().strip()
if not KEY:
    raise RuntimeError("missing reports credential")
slots = asyncio.Semaphore(2)


@app.get("/ready")
async def ready():
    return {"mode": "dev-sandbox", "review_enabled": len(LIVE_TOKEN) >= 32}


async def envelope(res):
    res.raise_for_status()
    doc = res.json()
    if doc["code"] != 0 or not isinstance(doc["data"], dict):
        raise ValueError("invalid envelope")
    return doc["data"]


@app.post("/sandbox")
async def submit(request: Request):
    size = request.headers.get("content-length", "")
    if not size.isdigit() or not 0 < int(size) <= LIMIT:
        raise HTTPException(413)
    async with slots:
        content = await request.body()
        if not content.startswith(b"%PDF-") or len(content) != int(size):
            raise HTTPException(400)
        stage = "submit"
        task = None
        try:
            async with httpx.AsyncClient(
                base_url="http://host.docker.internal:18561/api/integration/",
                headers={"X-API-Key": KEY, "X-Tenant-ID": "demo-tenant-01"},
                follow_redirects=False, trust_env=False, timeout=35,
            ) as client:
                data = await envelope(await client.post("sandbox/submit", files={
                    "files": ("flows-sandbox.pdf", content, "application/pdf")
                }))
                task = str(uuid.UUID(data["task_id"]))
                if data.get("sandbox") is not True or data["payload_files"] != 1 or data.get("skipped_items"):
                    raise ValueError("unexpected intake")
                stage = "status"
                for delay in [0, 1, 2, 3]:
                    await asyncio.sleep(delay)
                    status = await envelope(await client.get("status/" + task))
                    if status["task_id"] != task or status["status"] in ("failed", "timeout"):
                        raise ValueError("task failed")
                    if status["status"] == "completed":
                        break
                else:
                    raise TimeoutError()
                stage = "result"
                result = await envelope(await client.get("result/" + task))
                if result["task_id"] != task or result["status"] != "completed":
                    raise ValueError("wrong task")
                stage = "pdf"
                pdf = await client.get("detailed-report/" + task + "/pdf")
                pdf.raise_for_status()
                if not pdf.content.startswith(b"%PDF-") or len(pdf.content) > LIMIT:
                    raise ValueError("invalid PDF")
                print(json.dumps(dict(event="reports_sandbox", task=task, status="completed",
                                      stages=["submit","status","result","pdf"])), flush=True)
                return {"sandbox": True, "task_id": task, "result": result,
                        "pdf": base64.b64encode(pdf.content).decode()}
        except (httpx.HTTPError, KeyError, ValueError, TypeError, TimeoutError) as exc:
            code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            print(json.dumps(dict(event="reports_sandbox", task=task, stage=stage,
                                  status=code, error=type(exc).__name__)), flush=True)
            raise HTTPException(502, detail={"stage": stage, "status": code, "task": task}) from None

# The private bridge receives only gateway-authenticated requests. Never accept
# a caller-supplied URL, tenant or arbitrary external task identifier.

LIVE_TOKEN = os.getenv("FLOWS_REPORTS_TOKEN", "")


def authorize(request):
    if len(LIVE_TOKEN) < 32 or not hmac.compare_digest(
        request.headers.get("x-flows-token", "").encode(), LIVE_TOKEN.encode()
    ):
        raise HTTPException(403)


def client_for_review():
    return httpx.AsyncClient(
        base_url="http://host.docker.internal:18561/api/integration/",
        headers={"X-API-Key": KEY, "X-Tenant-ID": "demo-tenant-01"},
        follow_redirects=False, trust_env=False, timeout=60,
    )


def ticket(task, scope):
    return hmac.new(KEY.encode(), f"flows-live:{scope}:{task}".encode(), hashlib.sha256).hexdigest()


async def review_uploads(request, size):
    """Keep legacy raw uploads. Forward a full volume as one repeated files[] field."""
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        if int(size) > LIMIT:
            raise HTTPException(413)
        content = await request.body()
        if not content.startswith(b"%PDF-") or len(content) != int(size):
            raise HTTPException(400)
        return [("files", ("flows-review.pdf", content, "application/pdf"))]
    uploads, seen, used = [], set(), 0
    async with request.form(max_files=10, max_fields=0) as form:
        for name, item in form.multi_items():
            if name != "files" or item.content_type != "application/pdf":
                raise HTTPException(400)
            content = await item.read(LIMIT - used + 1)
            used += len(content)
            if used > LIMIT:
                raise HTTPException(413)
            digest = hashlib.sha256(content).digest()
            if not content.startswith(b"%PDF-") or digest in seen:
                raise HTTPException(400)
            seen.add(digest)
            uploads.append(("files", (f"flows-review-{len(uploads)+1:02d}.pdf", content, "application/pdf")))
    if not 2 <= len(uploads) <= 10:
        raise HTTPException(400)
    return uploads


@app.post("/review")
async def review(request: Request):
    authorize(request)
    size = request.headers.get("content-length", "")
    scope = request.headers.get("x-flows-scope", "")
    if not re.fullmatch(r"[0-9a-f]{64}", scope):
        raise HTTPException(403)
    if not size.isdigit() or not 0 < int(size) <= LIMIT + 16384:
        raise HTTPException(413)
    async with slots:
        uploads = await review_uploads(request, size)
        try:
            async with client_for_review() as client:
                resp = await client.post("submit", files=uploads, data={"description": "Flows 开发审查 " + scope[:12]})
                if resp.status_code in (400, 401, 403, 422, 429):
                    raise HTTPException(resp.status_code, "intake rejected")
                data = await envelope(resp)
                task = str(uuid.UUID(data["task_id"]))
                if data.get("sandbox") or data["payload_files"] != len(uploads) or data.get("skipped_items"):
                    raise ValueError()
                print(json.dumps(dict(event="reports_review", task=task, status="submitted")), flush=True)
                return {"task_id": task, "ticket": ticket(task, scope)}
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
            raise HTTPException(502, "intake uncertain") from None


@app.post("/review/status")
async def review_status(request: Request):
    return await lookup_review(request, fetch=True)


@app.post("/review/progress")
async def review_progress(request: Request):
    return await lookup_review(request, fetch=False)


async def lookup_review(request: Request, *, fetch: bool):
    authorize(request)
    try:
        query = await request.json()
        task = str(uuid.UUID(query["task_id"]))
        scope = request.headers.get("x-flows-scope", "")
        if not re.fullmatch(r"[0-9a-f]{64}", scope) or scope != query["scope"] or not hmac.compare_digest(query["ticket"], ticket(task, scope)):
            raise ValueError()
    except (KeyError, ValueError, TypeError, AttributeError):
        raise HTTPException(403) from None
    async with slots:
        try:
            async with client_for_review() as client:
                state = await envelope(await client.get("status/" + task))
                if state["task_id"] != task or state.get("sandbox"):
                    raise ValueError()
                if not fetch or state["status"] != "completed":
                    return {k: state.get(k) for k in ("task_id", "stage", "status", "progress")}
                result = await envelope(await client.get("result/" + task))
                if (result["task_id"] != task or result["status"] != "completed"
                        or result.get("sandbox") or result.get("three_section_source") != "new_chain"
                        or result.get("overall_status") not in ("pass", "fail", "insufficient_evidence")):
                    raise ValueError()
                answer = dict(task_id=task, status="completed", sandbox=False, result=result)
                try:
                    pdf = await client.get("detailed-report/" + task + "/pdf")
                    if pdf.status_code == 200 and pdf.content.startswith(b"%PDF-") and len(pdf.content) <= LIMIT:
                        answer["pdf"] = base64.b64encode(pdf.content).decode()
                except httpx.HTTPError:
                    pass  # retain the structured result even if PDF retrieval fails
                return answer
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
            raise HTTPException(502, "review retrieval failed") from None
