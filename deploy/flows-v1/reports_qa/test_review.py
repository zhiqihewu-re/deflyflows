"""Offline tests, no credentials or upstream network. Run in the API environment."""

import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
TASK = "c7301202-973c-4829-81e5-c36c7768024a"


def load(name):
    path = ROOT / ("reports_config.py" if name == "reports_config" else f"templates/{name}.py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, FLOWS_ENV="dev", FLOWS_REPORTS_TOKEN="x" * 40))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = self.root / "thread"
        self.outputs = self.folder / "outputs"
        self.uploads = self.folder / "uploads"
        self.uploads.mkdir(parents=True)
        self.files = ["委托单.pdf", "任务单.pdf", "报告.pdf", "原始记录.pdf"]
        for i, name in enumerate(self.files):
            (self.uploads / name).write_bytes(f"%PDF-1.4\n{i}".encode())
        self.tool = load("reports_tool")
        self.tool.POLL_DELAYS = (0, 0)
        original_read = Path.read_text
        def fixture_secret(path, *args, **kwargs):
            if path == Path("/run/secrets/reports"):
                return "fixture-secret"
            return original_read(path, *args, **kwargs)
        with patch.object(Path, "read_text", fixture_secret):
            self.bridge = load("reports_bridge")
        self.runtime = SimpleNamespace(config={}, context=dict(user_id="fixture", thread_id="thread", is_subagent=True, agent_id="reports", tool_approval_mode="ask"))
        self.tool.get_paths = lambda: SimpleNamespace(
            thread_dir=lambda thread, user_id: self.root / thread,
            sandbox_uploads_dir=lambda thread, user_id: self.uploads,
            sandbox_outputs_dir=lambda thread, user_id: self.root / thread / "outputs",
        )
        self.calls = []
        self.state = "completed"
        self.states = []
        self.skip, self.uncertain, self.no_pdf, self.simulated = False, False, False, False
        client = httpx.AsyncClient
        self.tool.httpx = SimpleNamespace(HTTPError=httpx.HTTPError, AsyncClient=lambda **kw: client(transport=httpx.ASGITransport(app=self.bridge.app), **kw))
        self.bridge.client_for_review = lambda: client(base_url="https://reports.invalid/", transport=httpx.MockTransport(self.upstream))

    async def upstream(self, request):
        path = request.url.path
        self.calls.append((request.method, path))
        if path == "/submit":
            payload = await request.aread()
            count = payload.count(b'name="files"; filename="')
            self.assertGreater(count, 0)
            self.assertNotIn(self.files[0].encode(), payload)
            if self.uncertain:
                raise httpx.ReadTimeout("response lost")
            data = dict(task_id=TASK, payload_files=count, skipped_items=["unreadable"] if self.skip else [])
        elif path == "/status/" + TASK:
            if self.states:
                self.state = self.states.pop(0)
            data = dict(task_id=TASK, status=self.state, sandbox=self.simulated)
        elif path == "/result/" + TASK:
            data = dict(task_id=TASK, status=self.state, overall_status="insufficient_evidence", partial=True, issue_count=1, gap_count=2, three_section_source="new_chain")
        elif path == f"/detailed-report/{TASK}/pdf":
            return httpx.Response(404 if self.no_pdf else 200, content=b"%PDF-1.4\nfixture")
        else:
            self.fail(f"Unexpected upstream request {request.method} {path}")
        return httpx.Response(200, json={"code": 0, "data": data})

    def review(self, names=None, action="submit"):
        names = self.files if names is None else names
        return self.tool.reports_review.coroutine(self.runtime, names[0], action, names[1:])

    def progress(self):
        return self.tool.reports_status.coroutine(self.runtime, self.files[0], self.files[1:])

    def collect(self, names=None):
        names = self.files if names is None else names
        return self.tool.reports_collect.coroutine(self.runtime, names[0], names[1:])

    def snapshot(self):
        return {f: (f.stat().st_mtime_ns, f.read_bytes()) for f in self.root.rglob("*") if f.is_file()}

    async def test_volume_single_submission_and_read_only_progress(self):
        self.assertIn("尚无", await self.progress())
        self.assertEqual(self.calls, [])
        self.assertFalse((self.folder / ".reports-review").exists())
        result = json.loads(await self.review())
        self.assertEqual(result["task_id"], TASK)
        self.assertEqual(result["overall_status"], "insufficient_evidence")
        self.assertTrue(result["partial"])
        self.assertEqual(len(result["files"]), 2)
        index = self.folder / ".reports-review" / result["source_sha256"]
        receipt = json.loads(index.read_text())
        self.assertEqual(receipt["source_names"], self.files)
        self.assertEqual(len(receipt["members"]), 4)
        self.assertEqual(receipt["gap_count"], 2)
        self.assertEqual(receipt["output_hashes"], {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.outputs.iterdir()})
        self.assertNotIn("ticket", result)
        reused = json.loads(await self.review(self.files[::-1]))
        self.assertEqual(result["origin"], "new_submission")
        self.assertEqual(reused["origin"], "existing_receipt")
        self.assertEqual(reused["files"], result["files"])
        self.assertEqual(self.calls.count(("POST", "/submit")), 1)
        old = self.snapshot()
        self.calls.clear()
        for _ in range(3):
            progress = json.loads(await self.progress())
            self.assertEqual(progress["task_id"], TASK)
            self.assertNotIn("result", progress)
        self.assertIn("不能混入", await self.tool.reports_sandbox.coroutine(self.runtime, self.files[0]))
        self.assertEqual(self.calls, [("GET", "/status/" + TASK)] * 3)
        self.assertEqual(old, self.snapshot())

    async def test_uncertain_response_blocks_repeated_submission(self):
        self.uncertain = True
        self.assertIn("待核实", await self.review())
        self.assertIn("阻止重复提交", await self.review())
        self.assertIn("阻止重复提交", await self.progress())
        self.assertEqual(self.calls, [("POST", "/submit")])

    async def test_partial_intake_is_never_treated_as_whole(self):
        self.skip = True
        self.assertIn("待核实", await self.review())
        self.assertEqual(self.calls, [("POST", "/submit")])

    async def test_partial_output_can_be_retrieved_without_new_task(self):
        self.no_pdf = True
        partial = json.loads(await self.review())
        self.assertFalse(partial["pdf_available"])
        self.assertEqual(len(partial["files"]), 1)
        self.no_pdf = False
        completed = json.loads(await self.review(action="status"))
        self.assertTrue(completed["pdf_available"])
        self.assertEqual(len(completed["files"]), 2)
        self.assertEqual(self.calls.count(("POST", "/submit")), 1)

    async def test_legacy_single_upload_and_cross_thread_rejection(self):
        name = self.files[0]
        result = json.loads(await self.tool.reports_review.coroutine(self.runtime, name, "submit"))
        self.assertEqual(result["source_sha256"], hashlib.sha256((self.uploads / name).read_bytes()).hexdigest())
        index = self.folder / ".reports-review" / result["source_sha256"]
        receipt = json.loads(index.read_text())
        index.write_text(json.dumps({k: receipt[k] for k in ("task_id", "ticket")}))
        self.assertIn("没有匹配", await self.collect([name]))
        self.assertEqual(json.loads(await self.tool.reports_review.coroutine(self.runtime, name, "status"))["files"], result["files"])
        self.assertIn("没有匹配", await self.collect([name]))
        new = self.root / "other" / ".reports-review"
        new.mkdir(parents=True)
        (new / index.name).write_bytes(index.read_bytes())
        self.runtime.context["thread_id"] = "other"
        self.calls.clear()
        self.assertNotIn('"task_id"', await self.tool.reports_status.coroutine(self.runtime, name))
        self.assertEqual(self.calls, [])

    async def test_unauthorized_or_mismatched_scope_never_reaches_upstream(self):
        scope = "a" * 64
        payload = {"task_id": TASK, "scope": scope, "ticket": self.bridge.ticket(TASK, scope)}
        async with httpx.AsyncClient(base_url="http://bridge.invalid", transport=httpx.ASGITransport(app=self.bridge.app)) as client:
            for token, header, body in (("", scope, payload), ("x" * 40, "b" * 64, payload), ("x" * 40, scope, dict(payload, ticket="forged"))):
                headers = {"X-Flows-Token": token, "X-Flows-Scope": header}
                for operation in ("/review/status", "/review/progress"):
                    response = await client.post(operation, json=body, headers=headers)
                    self.assertEqual(response.status_code, 403)
            self.assertEqual((await client.post("/review", content=b"%PDF-1.4")).status_code, 403)
        self.assertEqual(self.calls, [])

    async def test_bad_input_and_wrong_agent(self):
        for names in (self.files * 3, ["../x.pdf"], self.files[:1] * 2, ["x.pdf"], ["missing.txt"]):
            self.assertNotIn("task_id", await self.review(names))
        self.runtime.context["agent_id"] = "other"
        self.assertIn("仅限", await self.review())
        self.assertIn("仅限", await self.progress())
        self.assertEqual(self.calls, [])

    async def test_progress_rejects_simulated_status(self):
        self.state = "processing"
        self.assertEqual(json.loads(await self.review())["status"], "processing")
        self.simulated = True
        self.assertNotIn('"status"', await self.progress())
        self.assertFalse(self.outputs.exists())

    async def test_one_approval_auto_collects_when_completed(self):
        self.states = ["submitted", "running", "completed"]
        result = json.loads(await self.review())
        self.assertIn("未形成有效", result["notice"])
        self.assertEqual(result["delivery"], "complete")
        self.assertEqual(len(result["files"]), 2)
        self.assertEqual(self.calls.count(("POST", "/submit")), 1)
        self.assertEqual(self.calls.count(("GET", "/result/" + TASK)), 1)

    async def test_wait_is_bounded_then_collect_is_idempotent(self):
        self.state = "processing"
        self.tool.POLL_SECONDS = 0
        result = json.loads(await self.review())
        self.assertEqual(result["files"], [])
        self.assertEqual(result["delivery"], "pending")
        self.assertEqual(self.calls.count(("GET", "/status/" + TASK)), 1)
        self.state = "completed"
        self.no_pdf = True
        self.assertEqual(json.loads(await self.collect())["delivery"], "partial")
        self.no_pdf = False
        got = json.loads(await self.collect(self.files[::-1]))
        self.assertEqual(got["delivery"], "complete")
        before = self.snapshot()
        self.assertEqual(json.loads(await self.collect()), got)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.calls.count(("POST", "/submit")), 1)
        self.assertEqual(got["origin"], "existing_receipt")
        self.assertNotIn("collection_grant", got)

    async def test_collection_grant_rejects_unrelated_or_tampered_receipt(self):
        self.assertIn("尚无", await self.collect())
        self.assertEqual(self.calls, [])
        self.state = "running"
        result = json.loads(await self.review())
        self.calls.clear()
        self.assertIn("尚无", await self.collect(self.files[:1]))
        self.runtime.context["user_id"] = "other"
        self.assertIn("没有匹配", await self.collect())
        self.runtime.context["user_id"] = "fixture"
        (self.uploads / "alias.pdf").write_bytes((self.uploads / self.files[0]).read_bytes())
        self.assertIn("没有匹配", await self.collect(["alias.pdf", *self.files[1:]]))
        index = self.folder / ".reports-review" / result["source_sha256"]
        original = json.loads(index.read_text())
        for key in ("ticket", "task_id", "collection_grant"):
            index.write_text(json.dumps({**original, key: "forged"}))
            self.assertIn("没有匹配", await self.collect())
        self.assertFalse(self.outputs.exists())
        self.assertEqual(self.calls, [])

    async def test_collection_never_overwrites_modified_file(self):
        result = json.loads(await self.review())
        file = self.outputs / Path(result["files"][0]).name
        file.write_bytes(b"changed")
        self.assertIn("未覆盖", await self.collect())
        self.assertEqual(file.read_bytes(), b"changed")
        self.assertEqual(self.calls.count(("POST", "/submit")), 1)

    async def test_poll_stops_at_terminal_failure(self):
        self.states = ["processing", "failed", "completed"]
        result = json.loads(await self.review())
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["delivery"], "unavailable")
        self.assertEqual(result["files"], [])
        self.assertEqual(self.states, ["completed"])
        self.assertNotIn(("GET", "/result/" + TASK), self.calls)

    def test_live_config_preserves_approval_boundary(self):
        config = load("reports_config")
        for restrictions in ({}, {"deny_tools": ["reports_status", "reports_collect"]}, {"tools": ["reports_collect"]}):
            policy = dict(enabled=True, allowed_modes=["ask"], always_ask_tools=["reports_sandbox"], **restrictions)
            cfg = dict(tool_groups=[], tools=[], hitl_approval=policy)
            config.enable_live(config.enable_live(cfg))
            self.assertIn("reports_review", policy["always_ask_tools"])
            self.assertEqual(policy.get("allow_tools", []), [name for name in ("reports_status", "reports_collect") if not any(name in group for group in restrictions.values())])
            self.assertEqual(sum(t["name"] == "reports_status" for t in cfg["tools"]), 1)
            config.enable(cfg)
            self.assertNotIn("reports_status", policy.get("allow_tools", []))
            self.assertNotIn("reports_collect", policy.get("allow_tools", []))
            self.assertNotIn("reports_review", {t["name"] for t in cfg["tools"]})


if __name__ == "__main__":
    unittest.main()
