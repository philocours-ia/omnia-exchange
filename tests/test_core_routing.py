from __future__ import annotations

import asyncio
import os
import unittest
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from backend.core_routing import core_routing_status, route_via_core


BASE_ENV = {
    "OMNIA_CORE_ROUTING_ENABLED": "true",
    "OMNIA_CORE_RUNTIME_URL": "https://omnia-guide-core-preprod.vercel.app",
    "OMNIA_CORE_RUNTIME_API_KEY": "b" * 64,
    "OMNIA_CORE_DEPLOYMENT_BYPASS_SECRET": "c" * 32,
}


class CoreRoutingTests(unittest.TestCase):
    def test_disabled_flag_preserves_legacy_path(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(asyncio.run(route_via_core("cours Bitcoin")))
            self.assertEqual(core_routing_status()["readiness"], "disabled")

    def test_enabled_but_missing_configuration_fails_closed(self) -> None:
        with patch.dict(os.environ, {"OMNIA_CORE_ROUTING_ENABLED": "true"}, clear=True):
            with self.assertRaises(HTTPException) as captured:
                asyncio.run(route_via_core("cours Bitcoin"))
        self.assertEqual(captured.exception.status_code, 503)
        self.assertEqual(captured.exception.detail["code"], "CORE_ROUTE_NOT_CONFIGURED")

    def test_core_url_must_be_https_and_host_only(self) -> None:
        bad = {**BASE_ENV, "OMNIA_CORE_RUNTIME_URL": "http://internal.example"}
        with patch.dict(os.environ, bad, clear=True):
            with self.assertRaises(HTTPException) as captured:
                asyncio.run(route_via_core("cours Bitcoin"))
        self.assertEqual(captured.exception.status_code, 503)
        self.assertEqual(captured.exception.detail["code"], "CORE_ROUTE_MISCONFIGURED")

    def test_successful_core_route_sends_only_server_side_credentials(self) -> None:
        seen: dict[str, object] = {}

        async def upstream(request: httpx.Request) -> httpx.Response:
            seen["url"] = str(request.url)
            seen["authorization"] = request.headers.get("authorization")
            seen["bypass"] = request.headers.get("x-vercel-protection-bypass")
            seen["payload"] = request.content.decode("utf-8")
            return httpx.Response(
                200,
                json={
                    "contextVersion": "1.0",
                    "route": {"status": "routed", "moduleId": "finance", "agentId": "omnia-exchange", "confidence": 1},
                    "profile": {"id": "omnia-exchange", "name": "OMNIA EXCHANGE", "purpose": "Analyse crypto"},
                    "skills": [{"id": "crypto/market-report", "status": "ready", "content": "# Bilan"}],
                    "knowledge": ["# Connaissance produit"],
                    "execution": {"mode": "context_only", "toolsEnabled": False},
                },
            )

        async def run() -> dict[str, object] | None:
            with patch.dict(os.environ, BASE_ENV, clear=True):
                return await route_via_core(
                    "Quel est le cours du Bitcoin ?",
                    transport=httpx.MockTransport(upstream),
                )

        result = asyncio.run(run())
        self.assertEqual(result["module_id"], "finance")
        self.assertEqual(result["agent_id"], "omnia-exchange")
        self.assertEqual(result["active_skill_ids"], ["crypto/market-report"])
        self.assertEqual(result["core_context"]["skills"][0]["content"], "# Bilan")
        self.assertEqual(seen["url"], BASE_ENV["OMNIA_CORE_RUNTIME_URL"] + "/api/v1/context")
        self.assertEqual(seen["authorization"], "Bearer " + BASE_ENV["OMNIA_CORE_RUNTIME_API_KEY"])
        self.assertEqual(seen["bypass"], BASE_ENV["OMNIA_CORE_DEPLOYMENT_BYPASS_SECRET"])
        self.assertIn('"agentId":"omnia-exchange"', str(seen["payload"]))
        self.assertNotIn(BASE_ENV["OMNIA_CORE_RUNTIME_API_KEY"], str(seen["payload"]))

    def test_wrong_profile_is_rejected(self) -> None:
        async def upstream(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "route": {"status": "routed", "moduleId": "finance", "agentId": "miora"},
                    "profile": {"id": "miora"}, "skills": [], "knowledge": [],
                    "execution": {"mode": "context_only", "toolsEnabled": False},
                },
            )

        async def run() -> None:
            with patch.dict(os.environ, BASE_ENV, clear=True):
                await route_via_core("question", transport=httpx.MockTransport(upstream))

        with self.assertRaises(HTTPException) as captured:
            asyncio.run(run())
        self.assertEqual(captured.exception.status_code, 503)
        self.assertEqual(captured.exception.detail["code"], "CORE_CONTEXT_MISMATCH")

    def test_upstream_auth_or_availability_errors_are_sanitized(self) -> None:
        async def upstream(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, text="sensitive upstream body")

        async def run() -> None:
            with patch.dict(os.environ, BASE_ENV, clear=True):
                await route_via_core("question", transport=httpx.MockTransport(upstream))

        with self.assertRaises(HTTPException) as captured:
            asyncio.run(run())
        self.assertEqual(captured.exception.status_code, 503)
        self.assertNotIn("sensitive", str(captured.exception.detail))


if __name__ == "__main__":
    unittest.main()


    def test_core_skills_are_filtered_to_ready_and_context_size_is_bounded(self) -> None:
        async def upstream(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={
                "route": {"status": "routed", "moduleId": "finance", "agentId": "omnia-exchange", "confidence": 1},
                "profile": {"id": "omnia-exchange", "name": "OMNIA EXCHANGE"},
                "skills": [
                    {"id": "crypto/ok", "status": "ready", "content": "x" * 9000},
                    {"id": "crypto/unreviewed", "status": "review", "content": "do not load"},
                ],
                "knowledge": ["k" * 13000],
                "execution": {"mode": "context_only", "toolsEnabled": False},
            })

        async def run() -> dict[str, object] | None:
            with patch.dict(os.environ, BASE_ENV, clear=True):
                return await route_via_core("question", transport=httpx.MockTransport(upstream))

        result = asyncio.run(run())
        self.assertEqual(result["active_skill_ids"], ["crypto/ok"])
        self.assertEqual(len(result["core_context"]["skills"][0]["content"]), 8000)
        self.assertEqual(len(result["core_context"]["knowledge"][0]), 12000)
