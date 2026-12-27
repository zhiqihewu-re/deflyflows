"""Offline Gateway interactions. No live models, service calls or shared state."""

import asyncio
import hashlib
import json
import os
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient

from app.gateway.authz import AuthContext
from app.gateway.routers import flows_ui
from deerflow.config.paths import Paths
from deerflow.runtime.runs.schemas import LatestRunStatus


@asynccontextmanager
async def _reserve(thread_id, *, kind, user_id):
    assert thread_id == "owned" and user_id == "alice"
    yield


class FlowsRoutes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.paths = Paths(base_dir=Path(folder.name))
        self.enterContext(patch("app.gateway.flows_documents.get_paths", return_value=self.paths))
        self.enterContext(patch.dict(os.environ, {"FLOWS_UI_ENABLED": "1"}))
        self.app = FastAPI()
        self.app.include_router(flows_ui.router)
        self.app.state.thread_store = SimpleNamespace(
            check_access=AsyncMock(side_effect=lambda thread_id, owner, require_existing: require_existing and thread_id == "owned" and owner == "alice"),
            search=AsyncMock(return_value=[{"thread_id": "owned", "display_name": "示例"}]),
        )
        self.app.state.run_manager = SimpleNamespace(reserve_thread_operation=_reserve)
        self.app.state.run_store = SimpleNamespace(latest_statuses=AsyncMock(return_value={"owned": LatestRunStatus("success", None, True, "2026-12-26T00:00:00Z", run_id="abc")}))
        self.actor = "alice"

        @self.app.middleware("http")
        async def identify(request: Request, call_next):
            request.state.auth = AuthContext(SimpleNamespace(id=request.headers.get("test-actor", self.actor)), ["threads:read", "threads:write", "runs:read"])
            request.state.auth_source = "session"
            return await call_next(request)

        self.client = await self.enterAsyncContext(AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test/api/flows-ui/"))
        self.doc = dict(
            thread_id="owned", id=str(uuid4()), request_id=str(uuid4()), base_revision=0, action="save", kind="deck", title="示例", content={"sections": [dict(id=str(uuid4()), title=f"第 {i} 页", body="项目摘要") for i in range(1, 7)]}
        )

    async def send(self, expected=200, **changes):
        response = await self.client.post("documents", json={**self.doc, **changes})
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    async def test_generate_replay_restore_and_index(self):
        first = await self.send(action="generate")
        self.assertEqual(len(first["artifacts"]), 2)
        self.assertEqual(first, await self.send(action="generate"))
        await self.send(409, action="generate", title="变更")
        await self.send(409, request_id=str(uuid4()))
        await self.send(409, action="generate", request_id=str(uuid4()), base_revision=1)
        self.doc["content"]["sections"][1]["body"] = "一\n二\n三"
        second = await self.send(action="generate", request_id=str(uuid4()), base_revision=1)
        self.assertNotEqual(first["artifacts"], second["artifacts"])
        restored = await self.send(action="restore", restore_revision=1, request_id=str(uuid4()), base_revision=2)
        self.assertEqual(restored["revision"], 3)
        self.assertEqual(restored["content"], first["content"])
        self.assertEqual(restored["artifacts"], first["artifacts"])
        detail = await self.client.get(f"documents/{first['id']}?thread_id=owned")
        self.assertEqual(detail.json()["history"], [restored, second, first])
        index = (await self.client.get("index")).json()
        self.assertEqual(index["documents"], [{key: restored[key] for key in ("id", "thread_id", "kind", "title", "revision", "updated_at", "status")}])
        self.assertNotIn("content", index["documents"][0])
        self.assertNotIn("artifacts", index["documents"][0])
        self.assertEqual(len(index["files"]), 4)
        self.assertFalse(index["partial"])
        self.assertEqual(index["runs"][0]["status"], "waiting")
        self.assertEqual(self.app.state.thread_store.search.call_args.kwargs["user_id"], "alice")
        folder = self.paths.sandbox_outputs_dir("owned", user_id="alice")
        (folder / first["artifacts"][0]["name"]).write_bytes(b"wrong")
        listing = (await self.client.get("documents?thread_id=owned")).json()["documents"]
        self.assertEqual(listing[0]["status"], "ready")
        self.assertEqual(len(listing[0]["artifacts"]), 1)

    async def test_guards(self):
        await self.send(422, thread_id="../other")
        await self.send(404, thread_id="other")
        await self.send(422, kind="review")
        await self.send(422, content={"sections": self.doc["content"]["sections"] * 2})
        await self.send(422, action="restore")
        await self.send(422, command="no")
        first = await self.send()
        self.assertEqual(first["artifacts"], [])
        self.actor = "bob"
        await self.send(404)
        self.assertEqual((await self.client.get("documents?thread_id=owned")).status_code, 404)
        self.assertEqual((await self.client.get(f"documents/{first['id']}?thread_id=owned")).status_code, 404)
        self.actor = "alice"
        with patch.dict(os.environ, {"FLOWS_UI_ENABLED": "0"}):
            self.assertEqual((await self.client.get("index")).status_code, 404)
            await self.send(404)

    async def test_uploads_checked_and_no_business_submission(self):
        review = {"issues": [], "notes": "", "files": [dict(id=str(uuid4()), name="proof.pdf", role="记录表", pages="9", relation="卷一")]}
        await self.send(422, kind="review", content=review)
        uploads = self.paths.sandbox_uploads_dir("owned", user_id="alice")
        uploads.mkdir(parents=True)
        (uploads / "proof.pdf").write_bytes(b"pdf")
        result = await self.send(kind="review", content=review)
        self.assertEqual(result["status"], "draft")
        self.assertEqual(result["artifacts"], [])
        await self.send(422, kind="review", content=review, action="generate")
        content = dict(project="工程", client="委托单位", source="描述", samples=[dict(id=str(uuid4()), name="砂", category="", quantity="", batch="", parameters=[])])
        commission = await self.send(kind="commission", id=str(uuid4()), request_id=str(uuid4()), content=content)
        self.assertEqual(commission["status"], "draft")
        self.assertEqual(commission["content"], content)

    async def test_read_only_real_and_sandbox_receipts(self):
        root = self.paths.thread_dir("owned", user_id="alice")
        real, sandbox = root / ".reports-review", root / ".reports-sandbox"
        real.mkdir(parents=True)
        sandbox.mkdir()
        task, mock_task = str(uuid4()), str(uuid4())
        outputs = self.paths.sandbox_outputs_dir("owned", user_id="alice")
        outputs.mkdir(parents=True)
        output = outputs / f"reports-review-{task}.json"
        output.write_bytes(b"{}")
        receipt = real / ("a" * 64)
        ticket = "b" * 64
        receipt.write_text(
            json.dumps(dict(task_id=task, ticket=ticket, status="completed", overall_status="fail", issue_count=2, gap_count=0, partial=True, source_names=["a.pdf", "b.pdf"], output_hashes={output.name: hashlib.sha256(b"{}").hexdigest()})),
            encoding="utf-8",
        )
        cache = receipt.read_bytes()
        (sandbox / ("c" * 64)).write_text(json.dumps(dict(task_id=mock_task, status="completed", overall_status="pass")), encoding="utf-8")
        (real / ("d" * 64)).write_text('{"pending":true}', encoding="utf-8")
        (real / ("e" * 64)).write_text(json.dumps(dict(task_id=str(uuid4()), ticket=ticket)), encoding="utf-8")
        calls = []

        def transport(request):
            calls.append(request.url.path)
            self.assertEqual(json.loads(request.content)["task_id"], task)
            return httpx.Response(200, json={"task_id": task, "status": "completed"})

        def client(**kwargs):
            return AsyncClient(transport=httpx.MockTransport(transport), **kwargs)

        with patch.dict(os.environ, {"FLOWS_ENV": "dev", "FLOWS_REPORTS_TOKEN": "x" * 32}), patch("app.gateway.flows_receipts.httpx.AsyncClient", client):
            response = await self.client.get("index")
            self.assertNotIn(ticket, response.text)
            by_id = {r["task_id"]: r for r in response.json()["reviews"]}
            self.assertEqual(by_id[None]["status"], "uncertain")
            self.assertEqual(by_id[task]["issue_count"], 2)
            self.assertEqual(by_id[task]["gap_count"], 0)
            self.assertTrue(by_id[task]["partial"])
            self.assertTrue(by_id[task]["verified"])
            self.assertIsNone(by_id[mock_task]["overall_status"])
            self.assertTrue(by_id[mock_task]["sandbox"])
            self.assertIn("accepted", [row["status"] for row in by_id.values()])
            for wrong in [mock_task, str(uuid4())]:
                self.assertEqual((await self.client.get(f"reviews?thread_id=owned&refresh=true&task_id={wrong}")).status_code, 404)
            self.assertEqual(calls, [])
            response = await self.client.get(f"reviews?thread_id=owned&refresh=true&task_id={task}")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertNotIn(ticket, response.text)
            self.assertEqual(calls, ["/review/progress"])
            self.assertEqual(receipt.read_bytes(), cache)
            output.write_bytes(b"fake")
            for row in (await self.client.get("reviews?thread_id=owned")).json()["reviews"]:
                self.assertFalse(row["verified"])
                self.assertEqual(row["artifacts"], [])
                self.assertIsNone(row["issue_count"])

    async def test_competing_revisions_and_owner_isolation(self):
        first = await self.send(action="generate")
        change = dict(self.doc, base_revision=1, request_id=str(uuid4()), title="甲")
        winner, peer, foreign, foreign_read, index = await asyncio.gather(
            self.client.post("documents", json=change),
            self.client.post("documents", json=dict(change, request_id=str(uuid4()), title="乙")),
            self.client.post("documents", json=change, headers={"test-actor": "bob"}),
            self.client.get("documents?thread_id=owned", headers={"test-actor": "bob"}),
            self.client.get("index", headers={"test-actor": "bob"}),
        )
        self.assertEqual(sorted([winner.status_code, peer.status_code]), [200, 409])
        self.assertEqual((foreign.status_code, foreign_read.status_code), (404, 404))
        self.assertEqual(index.json()["documents"], [])
        self.assertEqual(index.json()["files"], [])
        self.assertNotIn(first["artifacts"][0]["name"], index.text)
        history = (await self.client.get(f"documents/{first['id']}?thread_id=owned")).json()["history"]
        self.assertEqual([doc["revision"] for doc in history], [2, 1])
        self.assertEqual(history[1], first)
        self.assertEqual(history[0]["title"], "甲" if winner.status_code == 200 else "乙")

    async def test_get_and_disabled_routes_never_create_or_mutate_storage(self):
        root = self.paths.thread_dir("owned", user_id="alice")
        for route in ("index", "documents?thread_id=owned", "reviews?thread_id=owned"):
            self.assertEqual((await self.client.get(route)).status_code, 200)
        self.assertFalse(root.exists())
        first = await self.send(action="generate")
        snapshot = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
        with patch.dict(os.environ, {"FLOWS_UI_ENABLED": "off"}):
            for route in ("index", "documents?thread_id=owned", f"documents/{first['id']}?thread_id=owned", "reviews?thread_id=owned", f"reviews?thread_id=owned&refresh=true&task_id={uuid4()}"):
                self.assertEqual((await self.client.get(route)).status_code, 404)
            await self.send(404, action="generate", base_revision=1, request_id=str(uuid4()), title="不可生成")
        self.assertEqual(snapshot, {path: path.read_bytes() for path in root.rglob("*") if path.is_file()})
        self.assertEqual((await self.client.get("documents?thread_id=owned")).json()["documents"], [first])

    async def test_partial_export_write_is_rolled_back(self):
        outputs = self.paths.sandbox_outputs_dir("owned", user_id="alice")
        outputs.mkdir(parents=True)
        occupied = outputs / f"Defly-{self.doc['id'].replace('-', '')}-v1-{self.doc['request_id'][:8]}.md"
        occupied.write_bytes(b"other")
        await self.send(409, action="generate")
        self.assertEqual(list(outputs.iterdir()), [occupied])
        self.assertEqual(occupied.read_bytes(), b"other")
        self.assertEqual((await self.client.get("documents?thread_id=owned")).json()["documents"], [])
        self.assertEqual((await self.send(action="generate", request_id=str(uuid4())))["revision"], 1)

    async def test_completed_pair_with_no_conclusion_stays_pending(self):
        root = self.paths.thread_dir("owned", user_id="alice")
        directory = root / ".reports-review"
        directory.mkdir(parents=True)
        outputs = self.paths.sandbox_outputs_dir("owned", user_id="alice")
        outputs.mkdir(parents=True)
        task = str(uuid4())
        result = dict(overall_status="insufficient_evidence", overall_label="未产出有效结论", partial=True, issue_count={"total": 0}, gap_count=4)
        hashes = {}
        for suffix, data in [(".json", json.dumps(dict(task_id=task, result=result)).encode()), (".pdf", b"%PDF-example")]:
            name = "reports-review-" + task + suffix
            (outputs / name).write_bytes(data)
            hashes[name] = hashlib.sha256(data).hexdigest()
        path = directory / ("e" * 64)
        receipt = dict(task_id=task, status="completed", output_hashes=hashes, **result)
        path.write_text(json.dumps(receipt), encoding="utf-8")
        for endpoint in ("index", "reviews?thread_id=owned"):
            review = (await self.client.get(endpoint)).json()["reviews"][0]
            self.assertEqual(len(review["artifacts"]), 2)
            self.assertTrue(review["verified"])
            self.assertTrue(review["needs_attention"])
            self.assertEqual(review["overall_status"], "insufficient_evidence")
            self.assertEqual((review["issue_count"], review["gap_count"]), (0, 4))
        for status, partial, gaps, expected in [("insufficient_evidence", False, 0, True), ("pass", True, 0, True), ("pass", False, 4, True), ("pass", False, None, True), ("fail", False, 0, False)]:
            receipt.update(overall_status=status, partial=partial, gap_count=gaps)
            path.write_text(json.dumps(receipt), encoding="utf-8")
            self.assertEqual((await self.client.get("index")).json()["reviews"][0]["needs_attention"], expected)


if __name__ == "__main__":
    unittest.main()
