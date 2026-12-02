"""Offline regression tests for OMNIA's read-only API and assistant safeguards."""
from __future__ import annotations

import math
import os
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from backend.assistant import (
    AssistantChatRequest,
    _log_provider_failure,
    _mcp_tools,
    _provider_error_details,
    _provider_error_message,
    _build_input_messages,
    ConversationMessage,
)
from backend.coingecko import get_coingecko_config
from backend.main import _finite_float, _read_ttl, app
from backend.history import _validate_snapshot_date


class AssistantDiagnosticsTests(unittest.TestCase):
    def test_http_400_has_a_specific_non_generic_error(self) -> None:
        code, message = _provider_error_message(400)
        self.assertEqual(code, "OPENAI_BAD_REQUEST")
        self.assertIn("HTTP 400", message)

    def test_common_provider_statuses_are_distinguished(self) -> None:
        self.assertEqual(_provider_error_message(401)[0], "OPENAI_AUTH_FAILED")
        self.assertEqual(_provider_error_message(403)[0], "OPENAI_PERMISSION_DENIED")
        self.assertEqual(_provider_error_message(404)[0], "OPENAI_RESOURCE_NOT_FOUND")
        self.assertEqual(_provider_error_message(429)[0], "OPENAI_QUOTA_OR_RATE_LIMIT")

    def test_error_details_allowlist_only(self) -> None:
        details = _provider_error_details({
            "error": {
                "type": "invalid_request_error",
                "code": "invalid_value",
                "param": "tools[0]",
                "message": "Invalid request",
                "reason": "max_output_tokens",
                "secret": "must not be copied",
            }
        })
        self.assertEqual(set(details), {"type", "code", "param", "message", "reason"})
        self.assertNotIn("secret", details)

    def test_diagnostic_log_redacts_credentials(self) -> None:
        bearer = "private-bearer-value"
        api_key = "sk-proj-secretvalue1234567890"
        with self.assertLogs("omnia.assistant", level="WARNING") as captured:
            _log_provider_failure(
                "http",
                {"message": f"Bearer {bearer}; key {api_key}"},
                "test-request",
                status_code=400,
            )
        output = "\n".join(captured.output)
        self.assertNotIn(bearer, output)
        self.assertNotIn(api_key, output)
        self.assertIn("[redacted]", output)
        self.assertIn("[redacted-key]", output)

    def test_default_mcp_tools_are_explicitly_read_only(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            tools = _mcp_tools()
        self.assertEqual(len(tools), 2)
        for tool in tools:
            self.assertEqual(tool["type"], "mcp")
            self.assertEqual(tool["require_approval"], "never")
            self.assertEqual(tool["allowed_tools"], {"read_only": True})

    def test_financialdata_mcp_requires_url_and_public_display_gate(self) -> None:
        url = "https://financialdata.net/mcp?key=example-secret"
        with patch.dict(os.environ, {"FINANCIALDATA_MCP_URL": url}, clear=True):
            self.assertEqual(len(_mcp_tools()), 2)
        with patch.dict(
            os.environ,
            {
                "FINANCIALDATA_MCP_URL": url,
                "FINANCIALDATA_PUBLIC_DISPLAY_ALLOWED": "true",
            },
            clear=True,
        ):
            tools = _mcp_tools()
        self.assertEqual(len(tools), 3)
        self.assertEqual(tools[-1]["server_label"], "financialdata_market_data")
        self.assertEqual(tools[-1]["allowed_tools"], {"read_only": True})
        self.assertEqual(tools[-1]["require_approval"], "never")

    def test_financialdata_mcp_rejects_untrusted_hosts(self) -> None:
        with patch.dict(
            os.environ,
            {
                "FINANCIALDATA_MCP_URL": "https://example.com/mcp?key=test",
                "FINANCIALDATA_PUBLIC_DISPLAY_ALLOWED": "true",
            },
            clear=True,
        ):
            self.assertEqual(len(_mcp_tools()), 2)


    def test_previous_assistant_turn_is_serialized_as_plain_text(self) -> None:
        items = _build_input_messages(
            [
                ConversationMessage(role="user", content="Première question"),
                ConversationMessage(role="assistant", content="Première réponse"),
            ],
            "Deuxième question",
        )
        self.assertEqual(items[0]["role"], "user")
        self.assertEqual(items[0]["content"][0]["type"], "input_text")
        self.assertEqual(items[1], {
            "role": "assistant",
            "content": "Première réponse",
        })
        self.assertEqual(items[2]["role"], "user")
        self.assertEqual(items[2]["content"][0]["text"], "Deuxième question")

    def test_message_and_history_limits_are_enforced(self) -> None:
        with self.assertRaises(ValidationError):
            AssistantChatRequest(message="x" * 1201)
        with self.assertRaises(ValidationError):
            AssistantChatRequest(
                message="Question",
                history=[{"role": "user", "content": "old"} for _ in range(9)],
            )



    def test_demo_history_accepts_the_365_day_boundary(self) -> None:
        today = date(2026, 12, 2)
        _validate_snapshot_date(today - timedelta(days=365), today, "demo")

    def test_demo_history_rejects_dates_older_than_365_days(self) -> None:
        today = date(2026, 12, 2)
        with self.assertRaises(HTTPException) as caught:
            _validate_snapshot_date(today - timedelta(days=366), today, "demo")
        self.assertEqual(caught.exception.status_code, 422)
        self.assertIn("365 derniers jours", caught.exception.detail)

    def test_paid_plan_is_not_limited_by_demo_window(self) -> None:
        today = date(2026, 12, 2)
        _validate_snapshot_date(today - timedelta(days=900), today, "pro")

    def test_unauthenticated_public_plan_uses_demo_history_window(self) -> None:
        today = date(2026, 12, 2)
        with self.assertRaises(HTTPException) as caught:
            _validate_snapshot_date(today - timedelta(days=366), today, "public")
        self.assertEqual(caught.exception.status_code, 422)

    def test_current_utc_day_is_rejected(self) -> None:
        today = date(2026, 12, 2)
        with self.assertRaises(HTTPException) as caught:
            _validate_snapshot_date(today, today, "demo")
        self.assertEqual(caught.exception.status_code, 422)

class BackendConfigurationTests(unittest.TestCase):
    def test_pro_key_takes_precedence_over_demo_key(self) -> None:
        with patch.dict(
            os.environ,
            {"COINGECKO_PRO_API_KEY": "pro-test", "COINGECKO_DEMO_API_KEY": "demo-test"},
            clear=True,
        ):
            config = get_coingecko_config()
        self.assertEqual(config.plan, "pro")
        self.assertEqual(config.base_url, "https://pro-api.coingecko.com/api/v3")
        self.assertEqual(config.headers.get("x-cg-pro-api-key"), "pro-test")

    def test_numeric_validation_rejects_non_finite_values(self) -> None:
        self.assertIsNone(_finite_float("NaN"))
        self.assertIsNone(_finite_float("Infinity"))
        self.assertIsNone(_finite_float("not-a-number"))
        self.assertEqual(_finite_float("123.5"), 123.5)
        self.assertTrue(math.isfinite(_finite_float("123.5")))

    def test_bad_cache_environment_value_falls_back(self) -> None:
        with patch.dict(os.environ, {"OMNIA_TEST_TTL": "not-an-integer"}):
            self.assertEqual(_read_ttl("OMNIA_TEST_TTL", 90, 30), 90)

    def test_api_surface_contains_no_transaction_routes(self) -> None:
        paths = [getattr(route, "path", "") for route in app.routes]
        forbidden_segments = ("/wallet", "/trade", "/order", "/deposit", "/withdraw")
        self.assertFalse(
            [path for path in paths if any(segment in path.lower() for segment in forbidden_segments)],
            msg=f"Unexpected transactional route found: {paths}",
        )


if __name__ == "__main__":
    unittest.main()
