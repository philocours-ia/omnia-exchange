"""CoinMarketCap provider tests with mocked HTTP transports."""
from __future__ import annotations

import asyncio
import json
import os
import unittest
from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

import httpx

from backend import cmc
from backend.cmc import (
    CmcConfig,
    CmcError,
    cmc_history_limit_days,
    cmc_history_supported,
    cmc_mcp_tool,
    fetch_historical,
    fetch_quotes,
    get_cmc_config,
    normalize_cmc_asset,
)
from backend.onchain import _defillama_result


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _json(status: int, payload: dict) -> httpx.Response:
    return httpx.Response(status, json=payload)


def _quote_row(
    coin_id: int,
    slug: str,
    symbol: str,
    name: str,
    price: float,
    *,
    include_quote: bool = True,
) -> dict:
    row = {
        "id": coin_id,
        "slug": slug,
        "symbol": symbol,
        "name": name,
        "cmc_rank": coin_id,
    }
    if include_quote:
        row["quote"] = {
            "USD": {
                "price": price,
                "volume_24h": price * 1000,
                "market_cap": price * 1_000_000,
                "percent_change_24h": 1.5,
                "last_updated": "2026-12-02T12:00:00.000Z",
            }
        }
    return row


class CmcConfigurationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_module_is_inactive_without_a_key(self) -> None:
        config = get_cmc_config()
        self.assertFalse(config.active)
        self.assertIsNone(cmc_mcp_tool())

    def test_key_host_and_plan_are_read_from_environment(self) -> None:
        os.environ["CMC_API_KEY"] = "test-key"
        os.environ["CMC_API_HOST"] = "https://pro-api.coinmarketcap.com/"
        os.environ["CMC_API_PLAN"] = "Builder"
        config = get_cmc_config()
        self.assertTrue(config.active)
        self.assertEqual(config.base_url, "https://pro-api.coinmarketcap.com")
        self.assertEqual(config.api_host, "pro-api.coinmarketcap.com")
        self.assertEqual(config.plan, "builder")
        self.assertEqual(config.headers["X-CMC_PRO_API_KEY"], "test-key")

    def test_invalid_host_falls_back_to_the_default(self) -> None:
        os.environ["CMC_API_HOST"] = "http://insecure.example"
        self.assertEqual(get_cmc_config().base_url, cmc.DEFAULT_API_HOST)

    def test_mcp_tool_requires_a_key_and_uses_the_mcp_header(self) -> None:
        os.environ["CMC_API_KEY"] = "test-key"
        tool = cmc_mcp_tool()
        self.assertIsNotNone(tool)
        self.assertEqual(tool["url"], cmc.DEFAULT_MCP_URL)
        self.assertEqual(tool["headers"]["X-CMC-MCP-API-KEY"], "test-key")
        self.assertNotIn("test-key", json.dumps({k: v for k, v in tool.items() if k != "headers"}))

    def test_plan_history_windows(self) -> None:
        today = date(2026, 12, 3)
        basic = CmcConfig(cmc.DEFAULT_API_HOST, "k", "basic")
        builder = CmcConfig(cmc.DEFAULT_API_HOST, "k", "builder")
        self.assertEqual(cmc_history_limit_days(basic), 365)
        self.assertEqual(cmc_history_limit_days(builder), 1095)
        self.assertTrue(cmc_history_supported(today - timedelta(days=300), today, basic))
        self.assertFalse(cmc_history_supported(today - timedelta(days=400), today, basic))
        self.assertTrue(cmc_history_supported(today - timedelta(days=400), today, builder))


class CmcNormalizationTests(unittest.TestCase):
    def test_quote_is_converted_to_mga_without_inventing_high_low(self) -> None:
        asset = normalize_cmc_asset(
            _quote_row(1, "bitcoin", "btc", "Bitcoin", 100.0),
            fx_rate=4500.0,
        )
        self.assertIsNotNone(asset)
        assert asset is not None
        self.assertEqual(asset["id"], "bitcoin")
        self.assertEqual(asset["symbol"], "BTC")
        self.assertEqual(asset["price_usd"], 100.0)
        self.assertEqual(asset["price_mga"], 450000.0)
        self.assertIsNone(asset["high_24h"])
        self.assertIsNone(asset["low_24h"])
        self.assertTrue(asset["price_available"])

    def test_missing_mga_rate_keeps_usd_values_only(self) -> None:
        asset = normalize_cmc_asset(_quote_row(1, "bitcoin", "BTC", "Bitcoin", 100.0), None)
        assert asset is not None
        self.assertEqual(asset["price_usd"], 100.0)
        self.assertIsNone(asset["price_mga"])
        self.assertIsNone(asset["market_cap_mga"])

    def test_missing_quote_does_not_create_a_price(self) -> None:
        asset = normalize_cmc_asset(
            _quote_row(2, "ethereum", "ETH", "Ethereum", 0, include_quote=False),
            4500.0,
        )
        assert asset is not None
        self.assertIsNone(asset["price_usd"])
        self.assertIsNone(asset["price_mga"])
        self.assertFalse(asset["price_available"])


class CmcTransportTests(unittest.TestCase):
    def setUp(self) -> None:
        cmc._map_cache = None
        cmc._listings_cache.clear()

    def test_quotes_success_returns_rows(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.headers["X-CMC_PRO_API_KEY"], "test-key")
            self.assertEqual(request.url.params.get("id"), "1,1027")
            return _json(
                200,
                {
                    "status": {"error_code": 0},
                    "data": {
                        "1": _quote_row(1, "bitcoin", "BTC", "Bitcoin", 50000.0),
                        "1027": _quote_row(1027, "ethereum", "ETH", "Ethereum", 3000.0),
                    },
                },
            )

        async def run() -> list[dict]:
            async with _client(handler) as client:
                return await fetch_quotes(
                    client,
                    CmcConfig(cmc.DEFAULT_API_HOST, "test-key", "basic"),
                    ids=[1, 1027],
                )

        rows = asyncio.run(run())
        self.assertEqual(len(rows), 2)

    def test_401_is_reported_as_an_auth_failure(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return _json(401, {"status": {"error_code": 1001}})

        async def run() -> None:
            async with _client(handler) as client:
                await fetch_quotes(
                    client,
                    CmcConfig(cmc.DEFAULT_API_HOST, "bad-key", "basic"),
                    symbols=["BTC"],
                )

        with self.assertRaises(CmcError) as ctx:
            asyncio.run(run())
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(ctx.exception.code, "CMC_AUTH_FAILED")

    def test_429_is_reported_as_a_rate_limit(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return _json(429, {"status": {"error_code": 1008}})

        async def run() -> None:
            async with _client(handler) as client:
                await fetch_quotes(
                    client,
                    CmcConfig(cmc.DEFAULT_API_HOST, "test-key", "basic"),
                    symbols=["BTC"],
                )

        with self.assertRaises(CmcError) as ctx:
            asyncio.run(run())
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertEqual(ctx.exception.code, "CMC_RATE_LIMIT")

    def test_application_error_status_is_not_treated_as_success(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return _json(200, {"status": {"error_code": 1009, "error_message": "nope"}, "data": {}})

        async def run() -> None:
            async with _client(handler) as client:
                await fetch_quotes(
                    client,
                    CmcConfig(cmc.DEFAULT_API_HOST, "test-key", "basic"),
                    symbols=["BTC"],
                )

        with self.assertRaises(CmcError) as ctx:
            asyncio.run(run())
        self.assertEqual(ctx.exception.code, "CMC_API_ERROR")

    def test_partial_market_response_falls_back(self) -> None:
        from backend.main import fetch_cmc_market_payload

        def handler(request: httpx.Request) -> httpx.Response:
            return _json(
                200,
                {
                    "status": {"error_code": 0},
                    "data": {
                        "1": _quote_row(1, "bitcoin", "BTC", "Bitcoin", 50000.0),
                        "1027": _quote_row(1027, "ethereum", "ETH", "Ethereum", 3000.0),
                    },
                },
            )

        async def run() -> None:
            async with _client(handler) as client:
                await fetch_cmc_market_payload(
                    client,
                    CmcConfig(cmc.DEFAULT_API_HOST, "test-key", "basic"),
                )

        with self.assertRaises(CmcError) as ctx:
            asyncio.run(run())
        self.assertEqual(ctx.exception.code, "CMC_PARTIAL_RESPONSE")

    def test_historical_snapshot_is_built_from_daily_open(self) -> None:
        from backend.history import _cmc_history_snapshot

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v1/cryptocurrency/map":
                return _json(
                    200,
                    {
                        "status": {"error_code": 0, "total_count": 1},
                        "data": [
                            {"id": 1, "slug": "bitcoin", "symbol": "BTC", "name": "Bitcoin", "cmc_rank": 1}
                        ],
                    },
                )
            if request.url.path == "/v3/cryptocurrency/quotes/historical":
                return _json(
                    200,
                    {
                        "status": {"error_code": 0},
                        "data": {
                            "1": {
                                "id": 1,
                                "slug": "bitcoin",
                                "symbol": "BTC",
                                "name": "Bitcoin",
                                "quotes": [
                                    {
                                        "time_open": "2026-11-01T00:00:00.000Z",
                                        "quote": {
                                            "USD": {
                                                "open": 100.0,
                                                "close": 110.0,
                                                "market_cap": 2000000.0,
                                                "volume_24h": 30000.0,
                                            }
                                        },
                                    }
                                ],
                            }
                        },
                    },
                )
            return _json(200, {"rate": 4500.0, "date": "2026-11-01"})

        async def run() -> dict:
            async with _client(handler) as client:
                snapshot = await _cmc_history_snapshot(
                    client,
                    CmcConfig(cmc.DEFAULT_API_HOST, "test-key", "basic"),
                    "bitcoin",
                    date(2026, 11, 1),
                )
                assert snapshot is not None
                return snapshot

        snapshot = asyncio.run(run())
        self.assertEqual(snapshot["provider"], "CoinMarketCap")
        self.assertEqual(snapshot["price_basis"], "open")
        self.assertEqual(snapshot["market_data"]["price_usd"], 100.0)
        self.assertEqual(snapshot["market_data"]["price_mga"], 450000.0)
        self.assertEqual(snapshot["exchange_rate"]["usd_mga"], 4500.0)
        self.assertEqual(snapshot["fallback_provider"], "coingecko")

    def test_fetch_historical_returns_metadata_and_quote(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return _json(
                200,
                {
                    "status": {"error_code": 0},
                    "data": {
                        "1": {
                            "id": 1,
                            "slug": "bitcoin",
                            "symbol": "BTC",
                            "name": "Bitcoin",
                            "quotes": [{"time_open": "2026-11-01T00:00:00.000Z", "quote": {"USD": {"open": 1}}}],
                        }
                    },
                },
            )

        async def run():
            async with _client(handler) as client:
                return await fetch_historical(
                    client,
                    CmcConfig(cmc.DEFAULT_API_HOST, "test-key", "basic"),
                    1,
                    date(2026, 11, 1),
                )

        coin, quote = asyncio.run(run())
        assert coin is not None and quote is not None
        self.assertEqual(coin["slug"], "bitcoin")
        self.assertEqual(quote["quote"]["USD"]["open"], 1)


class CmcFallbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_market_payload_uses_coingecko_without_a_key(self) -> None:
        from backend import main

        sentinel = {"provider": "CoinGecko", "provider_mode": "coingecko"}
        with patch.object(
            main,
            "fetch_coingecko_market_payload",
            new=AsyncMock(return_value=sentinel),
        ) as fallback:
            async def run() -> dict:
                async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: _json(500, {}))) as client:
                    return await main.fetch_market_payload(client)

            result = asyncio.run(run())
        self.assertEqual(result, sentinel)
        self.assertEqual(fallback.await_count, 1)

    def test_market_payload_falls_back_when_cmc_fails(self) -> None:
        from backend import main

        os.environ["CMC_API_KEY"] = "test-key"
        sentinel = {"provider": "CoinGecko", "provider_mode": "coingecko"}

        async def failing_cmc(client, config):
            raise CmcError(429, "CMC_RATE_LIMIT", "limited")

        with patch.object(main, "fetch_cmc_market_payload", new=failing_cmc), patch.object(
            main,
            "fetch_coingecko_market_payload",
            new=AsyncMock(return_value=sentinel),
        ) as fallback:
            async def run() -> dict:
                async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: _json(500, {}))) as client:
                    return await main.fetch_market_payload(client)

            result = asyncio.run(run())
        self.assertEqual(result, sentinel)
        self.assertEqual(fallback.await_count, 1)

    def test_status_reports_cmc_without_exposing_the_key(self) -> None:
        from backend.main import coingecko_status

        os.environ["CMC_API_KEY"] = "super-secret-key"
        payload = asyncio.run(coingecko_status())
        serialized = json.dumps(payload)
        self.assertEqual(payload["mode"], "cmc")
        self.assertEqual(payload["provider"], "CoinMarketCap")
        self.assertEqual(payload["plan"], "basic")
        self.assertEqual(payload["fallback_provider"], "coingecko")
        self.assertEqual(payload["history_limit_days"], 365)
        self.assertNotIn("super-secret-key", serialized)
        self.assertNotIn("test-key", serialized)

    def test_status_reports_coingecko_without_a_cmc_key(self) -> None:
        from backend.main import coingecko_status

        payload = asyncio.run(coingecko_status())
        self.assertEqual(payload["mode"], "coingecko")
        self.assertIsNone(payload["fallback_provider"])
        self.assertEqual(payload["provider_order"], ["coingecko"])


class DefiLlamaResultTests(unittest.TestCase):
    def test_missing_market_metrics_stay_empty(self) -> None:
        coin = {
            "decimals": 18,
            "symbol": "WETH",
            "price": 3000.0,
            "timestamp": 1764547200,
            "confidence": 0.98,
        }
        result = _defillama_result(coin, {"usd_mga": 4500.0, "date": "2026-12-01", "provider": "BFM"})
        market = result["market_data"]
        self.assertEqual(result["provider"], "DefiLlama")
        self.assertEqual(market["price_usd"], 3000.0)
        self.assertEqual(market["price_mga"], 13_500_000.0)
        self.assertIsNone(market["market_cap_usd"])
        self.assertIsNone(market["volume_24h_usd"])
        self.assertIsNone(market["total_reserve_usd"])
        self.assertIsNotNone(market["price_timestamp"])
        self.assertEqual(market["price_confidence"], 0.98)

    def test_missing_fx_leaves_mga_values_empty(self) -> None:
        result = _defillama_result({"price": 100.0}, None)
        self.assertIsNone(result["market_data"]["price_mga"])
        self.assertIsNone(result["exchange_rate"])


if __name__ == "__main__":
    unittest.main()
