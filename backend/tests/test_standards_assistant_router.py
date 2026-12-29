"""Isolated Gateway integration with a fake session and the actual authorization decorator."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.gateway.auth_disabled import AUTH_SOURCE_SESSION
from app.gateway.routers.standards_assistant import router


class GatewayTrial(unittest.TestCase):
    def test_session_scope_and_effects(self):
        app = FastAPI()
        app.include_router(router)
        user = SimpleNamespace(id="lab")
        auth = SimpleNamespace(is_authenticated=True, user=user, require_user=lambda: user, has_permission=Mock(return_value=True))
        source = AUTH_SOURCE_SESSION
        store = SimpleNamespace(check_access=AsyncMock(return_value=True))

        @app.middleware("http")
        async def session(request, call_next):
            request.state.auth_source = source
            request.state.auth = auth
            return await call_next(request)

        data = dict(text="水泥", day="2026-12-28", material="水泥", purpose="进场")
        path = "/api/flows-ui/standards/"
        with patch.dict(os.environ, FLOWS_STANDARDS_TRIAL="synthetic-only", FLOWS_STANDARDS_USER="lab", FLOWS_STANDARDS_THREAD="thread"), patch("app.gateway.deps.get_thread_store", return_value=store), TestClient(app) as client:
            with (
                patch("socket.socket.connect", side_effect=AssertionError) as outbound,
                patch("subprocess.Popen", side_effect=AssertionError) as command,
                patch("app.gateway.persistent_writes.run_drained_write", side_effect=AssertionError) as write,
            ):

                def post(action="search", thread="thread", **kwargs):
                    return client.post(path + action, params=dict(thread_id=thread), json=dict(data, **kwargs))

                res = post()
                self.assertEqual(res.status_code, 200, res.text)
                self.assertIn("no-store", res.headers["cache-control"])
                ref = res.json()["hits"][0]["ref"]
                info = dict(snapshot_id=ref["snapshot_id"], evidence_id=ref["evidence_id"])
                self.assertEqual(post("expand", **info).status_code, 200)
                cell = post(location="表5", row="模拟行", column="模拟列").json()
                self.assertEqual(cell["trace"]["final"], ["C4"])
                self.assertFalse(post(location="表5", row="模拟行", column="其他列").json()["hits"])
                self.assertEqual(post("expand", snapshot_id=cell["trace"]["snapshot_id"], evidence_id=cell["hits"][0]["ref"]["evidence_id"], row="其他行").status_code, 403)
                self.assertEqual(post("expand", **dict(info, snapshot_id="0" * 64)).status_code, 403)
                self.assertEqual(post(scope="lab").status_code, 422)
                self.assertEqual(post(thread="other").status_code, 403)
                user.id = "other"
                self.assertEqual(post("expand", **info).status_code, 403)
                user.id = "lab"
                source = "pat"
                self.assertEqual(post().status_code, 403)
                source = AUTH_SOURCE_SESSION
                store.check_access.return_value = False
                self.assertEqual(post().status_code, 404)
                store.check_access.return_value = True
                os.environ.pop("FLOWS_STANDARDS_TRIAL")
                self.assertEqual(post("expand", **info).status_code, 403)
                for monitor in (outbound, command, write):
                    monitor.assert_not_called()
                print("Network connects / subprocess launches / drained writes:", outbound.call_count, command.call_count, write.call_count)
