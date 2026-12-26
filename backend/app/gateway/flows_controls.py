"""Flows: process-local controls for the single Gateway worker."""
import asyncio
import hashlib
import json
import logging
import os
import time
import uuid
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler

from fastapi import HTTPException

enabled = os.getenv("FLOWS_ENV") in {"dev", "prod"}
limit = int(os.getenv("FLOWS_USER_RUNS", "2"))
deadline = int(os.getenv("FLOWS_RUN_SECONDS", "1800"))
if min(limit, deadline) < 1:
    raise ValueError("Flows run limits must be positive")
request_id = ContextVar("flows_request", default=None)
log = logging.getLogger("flows.audit")
log.propagate = False
log.setLevel(logging.INFO)
background = set()


def actor(user_id):
    return hashlib.sha256(str(user_id).encode()).hexdigest() if user_id else None


def audit(event, **fields):
    row = json.dumps(dict(event=event, utc=time.time(), env=os.getenv("FLOWS_ENV"), request_id=request_id.get(), **fields))
    if log.handlers:
        log.info(row)
    else:
        print(row, flush=True)


def configure():
    if enabled and os.path.isdir("/flows-audit") and not log.handlers:
        log.addHandler(RotatingFileHandler("/flows-audit/gateway.jsonl", maxBytes=10485760, backupCount=4, encoding="utf8"))


def spawn(coro):
    task = asyncio.create_task(coro)
    background.add(task)
    task.add_done_callback(background.discard)


class RequestAudit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        rid = dict(scope["headers"]).get(b"x-request-id", b"").decode("ascii", "replace")
        token = request_id.set(rid if len(rid) == 32 and all(c in "0123456789abcdef" for c in rid) else uuid.uuid4().hex)
        start = time.monotonic()
        status, reason, complete = 500, None, False

        async def forward(msg):
            nonlocal status, complete
            if msg["type"] == "http.response.start":
                status = msg["status"]
            await send(msg)
            if msg["type"] == "http.response.body" and not msg.get("more_body"):
                complete = True

        try:
            await self.app(scope, receive, forward)
        except BaseException as exc:
            reason = type(exc).__name__
            raise
        finally:
            state = scope.get("state", {})
            uid = getattr(state.get("user"), "id", None)
            code = {401:"authentication", 403:"permission_or_csrf", 404:"not_found", 409:"conflict", 413:"size", 422:"validation", 429:"rate_limit"}
            if not complete:
                reason = reason or "stream_incomplete"
            if status >= 400:
                reason = reason or code.get(status, "http_" + str(status))
            try:
                await asyncio.to_thread(audit, "flows_request", route=getattr(scope.get("route"), "path", "unknown"),
                                        actor=actor(uid) or state.get("flows_actor"), method=scope["method"], status=status,
                                        ms=round((time.monotonic()-start)*1000), reason=reason, complete=complete)
            finally:
                request_id.reset(token)


async def admit(manager, uid, key, create):
    if not enabled or not uid:
        return await create()
    uid = str(uid)
    # One event loop. Account for requests suspended inside durable admission too.
    active = [r for r in manager._runs.values() if r.user_id == uid and not r.store_only
              and (r.status.value in ("pending", "running") or (r.task and not r.task.done()))]
    pending = manager.__dict__.setdefault("_flows_pending", {})
    if len(active) + pending.get(uid, 0) >= limit and not (key and any(r.idempotency_key == key for r in active)):
        await asyncio.to_thread(audit, "flows_limit", actor=actor(uid), reason="concurrency")
        raise HTTPException(429, "并发任务已达上限，请稍后重试", headers={"Retry-After":"3"})
    pending[uid] = pending.get(uid, 0) + 1
    try:
        return await create()
    finally:
        pending[uid] -= 1
        if not pending[uid]:
            del pending[uid]


def watch(manager, record):
    if not enabled:
        return
    start = time.monotonic()
    fields = dict(actor=actor(record.user_id), run_id=str(record.run_id), thread_id=str(record.thread_id))
    task = record.task

    async def expire():
        if task.done():
            return
        spawn(asyncio.to_thread(audit, "flows_limit", **fields, reason="deadline"))
        try:
            await asyncio.wait_for(manager.cancel(record.run_id), timeout=5)
        finally:
            if not task.done():
                task.cancel()

    timer = asyncio.get_running_loop().call_later(deadline, lambda: spawn(expire()))

    def finished(done):
        timer.cancel()
        spawn(asyncio.to_thread(audit, "flows_run", **fields, status=record.status.value,
                                ms=round((time.monotonic()-start)*1000),
                                reason="token_capped" if record.stop_reason == "token_capped" else ("error" if record.error else None),
                                models=[actor(name) for name in record.token_usage_by_model],
                                tokens=sum(usage.get("total_tokens", 0) or 0 for usage in record.token_usage_by_model.values())))

    task.add_done_callback(finished)
