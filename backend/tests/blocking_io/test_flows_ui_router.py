"""The workspace does private ledger and file I/O only off the request loop."""

import asyncio
import os
import tempfile
import threading
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi import Request, Response

from app.gateway.authz import AuthContext
from app.gateway.flows_documents import Mutation
from app.gateway.routers import flows_ui
from deerflow.config.paths import Paths


class WorkspaceIO(unittest.IsolatedAsyncioTestCase):
    async def test_save_read_history_index_and_receipts(self):
        folder = await asyncio.to_thread(tempfile.TemporaryDirectory)
        self.addAsyncCleanup(asyncio.to_thread, folder.cleanup)
        paths = await asyncio.to_thread(Paths, base_dir=folder.name)
        loop_thread = threading.get_ident()
        observed = []

        def locations():
            observed.append(threading.get_ident())
            return paths

        @asynccontextmanager
        async def reserve(thread_id, **kwargs):
            yield

        store = SimpleNamespace(search=AsyncMock(return_value=[{"thread_id": "owned"}]), check_access=AsyncMock(return_value=True))
        app = SimpleNamespace(state=SimpleNamespace(thread_store=store, run_manager=SimpleNamespace(reserve_thread_operation=reserve), run_store=SimpleNamespace(latest_statuses=AsyncMock(return_value={}))))
        request = Request({"type": "http", "method": "POST", "path": "/", "headers": [], "app": app})
        request.state.auth = AuthContext(SimpleNamespace(id="fixture"), ["threads:read", "threads:write", "runs:read"])
        request.state.auth_source = "session"
        response = Response()
        mutation = Mutation(thread_id="owned", id=uuid4(), request_id=uuid4(), base_revision=0, action="save", title="测试", kind="review", content={"files": [], "issues": [], "notes": ""})
        with patch.dict(os.environ, {"FLOWS_UI_ENABLED": "1"}), patch("app.gateway.flows_documents.get_paths", side_effect=locations):
            doc = await flows_ui.save(request, response, mutation)
            self.assertEqual((await flows_ui.documents(request, response, "owned"))["documents"], [doc])
            self.assertEqual((await flows_ui.history(request, response, "owned", mutation.id))["document"], doc)
            self.assertEqual((await flows_ui.index(request, response, 0, 20))["documents"][0]["id"], doc["id"])
            self.assertEqual((await flows_ui.review_receipts(request, response, "owned"))["reviews"], [])
        self.assertEqual(len(observed), 5)
        self.assertNotIn(loop_thread, observed)


if __name__ == "__main__":
    unittest.main()
