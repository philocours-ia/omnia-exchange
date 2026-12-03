"""Offline regression tests for OMNIA's read-only API and assistant safeguards."""
from __future__ import annotations

import math
import os
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from backend.assistant import (
    AssistantChatRequest,
    _build_interaction_payload,
    _extract_answer,
    _extract_function_calls,
    _function_tools,
    _model_id,
    _provider_error_details,
    _provider_error_message,
    _retry_delay,
    _validated_history,
    _market_row,
)
from backend.coingecko import get_coingecko_config
from backend.assets import (
    normalize_market_asset,
    _normalize_coin_list,
    _select_coin_page,
    _merge_catalogue_with_market_data,
)
from backend.main import _finite_float, _read_ttl, app
from backend.history import _validate_snapshot_date, COIN_ID_PATTERN
from backend.dex import AGGREGATE_OPTIONS, NETWORK_PATTERN


class AssistantDiagnosticsTests(unittest.TestCase):
    def test_assistant_suppresses_stale_market_prices(self) -> None:
        old_timestamp = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        asset = _market_row(
            {
                "id": "stale-coin",
                "name": "Stale Coin",
                "symbol": "old",
                "current_price": 12.0,
                "market_cap": 1000.0,
                "total_volume": 100.0,
                "last_updated": old_timestamp,
            },
            {"rate": 4500.0, "date": "2026-12-03", "provider": "BFM"},
        )
        self.assertEqual(asset["quote_status"], "stale")
        self.assertFalse(asset["price_available"])
        self.assertIsNone(asset["price_usd"])
        self.assertIsNone(asset["market_cap_usd"])
        self.assertIsNone(asset["volume_24h_usd"])

    def test_provider_http_statuses_are_distinguished(self) -> None:
        self.assertEqual(_provider_error_message(400)[0], "GEMINI_BAD_REQUEST")
        self.assertEqual(_provider_error_message(401)[0], "GEMINI_AUTH_FAILED")
        self.assertEqual(_provider_error_message(403)[0], "GEMINI_PERMISSION_DENIED")
        self.assertEqual(_provider_error_message(404)[0], "GEMINI_MODEL_NOT_FOUND")
        self.assertEqual(_provider_error_message(429)[0], "GEMINI_QUOTA_OR_RATE_LIMIT")
        self.assertEqual(_provider_error_message(503)[0], "GEMINI_TEMPORARILY_OVERLOADED")
        self.assertIn("réessayé", _provider_error_message(503)[1])

    def test_error_details_use_a_small_allowlist(self) -> None:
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

    def test_declared_functions_are_only_read_only_coingecko_functions(self) -> None:
        tools = _function_tools()
        self.assertEqual(
            [tool["name"] for tool in tools],
            [
                "get_market_overview",
                "search_crypto_assets",
                "get_historical_snapshot",
                "get_weth_onchain_snapshot",
                "search_dex_pools",
                "get_dex_pool_ohlcv",
            ],
        )
        self.assertTrue(all(tool["type"] == "function" for tool in tools))
        self.assertFalse(any(tool["type"] == "mcp_server" for tool in tools))

    def test_stateless_payload_uses_gemini_4_carbon_and_store_false(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            history = [{"type": "user_input", "content": [{"type": "text", "text": "Bonjour"}]}]
            payload = _build_interaction_payload(history)
        self.assertEqual(payload["model"], "gemini-4-carbon")
        self.assertEqual(payload["input"], history)
        self.assertIs(payload["store"], False)
        self.assertIs(payload["stream"], False)
        self.assertIn("lecture", payload["system_instruction"].lower())
        self.assertTrue(all(tool["type"] == "function" for tool in payload["tools"]))
        self.assertNotIn("agent", payload)
        self.assertNotIn("previous_interaction_id", payload)

    def test_model_id_can_be_overridden(self) -> None:
        with patch.dict(os.environ, {"GEMINI_MODEL": "gemini-carbon-test"}, clear=True):
            self.assertEqual(_model_id(), "gemini-carbon-test")

    def test_retry_after_is_bounded(self) -> None:
        self.assertEqual(_retry_delay("0.1"), 0.5)
        self.assertEqual(_retry_delay("90"), 2.0)
        self.assertEqual(_retry_delay("invalid"), 0.8)

    def test_complete_stateless_step_history_is_preserved(self) -> None:
        steps = [
            {"type": "user_input", "content": [{"type": "text", "text": "cours BTC"}]},
            {"type": "thought", "content": "analyse"},
            {"type": "function_call", "name": "get_market_overview", "id": "call-1", "arguments": {}},
            {"type": "function_result", "name": "get_market_overview", "call_id": "call-1", "result": [{"type": "text", "text": "{}"}]},
            {"type": "model_output", "content": [{"type": "text", "text": "Voici les données."}]},
        ]
        self.assertEqual(_validated_history(steps), steps)

    def test_legacy_browser_history_is_mapped_to_step_format(self) -> None:
        result = _validated_history([
            {"role": "user", "content": "Première question"},
            {"role": "assistant", "content": "Première réponse"},
        ])
        self.assertEqual(result[0]["type"], "user_input")
        self.assertEqual(result[1]["type"], "model_output")

    def test_model_output_text_is_extracted(self) -> None:
        steps = [{"type": "model_output", "content": [
            {"type": "text", "text": "Bonjour "},
            {"type": "text", "text": "OMNIA."},
        ]}]
        self.assertEqual(_extract_answer(steps), "Bonjour OMNIA.")

    def test_function_calls_are_detected(self) -> None:
        steps = [
            {"type": "thought", "content": "lookup"},
            {"type": "function_call", "name": "search_crypto_assets", "id": "call-1", "arguments": {"query": "bitcoin"}},
        ]
        calls = _extract_function_calls(steps)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["name"], "search_crypto_assets")

    def test_message_and_history_limits_are_enforced(self) -> None:
        with self.assertRaises(ValidationError):
            AssistantChatRequest(message="x" * 1201)
        with self.assertRaises(ValidationError):
            AssistantChatRequest(
                message="Question",
                history=[{"type": "user_input", "content": "old"} for _ in range(49)],
            )


class DynamicAssetCatalogueTests(unittest.TestCase):
    def test_market_row_is_normalized_and_converted_to_mga(self) -> None:
        asset = normalize_market_asset(
            {
                "id": "sample-coin",
                "name": "Sample Coin",
                "symbol": "smp",
                "current_price": 2.5,
                "high_24h": 3.0,
                "low_24h": 2.0,
                "total_volume": 100,
                "market_cap": 1000,
                "price_change_percentage_24h": 4.2,
                "last_updated": "2026-12-03T11:55:00Z",
            },
            4500.0,
            now=datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc),
        )
        self.assertIsNotNone(asset)
        self.assertEqual(asset["id"], "sample-coin")
        self.assertEqual(asset["symbol"], "SMP")
        self.assertEqual(asset["price_mga"], 11250.0)
        self.assertEqual(asset["high_24h"], 13500.0)
        self.assertEqual(asset["low_24h"], 9000.0)
        self.assertEqual(asset["volume_24h_mga"], 450000.0)
        self.assertEqual(asset["market_cap_mga"], 4500000.0)
        self.assertTrue(asset["price_available"])
        self.assertEqual(asset["quote_status"], "fresh")

    def test_stale_quotes_are_suppressed_instead_of_displayed_as_current(self) -> None:
        asset = normalize_market_asset(
            {
                "id": "stale-coin",
                "name": "Stale Coin",
                "symbol": "old",
                "current_price": 42.0,
                "last_updated": "2026-12-03T10:00:00Z",
            },
            4500.0,
            now=datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc),
        )
        self.assertIsNotNone(asset)
        self.assertEqual(asset["quote_status"], "stale")
        self.assertIsNone(asset["price_usd"])
        self.assertIsNone(asset["price_mga"])
        self.assertFalse(asset["price_available"])

    def test_quote_without_timestamp_is_unverified(self) -> None:
        asset = normalize_market_asset(
            {"id": "unverified", "name": "Unverified", "symbol": "uv", "current_price": 1.0},
            4500.0,
            now=datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc),
        )
        self.assertIsNotNone(asset)
        self.assertEqual(asset["quote_status"], "unverified")
        self.assertIsNone(asset["price_usd"])

    def test_missing_quote_is_not_replaced_with_zero(self) -> None:
        asset = normalize_market_asset(
            {"id": "new-coin", "name": "New Coin", "symbol": "new"},
            None,
        )
        self.assertIsNotNone(asset)
        self.assertIsNone(asset["price_usd"])
        self.assertIsNone(asset["price_mga"])
        self.assertFalse(asset["price_available"])

    def test_invalid_provider_rows_are_skipped(self) -> None:
        self.assertIsNone(normalize_market_asset({"id": "missing-fields"}, 4500.0))

    def test_coin_list_normalizes_deduplicates_and_sorts_all_active_assets(self) -> None:
        coins = _normalize_coin_list([
            {"id": "zulu-coin", "name": "Zulu Coin", "symbol": "zulu"},
            {"id": "alpha-coin", "name": "Alpha Coin", "symbol": "alp"},
            {"id": "alpha-coin", "name": "Alpha Coin", "symbol": "ALP"},
            {"id": None, "name": "Invalid", "symbol": "bad"},
        ])
        self.assertEqual([coin["id"] for coin in coins], ["alpha-coin", "zulu-coin"])
        self.assertEqual(coins[0]["symbol"], "ALP")

    def test_valid_coin_ids_allow_non_latin_symbols(self) -> None:
        coins = _normalize_coin_list([
            {"id": "pi-network", "name": "Pi Network", "symbol": "π"},
        ])
        self.assertEqual(len(coins), 1)
        self.assertEqual(coins[0]["symbol"], "Π")

    def test_complete_coin_catalogue_is_paginated_without_truncating(self) -> None:
        coins = [{"id": f"coin-{index}", "name": f"Coin {index}", "symbol": f"C{index}"} for index in range(1, 251)]
        first_page = _select_coin_page(coins, 1, 100)
        second_page = _select_coin_page(coins, 2, 100)
        third_page = _select_coin_page(coins, 3, 100)
        self.assertEqual(len(first_page), 100)
        self.assertEqual(len(second_page), 100)
        self.assertEqual(len(third_page), 50)
        self.assertEqual(first_page[0]["id"], "coin-1")
        self.assertEqual(third_page[-1]["id"], "coin-250")

    def test_unpriced_catalogue_assets_are_preserved_in_market_merge(self) -> None:
        catalogue = [
            {"id": "quoted", "name": "Quoted", "symbol": "Q"},
            {"id": "new-listing", "name": "New Listing", "symbol": "NEW"},
        ]
        merged = _merge_catalogue_with_market_data(
            catalogue,
            [{"id": "quoted", "current_price": 1.5}],
        )
        self.assertEqual([row["id"] for row in merged], ["quoted", "new-listing"])
        self.assertIsNone(merged[1].get("current_price"))

    def test_geckoterminal_compound_networks_and_intervals_are_supported(self) -> None:
        self.assertTrue(NETWORK_PATTERN.fullmatch("eth"))
        self.assertTrue(NETWORK_PATTERN.fullmatch("polygon_pos"))
        self.assertEqual(AGGREGATE_OPTIONS["minute"], {1, 5, 15})
        self.assertEqual(AGGREGATE_OPTIONS["hour"], {1, 4, 12})
        self.assertEqual(AGGREGATE_OPTIONS["day"], {1})

    def test_catalogue_and_search_routes_are_registered(self) -> None:
        # Inspect FastAPI's canonical OpenAPI path map rather than relying on
        # internal route wrapper objects, whose shape differs across versions.
        paths = app.openapi()["paths"]
        self.assertIn("/api/assets", paths)
        self.assertEqual(paths["/api/assets"]["get"]["operationId"], "list_assets_api_assets_get")
        self.assertIn("/api/dex/search/pools", paths)
        self.assertIn("/api/dex/pools/{network}/{pool_address}/ohlcv", paths)

    def test_coin_ids_are_validated_before_history_requests(self) -> None:
        self.assertTrue(COIN_ID_PATTERN.fullmatch("bitcoin"))
        self.assertTrue(COIN_ID_PATTERN.fullmatch("new-token_2"))
        self.assertFalse(COIN_ID_PATTERN.fullmatch("../admin"))
        self.assertFalse(COIN_ID_PATTERN.fullmatch("token/name"))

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
