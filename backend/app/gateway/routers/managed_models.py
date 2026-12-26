"""Admin-only shared model management. Credentials never leave the server."""

import asyncio
import logging
from contextlib import aclosing

from fastapi import APIRouter, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from app.gateway.deps import require_admin_user
from app.gateway.persistent_writes import run_drained_write
from deerflow.config.app_config import AppConfig, get_app_config
from deerflow.config.managed_model_providers import PROVIDERS
from deerflow.config.managed_models import ManagedModel, ManagedModelInputError, ManagedModelStore, retained_api_key
from deerflow.models.factory import create_chat_model
from deerflow.models.reasoning import resolve_reasoning_contract

logger = logging.getLogger(__name__)


class RedactedModelRoute(APIRoute):
    """Pydantic model-level errors can echo an entire draft, including its key."""

    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request: Request):
            try:
                return await original(request)
            except RequestValidationError:
                raise HTTPException(422, {"code": "invalid_model", "message": "Invalid model configuration; check provider, model ID and capability fields"}) from None

        return handler


router = APIRouter(prefix="/api/managed-models", tags=["models"], route_class=RedactedModelRoute)
_ADMIN = "Admin privileges are required to manage shared models."


class SaveModelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    config: ManagedModel
    expected_revision: str | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_preset_routes(cls, value):
        if isinstance(value, dict):
            config = value.get("config")
            if isinstance(config, dict) and config.get("provider", "openai-compatible") != "openai-compatible" and "base_url" in config:
                raise ValueError("Preset endpoints cannot be overridden")
        return value


def _catalog():
    config = get_app_config()
    yaml_models = [item for item in config.models if item.name not in config._managed_model_names]
    yaml_names = {item.name for item in yaml_models}
    return {
        "models": [{"name": item.name, "display_name": item.display_name or item.name, "model": item.model, "source": "config", "enabled": True} for item in yaml_models]
        + [{**item.public(), "conflict": item.name in yaml_names} for item in ManagedModelStore().list()]
    }


@router.get("/providers")
async def list_model_providers(request: Request):
    await require_admin_user(request, detail=_ADMIN)
    return {"providers": [provider.public() for provider in PROVIDERS]}


@router.get("")
async def list_managed_models(request: Request):
    await require_admin_user(request, detail=_ADMIN)
    try:
        return await asyncio.to_thread(_catalog)
    except ValueError:
        raise HTTPException(503, "Managed model storage is unavailable; check the catalog and encryption key") from None


def _save(body: SaveModelRequest):
    config = get_app_config()
    if any(item.name == body.config.name and item.name not in config._managed_model_names for item in config.models):
        raise HTTPException(409, "This model name is reserved by config.yaml")
    reserved_names = {item.name for item in config.models if item.name not in config._managed_model_names}
    try:
        return ManagedModelStore().save(body.config, expected_revision=body.expected_revision, reserved_names=reserved_names).public()
    except ManagedModelInputError as exc:
        raise HTTPException(422, {"code": "model_key_or_capabilities", "message": str(exc)}) from None
    except FileExistsError:
        raise HTTPException(409, "Model changed or already exists; reload before saving") from None
    except FileNotFoundError:
        raise HTTPException(404, "Model no longer exists") from None
    except (ValueError, OSError):
        raise HTTPException(503, "Managed model storage is unavailable") from None


def _save_with_failure_logging(body: SaveModelRequest):
    """Record save failures before a cancelled caller consumes the worker result."""
    try:
        return _save(body)
    except HTTPException as exc:
        if exc.status_code >= 500:
            logger.error("Managed model save failed (HTTP %d)", exc.status_code)
        raise
    except Exception as exc:
        # Storage exceptions can contain credentials; retain only the type.
        logger.error("Managed model save failed (%s)", type(exc).__name__)
        raise


@router.put("")
async def save_model(request: Request, body: SaveModelRequest):
    await require_admin_user(request, detail=_ADMIN)
    return await run_drained_write("Save managed model", _save_with_failure_logging, (HTTPException,), body)


def _probe_config(body: SaveModelRequest):
    profile = body.config
    previous = None
    if body.expected_revision is not None:
        previous = next((item for item in ManagedModelStore().list() if item.name == profile.name), None)
        if previous is None or previous.revision != body.expected_revision:
            raise HTTPException(409, "Model changed; reload before testing")
    profile = profile.model_copy(update={"api_key": retained_api_key(profile, previous)})
    if profile.provider != "openai-compatible" and not (profile.api_key and profile.api_key.get_secret_value()):
        raise ManagedModelInputError("This provider requires an API key")
    return profile.runtime_config()


def _build_probe(body: SaveModelRequest):
    """Use exactly the same resolution, reasoning transforms and factory as chat."""
    config = _probe_config(body)
    contract = resolve_reasoning_contract(config)
    # Required-thinking models cannot accept forced tool selection. Keep the
    # bounded probe honest: auto selection may report tool_call_missing.
    required = contract.thinking_required
    # For an unrecognized model on a third-party preset, tool_choice forcing
    # is not a verified capability. Use auto instead of inventing a contract.
    force_tool = not required and (body.config.provider in {"openai-compatible", "openai", "anthropic"} or config.when_thinking_disabled is not None)
    app_config = AppConfig.model_validate({"models": [config], "sandbox": {"use": "deerflow.sandbox.local:LocalSandboxProvider"}})
    model = create_chat_model(
        name=config.name,
        app_config=app_config,
        thinking_enabled=False,
        attach_tracing=False,
        model_overrides={"timeout": 15, "max_retries": 0, "max_tokens": 2048 if required else 32},
    )
    return model.bind_tools(
        [{"type": "function", "function": {"name": "connection_check", "description": "Check the connection", "parameters": {"type": "object", "properties": {}}}}], tool_choice="connection_check" if force_tool else "auto"
    )


@router.post("/test")
async def test_model(request: Request, body: SaveModelRequest):
    """Send a bounded streaming tool-call probe without saving the profile."""
    await require_admin_user(request, detail=_ADMIN)
    try:
        response = None
        size = 0
        chunks = 0
        async with asyncio.timeout(20):
            probe = await asyncio.to_thread(_build_probe, body)
            async with aclosing(probe.astream([HumanMessage(content="Call connection_check.")], config={"callbacks": []})) as stream:
                async for chunk in stream:
                    size += len(str(chunk.content)) + len(str(chunk.tool_call_chunks)) + len(str(chunk.additional_kwargs))
                    chunks += 1
                    if size > 16384 or chunks > 256:
                        return {"ok": False, "message": "response_limit"}
                    response = chunk if response is None else response + chunk
        if response is None or not any(call["name"] == "connection_check" and call["args"] == {} for call in response.tool_calls):
            return {"ok": False, "message": "tool_call_missing"}
        return {"ok": True, "message": "success"}
    except HTTPException:
        raise
    except ManagedModelInputError:
        return {"ok": False, "message": "missing_api_key"}
    except Exception as exc:
        # Provider exception strings may contain keys, URLs or response bodies.
        return {"ok": False, "message": "authentication_failed" if getattr(exc, "status_code", None) in (401, 403) else "connection_failed"}


class ModelConnection(BaseModel):
    """A transient connection draft; credentials never enter a browser query cache."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider: str = "openai"
    base_url: str | None = None
    api_key: SecretStr | None = None
    saved_model_name: str | None = Field(default=None, max_length=100)
    expected_revision: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def valid_connection(self):
        ManagedModel(provider=self.provider, base_url=self.base_url, api_key=self.api_key, model="catalog-check")
        if bool(self.saved_model_name) != bool(self.expected_revision):
            raise ValueError("Saved connection requires its revision")
        return self


class ImportModelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connection: ModelConnection
    model: str = Field(min_length=1, max_length=200)

    @field_validator("model")
    @classmethod
    def valid_id(cls, value):
        if value != value.strip():
            raise ValueError("Invalid model ID")
        return ManagedModel.valid_model_id(value)


def _connection_profile(body: ModelConnection, model: str = "catalog-check") -> ManagedModel:
    previous = None
    if body.saved_model_name:
        previous = next((item for item in ManagedModelStore().list() if item.name == body.saved_model_name), None)
        if previous is None or previous.revision != body.expected_revision:
            raise HTTPException(409, "Connection changed; reload before continuing")
    profile = ManagedModel(provider=body.provider, base_url=body.base_url, api_key=body.api_key, model=model)
    profile = profile.model_copy(update={"api_key": retained_api_key(profile, previous)})
    if profile.provider != "openai-compatible" and not (profile.api_key and profile.api_key.get_secret_value()):
        raise HTTPException(422, {"code": "missing_api_key", "message": "Enter the connection API key"})
    return profile


def _same_connection(left: ManagedModel, right: ManagedModel) -> bool:
    return (left.provider, left.base_url, left.api_key) == (right.provider, right.base_url, right.api_key)


def _existing_import(profile: ManagedModel) -> ManagedModel | None:
    return next((item for item in ManagedModelStore().list() if item.model == profile.model and _same_connection(item, profile)), None)


@router.post("/discover")
async def discover_models(request: Request, body: ModelConnection):
    from app.gateway.model_discovery import DiscoveryError, fetch_model_catalog

    await require_admin_user(request, detail=_ADMIN)
    try:
        profile = await asyncio.to_thread(_connection_profile, body)
        ids, truncated = await fetch_model_catalog(profile)
        records = await asyncio.to_thread(lambda: ManagedModelStore().list())
        configured = {item.model for item in records if _same_connection(item, profile)}
        return {"models": [{"id": mid, "configured": mid in configured} for mid in ids], "truncated": truncated}
    except DiscoveryError as exc:
        raise HTTPException(502, {"code": exc.code, "message": "Could not retrieve the model catalog"}) from None
    except (OSError, ValueError):
        raise HTTPException(503, "Managed model storage is unavailable") from None


def _save_import(profile: ManagedModel, connection: ModelConnection):
    config = get_app_config()
    reserved = {item.name for item in config.models if item.name not in config._managed_model_names}
    source = (connection.saved_model_name, connection.expected_revision) if connection.saved_model_name and connection.expected_revision else None
    try:
        return ManagedModelStore().save(profile, expected_revision=None, reserved_names=reserved, deduplicate=True, expected_source=source).public()
    except FileExistsError:
        raise HTTPException(409, "Connection changed; reload before importing") from None


@router.post("/import")
async def import_model(request: Request, body: ImportModelRequest):
    """One bounded, retry-safe item. The UI sequences items and reports partial success."""
    await require_admin_user(request, detail=_ADMIN)
    try:
        profile = await asyncio.to_thread(_connection_profile, body.connection, body.model)
        existing = await asyncio.to_thread(_existing_import, profile)
        if existing:
            return {"status": "existing", "model": existing.public()}
        probe = await test_model(request, SaveModelRequest(config=profile))
        if not probe["ok"]:
            return {"status": "failed", "message": probe["message"]}
        saved = await run_drained_write("Import managed model", _save_import, (HTTPException,), profile, body.connection)
        return {"status": "saved", "model": saved}
    except (OSError, ValueError):
        raise HTTPException(503, "Managed model storage is unavailable") from None

# Flows uses the existing admin guards, encrypted catalog and native probe.
async def _detect(profile):
    import base64
    import io
    import secrets
    from PIL import Image, ImageDraw

    found = {}
    for kind in ("thinking", "vision"):
        try:
            cfg = profile.model_copy(update={"overrides": {kind: True}}).runtime_config()
            app = AppConfig.model_validate({"models": [cfg], "sandbox": {"use": "deerflow.sandbox.local:LocalSandboxProvider"}})
            llm = create_chat_model(name=cfg.name, app_config=app, thinking_enabled=kind=="thinking",
                attach_tracing=False, model_overrides={"timeout": 25, "max_retries": 0, "max_tokens": 768})
            prompt = "Compute 19*13. Reply with digits only."
            if kind == "vision":
                img = Image.new("RGB", (320, 180), "white")
                colors = secrets.SystemRandom().sample(["red","blue","green","black","purple","orange"], 3)
                for i, color in enumerate(colors):
                    ImageDraw.Draw(img).rectangle((10+i*104,40,96+i*104,140),fill=color)
                buf = io.BytesIO()
                img.save(buf, "PNG")
                uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
                prompt = [{"type":"text","text":"Return the three colors left to right, English lowercase separated by spaces only."},
                          {"type":"image_url","image_url":{"url":uri}}]
            async with asyncio.timeout(28):
                result = await llm.ainvoke([HumanMessage(content=prompt)], config={"callbacks":[]})
            if kind == "vision" and str(result.content).strip().lower() == " ".join(colors):
                found[kind] = True
            if kind == "thinking" and result.additional_kwargs.get("reasoning_content"):
                found[kind] = True
        except Exception:
            continue
    return found


class CenterAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: str
    id: str = ""
    revision: str = ""
    label: str = Field(default="", max_length=100)
    provider: str = ""
    base_url: str | None = None
    api_key: SecretStr | None = None
    model: str = Field(default="", max_length=200)
    confirmed: bool = False
    overrides: dict[str, bool] = Field(default_factory=dict)


def _center():
    links, models = ManagedModelStore().snapshot()
    config = get_app_config()
    effective = {x.name: x for x in config.models}
    def info(x):
        active = effective.get(x.name) if x.name in config._managed_model_names else None
        return x.public() | {"tools": bool(active and (active.supports_tool_calling if active.supports_tool_calling is not None else active.supports_thinking)),
                             "effort": bool(active and active.supports_reasoning_effort),
                             "thinking": bool(active and active.supports_thinking),
                             "vision": bool(active and active.supports_vision),
                             "available": bool(active)}
    return {"connections": [x.public() for x in links], "models": [info(x) for x in models],
            "yaml": [x.name for x in config.models if x.name not in config._managed_model_names],
            "providers": [x.public() for x in PROVIDERS]}


@router.get("/center")
async def center(request: Request):
    await require_admin_user(request, detail=_ADMIN)
    return await asyncio.to_thread(_center)


def _current(links, body):
    link = next((x for x in links if x.id == body.id), None)
    if not link or link.revision != body.revision:
        raise HTTPException(409, "连接已变化，请刷新")
    return link


def _profile(link, model):
    return ManagedModel(provider=link.provider, base_url=link.base_url, api_key=link.api_key, model=model)


def _check_target(url):
    import ipaddress
    import os
    import socket
    from urllib.parse import urlsplit
    if not url:
        return
    if url in os.getenv("FLOWS_LOCAL_MODEL_URLS", "").split(","):
        return
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or "\\" in url:
        raise HTTPException(422, "自定义连接需要 HTTPS 或管理员批准的本地地址")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(x[4][0]).is_global for x in addresses):
            raise HTTPException(422, "地址不在允许范围内")
    except OSError:
        raise HTTPException(422, "域名无法解析") from None


@router.post("/center")
async def change_center(request: Request, body: CenterAction):
    from datetime import UTC, datetime
    from uuid import uuid4
    from app.gateway.model_discovery import DiscoveryError, fetch_model_catalog
    from deerflow.config.managed_models import Connection

    await require_admin_user(request, detail=_ADMIN)
    store = ManagedModelStore()
    links, records = await asyncio.to_thread(store.snapshot)
    a = body.action
    if a not in {"add", "edit", "sync", "pause", "resume", "delete", "test", "disable", "favorite", "default", "manual", "capabilities", "detect"}:
        raise HTTPException(422, "未知操作")
    if a == "add":
        url = (body.base_url or "").rstrip("/") or None
        if url:
            from urllib.parse import urlsplit
            if not urlsplit(url).path:
                url += "/v1"
        link = Connection(id=uuid4().hex, revision=uuid4().hex, label=body.label, provider=body.provider,
                          base_url=url, api_key=body.api_key)
    else:
        link = _current(links, body)
    if a in {"add", "edit"}:
        if not body.label:
            raise HTTPException(422, "请填写连接名称")
        link.label = body.label
        if body.api_key:
            link.api_key = body.api_key
        if link.provider != "openai-compatible" and not link.api_key:
            raise HTTPException(422, "需要密钥")
    if a in {"add", "edit", "sync", "test", "resume", "detect"}:
        try:
            profile = _profile(link, body.model or "catalog-check")
            await asyncio.to_thread(_check_target, profile.base_url)
        except ValueError:
            raise HTTPException(422, "请检查服务商、模型 ID、密钥和接口地址") from None
    if not link.enabled and a in {"sync", "test", "default"}:
        raise HTTPException(409, "连接已停用")
    if a == "edit" and body.api_key and not link.api_key.get_secret_value().strip():
        raise HTTPException(422, "无效密钥")
    error = None
    ids, partial = [], False
    if a == "sync":
        try:
            ids, partial = await fetch_model_catalog(profile)
        except DiscoveryError as exc:
            error = exc.code
    if a in {"test", "manual", "disable", "favorite", "default"}:
        if not body.model:
            raise HTTPException(422, "缺少模型 ID")
        try:
            ManagedModel.valid_model_id(body.model)
        except ValueError:
            raise HTTPException(422, "无效模型 ID") from None
    if a in {"detect", "capabilities"}:
        prior = next((m for m in records if m.connection_id == link.id and m.model == body.model), None)
        if not prior or not prior.enabled or not link.enabled:
            raise HTTPException(409, "请先测试并启用模型")
        if body.overrides.keys() - {"vision", "thinking", "tools", "effort"} or body.overrides.get("effort"):
            raise HTTPException(422, "推理强度须使用已适配的协议")
        if a == "detect":
            if not body.confirmed:
                raise HTTPException(422, "需要确认推理费用")
            detected = await _detect(prior)
            if not detected:
                return {"id": link.id, "error": "未取得有效能力证据，原设置已保留"}
    if a == "test":
        if not body.confirmed:
            raise HTTPException(422, "需要确认推理费用")
        prior = next((x for x in records if x.connection_id == link.id and x.model == body.model), None)
        if prior:
            profile = prior
        probe = await test_model(request, SaveModelRequest(config=profile))
        if not probe["ok"]:
            return {"id": link.id, "error": probe["message"]}
    if a in {"test", "manual"}:
        config = await asyncio.to_thread(get_app_config)
        reserved = {x.name for x in config.models}

    def apply(current, models):
        now = datetime.now(UTC).isoformat()
        if a == "add":
            if any(x.label == link.label for x in current):
                raise HTTPException(409, "连接名称重复")
            current.append(link)
            return
        x = _current(current, body)
        bindings = [m for m in models if m.connection_id == x.id]
        if a == "delete":
            if bindings or x.enabled:
                raise HTTPException(409, "仅能删除已停用且无模型绑定的连接")
            current.remove(x)
            return
        if a == "edit":
            if any(c.id != x.id and c.label == link.label for c in current):
                raise HTTPException(409, "连接名称重复")
            x.label = link.label
            if body.api_key and x.api_key != link.api_key:
                x.api_key = link.api_key
                x.catalog, x.synced, x.partial, x.error = [], None, False, None
                for m in bindings:
                    m.enabled = m.preferred = m.verified = False
                    m.detected = {}
                    m.overrides = {}
        elif a == "sync":
            x.error = error
            if not error:
                if not partial or not x.synced or x.partial:
                    x.catalog, x.synced, x.partial = ids, now, partial
                else:
                    x.error = "partial_retained"
        elif a in {"pause", "resume"}:
            x.enabled = a == "resume"
        else:
            m = next((v for v in bindings if v.model == body.model), None)
            if not m:
                if a not in {"test", "manual"}:
                    raise HTTPException(409, "请先添加模型")
                name = "flows-" + uuid4().hex
                if name in reserved:
                    raise HTTPException(409, "模型名称冲突")
                m = _profile(x, body.model).model_copy(update={"connection_id": x.id, "name": name,
                    "display_name": f"{x.label} · {body.model}"[:100], "enabled": False})
                models.append(m)
                bindings.append(m)
            if a == "test":
                m.enabled = m.verified = True
            if a == "detect":
                m.detected.update(detected)
            if a == "capabilities":
                m.overrides = body.overrides
            if a in {"detect", "capabilities"}:
                try:
                    m.runtime_config()
                except ValueError:
                    raise HTTPException(422, "能力配置与模型协议冲突") from None
            if a == "disable":
                m.enabled = m.preferred = False
            if a == "favorite":
                m.favorite = not m.favorite
            if a == "default":
                if not m.enabled:
                    raise HTTPException(409, "模型未启用")
                for other in models:
                    if other.preferred:
                        other.preferred = False
                        other.revision = uuid4().hex
                m.preferred = True
        x.revision = uuid4().hex
        link.revision = x.revision
        for m in bindings:
            m.revision = uuid4().hex

    await run_drained_write("Change model center", store.change, (HTTPException,), apply)
    return {"id": link.id, "revision": link.revision, "error": error}


@router.get("/center/usage")
async def center_usage(request: Request, days: int = 30):
    from datetime import UTC, datetime, timedelta
    from sqlalchemy import func, select
    from deerflow.persistence.engine import get_session_factory
    from deerflow.persistence.run.model import RunRow as R
    import hashlib

    await require_admin_user(request, detail=_ADMIN)
    if days not in (1, 7, 30, 90):
        raise HTTPException(422, "无效时间范围")
    keys = [R.model_name, R.user_id, R.assistant_id]
    totals = [R.llm_call_count, R.total_input_tokens, R.total_output_tokens, R.total_tokens, R.subagent_tokens]
    stmt = select(*keys, func.count(), *(func.sum(x) for x in totals)).where(
        R.operation_kind == "run", R.created_at >= datetime.now(UTC) - timedelta(days=days)).group_by(*keys)
    async with get_session_factory()() as session:
        rows = (await session.execute(stmt)).all()
    return [{"name": m or "", "user": hashlib.sha256(str(uid).encode()).hexdigest()[:10],
             "agent": agent or "—", "runs": n, "calls": calls or 0, "input": i or 0, "output": o or 0,
             "total": t or 0, "sub": sub or 0} for m, uid, agent, n, calls, i, o, t, sub in rows]

