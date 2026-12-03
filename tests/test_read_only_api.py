"""Offline regression tests for OMNIA's CMC-only read-only API."""
from __future__ import annotations

import asyncio
import math
import os
import unittest
from unittest.mock import AsyncMock, patch

from pydantic import ValidationError

from backend.assistant import (
    AssistantChatRequest,
    AssistantProviderError,
    _model_candidates,
    generate_assistant_completion,
    _log_provider_failure,
    _mcp_tools,
    _provider_error_details,
    _provider_error_message,
    _build_conversation_input,
    ConversationMessage,
)
from backend.assets import _ranked_catalogue, _search_cmc_catalogue
from backend.cmc import normalize_cmc_asset
from backend.main import _finite_float, _read_ttl, app
from backend.history import COIN_ID_PATTERN


class AssistantDiagnosticsTests(unittest.TestCase):
    def test_http_400_has_a_specific_non_generic_error(self) -> None:
        code, message = _provider_error_message(400)
        self.assertEqual(code, "GEMINI_BAD_REQUEST")
        self.assertIn("HTTP 400", message)

    def test_common_provider_statuses_are_distinguished(self) -> None:
        self.assertEqual(_provider_error_message(401)[0], "GEMINI_AUTH_FAILED")
        self.assertEqual(_provider_error_message(403)[0], "GEMINI_PERMISSION_DENIED")
        self.assertEqual(_provider_error_message(404)[0], "GEMINI_RESOURCE_NOT_FOUND")
        self.assertEqual(_provider_error_message(429)[0], "GEMINI_QUOTA_OR_RATE_LIMIT")

    def test_error_details_allowlist_only(self) -> None:
        details = _provider_error_details({
            "error": {
                "type": "invalid_request_error",
                "code": "invalid_value",
                "message": "Invalid request",
                "status": "INVALID_ARGUMENT",
                "secret": "must not be copied",
            }
        })
        self.assertEqual(set(details), {"type", "code", "message", "status"})
        self.assertNotIn("secret", details)

    def test_diagnostic_log_redacts_google_credentials(self) -> None:
        api_key = "AIzaSyD-0123456789abcdef0123456789"
        with self.assertLogs("omnia.assistant", level="WARNING") as captured:
            _log_provider_failure(
                "http",
                {"message": f"Invalid key {api_key}"},
                "test-request",
                status_code=400,
            )
        output = "\n".join(captured.output)
        self.assertNotIn(api_key, output)
        self.assertIn("[redacted-google-key]", output)

    def test_assistant_model_candidates_use_primary_then_fallbacks(self) -> None:
        with patch.dict(
            os.environ,
            {
                "GEMINI_MODEL": "gemini-3.6-flash",
                "GEMINI_FALLBACK_MODELS": "gemini-3.8-flash,gemini-3.5-flash-lite,gemini-3.8-flash",
            },
            clear=True,
        ):
            self.assertEqual(
                _model_candidates(),
                ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"],
            )

    def test_assistant_completion_retries_fallback_without_partial_answer(self) -> None:
        async def run():
            with patch.dict(
                os.environ,
                {"GEMINI_MODEL": "primary", "GEMINI_FALLBACK_MODELS": "backup"},
                clear=True,
            ):
                with patch(
                    "backend.assistant._request_assistant_completion",
                    new=AsyncMock(
                        side_effect=[
                            AssistantProviderError("GEMINI_RESOURCE_NOT_FOUND", "missing"),
                            {
                                "text": "Réponse complète.",
                                "model": "backup",
                                "tools_used": ["coinmarketcap"],
                                "mcp_failures": 0,
                            },
                        ]
                    ),
                ) as request:
                    result = await generate_assistant_completion(
                        api_key="test-key", prompt="Analyse du BTC", total_timeout=2.0
                    )
                    return result, request

        result, request = asyncio.run(run())
        self.assertEqual(result["text"], "Réponse complète.")
        self.assertEqual(result["model"], "backup")
        self.assertTrue(result["fallback_used"])
        self.assertEqual(result["tools_used"], ["coinmarketcap"])
        self.assertEqual(request.await_count, 2)

    def test_assistant_uses_only_cmc_mcp_and_requires_a_key(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(_mcp_tools(), [])

        with patch.dict(os.environ, {"CMC_API_KEY": "unit-test-key"}, clear=True):
            tools = _mcp_tools()

        self.assertEqual(len(tools), 1)
        self.assertEqual(tools[0]["type"], "mcp_server")
        self.assertEqual(tools[0]["name"], "coinmarketcap")
        self.assertEqual(tools[0]["url"], "https://mcp.coinmarketcap.com/mcp")
        self.assertEqual(
            tools[0]["headers"]["X-CMC-MCP-API-KEY"],
            "unit-test-key",
        )
        self.assertNotIn("unit-test-key", tools[0]["url"])

    def test_recent_history_is_packed_as_ephemeral_prompt_context(self) -> None:
        prompt = _build_conversation_input(
            [
                ConversationMessage(role="user", content="Première question"),
                ConversationMessage(role="assistant", content="Première réponse"),
            ],
            "Deuxième question",
        )
        self.assertIn("Utilisateur: Première question", prompt)
        self.assertIn("OMNIA: Première réponse", prompt)
        self.assertTrue(prompt.endswith("Nouvelle question de l'utilisateur : Deuxième question"))

    def test_message_and_history_limits_are_enforced(self) -> None:
        with self.assertRaises(ValidationError):
            AssistantChatRequest(message="x" * 1201)
        with self.assertRaises(ValidationError):
            AssistantChatRequest(
                message="Question",
                history=[{"role": "user", "content": "old"} for _ in range(9)],
            )


class DynamicAssetCatalogueTests(unittest.TestCase):
    def test_cmc_market_row_is_normalized_and_converted_to_mga(self) -> None:
        asset = normalize_cmc_asset(
            {
                "id": 1,
                "slug": "sample-coin",
                "name": "Sample Coin",
                "symbol": "smp",
                "cmc_rank": 7,
                "quote": {"USD": {
                    "price": 2.5,
                    "volume_24h": 100,
                    "market_cap": 1000,
                    "percent_change_24h": 4.2,
                }},
            },
            4500.0,
        )
        self.assertIsNotNone(asset)
        self.assertEqual(asset["id"], "sample-coin")
        self.assertEqual(asset["symbol"], "SMP")
        self.assertEqual(asset["market_cap_rank"], 7)
        self.assertEqual(asset["price_mga"], 11250.0)
        self.assertEqual(asset["volume_24h_mga"], 450000.0)
        self.assertEqual(asset["market_cap_mga"], 4500000.0)

    def test_cmc_v3_quote_array_is_normalized_to_live_price(self) -> None:
        asset = normalize_cmc_asset(
            {
                "id": 1,
                "slug": "bitcoin",
                "name": "Bitcoin",
                "symbol": "BTC",
                "cmc_rank": 1,
                "quote": [
                    {
                        "id": 2781,
                        "symbol": "USD",
                        "price": 50000.0,
                        "volume_24h": 1000000.0,
                        "percent_change_24h": 2.5,
                        "market_cap": 900000000.0,
                        "last_updated": "2026-12-03T19:00:00.000Z",
                    }
                ],
            },
            4500.0,
        )
        self.assertIsNotNone(asset)
        self.assertEqual(asset["price_usd"], 50000.0)
        self.assertEqual(asset["price_mga"], 225000000.0)
        self.assertEqual(asset["change_24h"], 2.5)
        self.assertEqual(asset["market_cap_mga"], 4050000000000.0)
        self.assertTrue(asset["price_available"])

    def test_missing_cmc_quote_is_not_replaced_with_zero(self) -> None:
        asset = normalize_cmc_asset(
            {"id": 2, "slug": "new-coin", "name": "New Coin", "symbol": "NEW"},
            None,
        )
        self.assertIsNotNone(asset)
        self.assertIsNone(asset["price_usd"])
        self.assertIsNone(asset["price_mga"])
        self.assertFalse(asset["price_available"])

    def test_invalid_provider_rows_are_skipped(self) -> None:
        self.assertIsNone(normalize_cmc_asset({"id": 1, "slug": "missing"}, 4500.0))

    def test_ranked_cmc_listings_appear_before_remaining_active_map(self) -> None:
        active_map = [
            {"id": 1, "name": "Bitcoin", "symbol": "BTC"},
            {"id": 2, "name": "Unranked Coin", "symbol": "UNR"},
            {"id": 3, "name": "Ethereum", "symbol": "ETH"},
        ]
        listings = [
            {"id": 3, "name": "Ethereum", "symbol": "ETH", "cmc_rank": 2},
            {"id": 1, "name": "Bitcoin", "symbol": "BTC", "cmc_rank": 1},
        ]
        ordered = _ranked_catalogue(active_map, listings)
        self.assertEqual([row["id"] for row in ordered], [3, 1, 2])

    def test_search_uses_the_full_cmc_map_and_ranks_exact_names_first(self) -> None:
        rows = [
            {"id": 3, "name": "Bitcoin Cash", "symbol": "BCH", "slug": "bitcoin-cash", "cmc_rank": 20},
            {"id": 1, "name": "Bitcoin", "symbol": "BTC", "slug": "bitcoin", "cmc_rank": 1},
        ]
        matches = _search_cmc_catalogue(rows, "bitcoin")
        self.assertEqual(matches[0]["id"], 1)

    def test_catalogue_market_and_series_routes_are_registered(self) -> None:
        paths = app.openapi()["paths"]
        self.assertIn("/api/assets", paths)
        self.assertIn("/api/market/status", paths)
        self.assertIn("/api/history/series/{coin_id}", paths)

    def test_coin_ids_are_validated_before_history_requests(self) -> None:
        self.assertTrue(COIN_ID_PATTERN.fullmatch("bitcoin"))
        self.assertTrue(COIN_ID_PATTERN.fullmatch("new-token_2"))
        self.assertFalse(COIN_ID_PATTERN.fullmatch("../admin"))
        self.assertFalse(COIN_ID_PATTERN.fullmatch("token/name"))


class BackendConfigurationTests(unittest.TestCase):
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
