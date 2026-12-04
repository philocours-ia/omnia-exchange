"""Offline regression tests for OMNIA's CMC-only read-only API."""
from __future__ import annotations

import math
import os
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from backend.assistant import (
    AssistantChatRequest,
    _agent_tools,
    _session_token,
    _session_token_valid,
    _system_instructions,
)
from backend.assets import _ranked_catalogue, _search_cmc_catalogue
from backend.cmc import normalize_cmc_asset
from backend.main import _finite_float, _read_ttl, app
from backend.history import COIN_ID_PATTERN


class JulioAgentConfigurationTests(unittest.TestCase):
    def test_agent_tools_expose_live_web_search_and_read_only_cmc_mcp(self) -> None:
        tools = _agent_tools("unit-test-cmc-key")
        self.assertEqual([tool["type"] for tool in tools], ["web_search", "mcp"])
        self.assertEqual(tools[0]["mode"], "live")
        self.assertEqual(tools[0]["context_size"], "medium")
        cmc = tools[1]
        self.assertEqual(cmc["server_label"], "coinmarketcap")
        self.assertEqual(cmc["transport"]["server_url"], "https://mcp.coinmarketcap.com/mcp")
        self.assertEqual(cmc["transport"]["headers"]["X-CMC-MCP-API-KEY"], "unit-test-cmc-key")
        self.assertEqual(cmc["connection_origin"], "service")
        self.assertTrue(cmc["required"])
        self.assertIn("get_crypto_quotes_latest", cmc["allowed_tools"])

    def test_julio_instructions_include_eight_official_skills_and_read_only_limits(self) -> None:
        instructions = _system_instructions()
        for skill in (
            "cmc-mcp",
            "market-report",
            "crypto-research",
            "cmc-x402",
            "cmc-api-crypto",
            "cmc-api-dex",
            "cmc-api-exchange",
            "cmc-api-market",
        ):
            self.assertIn(skill, instructions)
        self.assertIn("lecture seule", instructions.lower())
        self.assertIn("aucune transaction", instructions.lower())

    def test_session_token_is_bound_to_session_and_server_secret(self) -> None:
        session_id = "sess_1234567890abcdefgh"
        token = _session_token(session_id, "server-secret")
        self.assertEqual(len(token), 64)
        self.assertTrue(_session_token_valid(session_id, token, "server-secret"))
        self.assertFalse(_session_token_valid(session_id + "x", token, "server-secret"))
        self.assertFalse(_session_token_valid(session_id, token, "different-secret"))
        self.assertFalse(_session_token_valid(session_id, None, "server-secret"))

    def test_chat_request_validates_message_and_signed_session_fields(self) -> None:
        request = AssistantChatRequest(
            message="Analyse du BTC",
            session_id="sess_1234567890abcdefgh",
            session_token="a" * 64,
        )
        self.assertEqual(request.message, "Analyse du BTC")
        with self.assertRaises(ValidationError):
            AssistantChatRequest(message="x" * 1201)
        with self.assertRaises(ValidationError):
            AssistantChatRequest(message="Question", session_id="x" * 161)
        with self.assertRaises(ValidationError):
            AssistantChatRequest(message="Question", history=[{}] * 9)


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
