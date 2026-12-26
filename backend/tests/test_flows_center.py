"""Offline V1.1 regression. Uses only temporary profiles and HTTP fixtures."""
import json
from types import SimpleNamespace
import httpx
import pytest
from fastapi import HTTPException
from deerflow.config.app_config import AppConfig
from deerflow.config.managed_models import ManagedModelStore, merge_managed_models
from app.gateway.routers import managed_models as router
from app.gateway.model_discovery import fetch_model_catalog

ADMIN = SimpleNamespace(state=SimpleNamespace(user=SimpleNamespace(system_role="admin")))


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("DEER_FLOW_HOME", str(tmp_path))
    base = AppConfig.model_validate({"sandbox": {"use": "test"}})
    monkeypatch.setattr(router, "get_app_config", lambda: merge_managed_models(base))
    return ManagedModelStore()


async def act(action, link=None, **kw):
    if link:
        kw.update(id=link.id, revision=link.revision)
    return await router.change_center(ADMIN, router.CenterAction(action=action, **kw))


@pytest.mark.asyncio
async def test_legacy_rotation(store, monkeypatch):
    raw = [dict(provider="qwen-cn", name="old"+str(i), model="m"+str(i), api_key="only-in-fixture", revision=str(i)) for i in range(2)]
    store._write(store.path, store._cipher(create=True).encrypt(json.dumps(raw).encode()))
    links, models = store.snapshot()
    assert len(links)==1 and len(models)==2
    assert "only-in-fixture" not in str(router._center())
    await act("edit", links[0], label="研发")
    assert [m.name for m in router.get_app_config().models]==["old0","old1"]
    decrypted=store._cipher().decrypt(store.path.read_bytes())
    assert decrypted.count(b"only-in-fixture")==1
    def current():return store.snapshot()[0][0]
    with pytest.raises(HTTPException,match="409"):
        await act("pause",links[0])
    await act("default",current(),model="m1")
    assert router.get_app_config().models[0].name=="old1"
    await act("pause",current())
    assert not router.get_app_config().models
    with pytest.raises(HTTPException):
        await act("delete",current())
    await act("resume",current())
    await act("edit",current(),label="研发",api_key="rotated-fixture")
    assert not router.get_app_config().models
    assert all(m.api_key.get_secret_value()=="rotated-fixture" for m in store.list())
    assert b"rotated-fixture" not in store.path.read_bytes()


@pytest.mark.asyncio
async def test_multi(store,monkeypatch):
    calls=[]
    async def probe(req,body):
        calls.append(body.config.model)
        return {"ok":body.config.model!="bad","message":"tool_call_missing"}
    monkeypatch.setattr(router,"test_model",probe)
    for key in ("first","second"):
        await act("add",provider="deepseek",api_key=key,label=key)
    def first():return store.snapshot()[0][0]
    await act("manual",first(),model="sample")
    with pytest.raises(HTTPException):
        await act("test",first(),model="sample")
    assert not calls
    result=await act("test",first(),model="bad",confirmed=True)
    assert result["error"] and not router.get_app_config().models
    result=await act("test",first(),model="sample",confirmed=True)
    assert first().revision==result["revision"]
    await act("test",store.snapshot()[0][1],model="sample",confirmed=True)
    assert len(router.get_app_config().models)==2
    await act("favorite",first(),model="sample")
    assert store.list()[0].favorite
    await act("disable",first(),model="sample")
    assert len(router.get_app_config().models)==1
    assert "second"==store.list()[1].api_key.get_secret_value()


@pytest.mark.asyncio
@pytest.mark.parametrize("provider,host",[("deepseek","api.deepseek.com"),("siliconflow","api.siliconflow.cn"),("zhipu-cn","open.bigmodel.cn"),("doubao","ark.cn-beijing.volces.com"),("openai-compatible","example.org"),("qwen-cn","dashscope.aliyuncs.com")])
async def test_endpoints(store,monkeypatch,provider,host):
    async def send(client,request,**kwargs):
        assert request.url.host==host and request.method=="GET" and request.headers["authorization"]=="Bearer offline"
        if provider=="qwen-cn":
            n=int(request.url.params["page_no"])
            assert request.url.path=="/api/v1/models"
            payload={"output":{"total":2100,"models":[{"model":f"{n}-{i}"} for i in range(100)]}}
        else:
            payload={"data":[{"id":"m:1"},{"id":"m:1"}]}
        return httpx.Response(200,request=request,json=payload)
    monkeypatch.setattr(httpx.AsyncClient,"send",send)
    monkeypatch.setenv("FLOWS_LOCAL_MODEL_URLS","https://example.org/v1")
    await act("add",label="test",provider=provider,base_url="https://example.org" if provider=="openai-compatible" else None,api_key="offline")
    link=store.snapshot()[0][0]
    ids,partial=await fetch_model_catalog(router._profile(link,"test"))
    assert not partial and len(ids)==(2100 if provider=="qwen-cn" else 1)
    assert not store.list()


@pytest.mark.asyncio
async def test_permissions_and_snapshots(store,monkeypatch):
    member=SimpleNamespace(state=SimpleNamespace(user=SimpleNamespace(system_role="member")))
    for fn,args in [(router.center,()),(router.center_usage,()),(router.change_center,(router.CenterAction(action="add"),))]:
        with pytest.raises(HTTPException) as ex:
            await fn(member,*args)
        assert ex.value.status_code==403
    await act("add",provider="deepseek",api_key="fixture",label="a")
    def current():return store.snapshot()[0][0]
    status=200
    async def send(client,request,**kwargs):
        return httpx.Response(status,request=request,json={"data":[{"id":"m"}]})
    monkeypatch.setattr(httpx.AsyncClient,"send",send)
    await act("sync",current())
    assert current().catalog==["m"]
    status=429
    await act("sync",current())
    assert current().catalog==["m"] and current().error=="rate_limited"
    await act("pause",current())
    await act("delete",current())
    assert not store.snapshot()[0]

