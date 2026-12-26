"""Development-only Defly sandbox adapter. No proxying arbitrary URLs or IDs."""
import asyncio
import base64
import json
import os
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
    raise RuntimeError("missing sandbox credential")
slots = asyncio.Semaphore(2)


@app.get("/ready")
async def ready():
    return {"mode": "dev-sandbox"}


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
