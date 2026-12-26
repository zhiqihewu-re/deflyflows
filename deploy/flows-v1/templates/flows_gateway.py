"""Additional session-only routes on the native DeerFlow ASGI application."""
import hashlib, json, os, time, uuid
from pathlib import Path
from fastapi import Request, HTTPException
from fastapi.responses import FileResponse
from app.gateway.app import app
from app.gateway.deps import get_current_user_from_request
from app.gateway.routers.auth import require_session_source

ROOT = Path("/export")
ENV = os.environ["FLOWS_ENV"]

from app.gateway.flows_controls import RequestAudit, configure

configure()
app.add_middleware(RequestAudit)

async def owner(request):
    user = await get_current_user_from_request(request)
    require_session_source(request)
    key = hashlib.sha256(str(user.id).encode()).hexdigest()
    request.state.flows_actor = key
    return ROOT/"owners"/key

@app.post("/api/v1/flows/exports", status_code=202)
async def submit(request: Request):
    folder = await owner(request)
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf)+len(chunk)>1048576:
            raise HTTPException(413)
        buf.extend(chunk)
    try:
        data = json.loads(buf)
        if type(data)!=dict or set(data)!={"text"} or type(data["text"])!=str or not data["text"].strip():
            raise ValueError()
        raw = json.dumps(dict(env=ENV,text=data["text"]),ensure_ascii=False).encode()
    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(400) from None
    if len(raw)>1048576:
        raise HTTPException(413)
    folder.mkdir(parents=True, exist_ok=True)
    (ROOT/"inbox").mkdir(exist_ok=True)
    job = uuid.uuid4().hex
    tmp = ROOT/"inbox"/(job+".tmp")
    tmp.write_bytes(raw)
    (folder/job).touch(exist_ok=False)
    tmp.rename(tmp.with_suffix(".json"))
    return {"id":job}

@app.get("/api/v1/flows/exports/{job}")
async def download(job: uuid.UUID, request: Request):
    folder = await owner(request)
    if not (folder/job.hex).is_file():
        raise HTTPException(404)
    out = ROOT/"outbox"/(job.hex+".md")
    if not out.is_file():
        raise HTTPException(409)
    return FileResponse(out,filename=out.name,media_type="text/markdown",headers={"Cache-Control":"no-store"})
