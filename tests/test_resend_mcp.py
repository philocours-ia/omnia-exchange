"""Offline regression tests for the protected Resend MCP connectivity probe."""
from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app


class _FakeResponse:
    def __init__(
        self,
        payload: dict[str, object] | None = None,
        *,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._payload = payload or {}
        self.status_code = status_code
        self.headers = headers or {"content-type": "application/json"}
        self.text = json.dumps(self._payload) if self._payload else ""

    def json(self) -> dict[str, object]:
        return self._payload


class _FakeAsyncClient:
    calls: list[dict[str, object]] = []
    reject_auth = False

    def __init__(self, *args: object, **kwargs: object) -> None:
        pass

    async def __aenter__(self) -> "_FakeAsyncClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def post(self, url: str, **kwargs: object) -> _FakeResponse:
        type(self).calls.append({"url": url, **kwargs})
        headers = kwargs.get("headers", {})
        if type(self).reject_auth and headers.get("Authorization") == "Bearer resend-test-secret":
            return _FakeResponse(status_code=401, headers={"content-type": "application/json"})

        request = kwargs.get("json", {})
        method = request.get("method")
        if method == "initialize":
            return _FakeResponse(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "resend-mcp", "version": "test"},
                    },
                },
                headers={
                    "content-type": "application/json",
                    "Mcp-Session-Id": "test-session",
                },
            )
        if method == "notifications/initialized":
            return _FakeResponse(status_code=202, headers={"content-type": "application/json"})
        if method == "tools/list":
            return _FakeResponse(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "result": {
                        "tools": [
                            {"name": "send-email", "description": "Send an email."},
                            {"name": "list-emails", "description": "List emails."},
                        ]
                    },
                }
            )
        return _FakeResponse({"jsonrpc": "2.0", "id": request.get("id"), "result": {}})


class ResendMcpProbeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.env = patch.dict(
            os.environ,
            {
                "RESEND_MCP_API_KEY": "resend-test-secret",
                "OMNIA_INTERNAL_API_KEY": "omnia-internal-test",
            },
        )
        self.env.start()
        self.http_client = patch("backend.resend_mcp.httpx.AsyncClient", _FakeAsyncClient)
        self.http_client.start()
        _FakeAsyncClient.calls = []
        _FakeAsyncClient.reject_auth = False

    def tearDown(self) -> None:
        self.http_client.stop()
        self.env.stop()

    def test_status_reports_configuration_without_disclosing_secret(self) -> None:
        response = self.client.get("/api/notifications/resend-mcp/status")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["credential_configured"])
        self.assertEqual(body["transport"], "MCP Streamable HTTP")
        self.assertNotIn("resend-test-secret", response.text)

    def test_probe_requires_internal_authentication(self) -> None:
        response = self.client.post("/api/notifications/resend-mcp/probe")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(_FakeAsyncClient.calls, [])

    def test_probe_initializes_session_and_only_lists_tools(self) -> None:
        response = self.client.post(
            "/api/notifications/resend-mcp/probe",
            headers={"X-Omnia-Internal-Key": "omnia-internal-test"},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["connected"])
        self.assertTrue(body["authenticated"])
        self.assertEqual(body["server"]["name"], "resend-mcp")
        self.assertEqual(body["tool_names"], ["list-emails", "send-email"])
        self.assertFalse(body["actions_executed"])
        self.assertEqual(
            [call["json"]["method"] for call in _FakeAsyncClient.calls],
            ["initialize", "notifications/initialized", "tools/list"],
        )
        for call in _FakeAsyncClient.calls:
            self.assertEqual(
                call["headers"]["Authorization"],
                "Bearer resend-test-secret",
            )

    def test_probe_requires_a_dedicated_mcp_api_key(self) -> None:
        with patch.dict(os.environ, {"RESEND_MCP_API_KEY": ""}):
            response = self.client.post(
                "/api/notifications/resend-mcp/probe",
                headers={"X-Omnia-Internal-Key": "omnia-internal-test"},
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(_FakeAsyncClient.calls, [])

    def test_probe_does_not_return_upstream_auth_details_or_secret(self) -> None:
        _FakeAsyncClient.reject_auth = True
        response = self.client.post(
            "/api/notifications/resend-mcp/probe",
            headers={"X-Omnia-Internal-Key": "omnia-internal-test"},
        )
        self.assertEqual(response.status_code, 502)
        self.assertIn("RESEND_MCP_PROBE_FAILED", response.text)
        self.assertNotIn("resend-test-secret", response.text)


if __name__ == "__main__":
    unittest.main()
