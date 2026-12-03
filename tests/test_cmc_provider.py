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
    fetch_historical_series,
    fetch_quotes,
    get_cmc_config,
    normalize_cmc_asset,
)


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

    def test_empty_cmc_market_listings_fail_without_fallback(self) -> None:
        from backend.main import fetch_cmc_market_payload

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/v3/cryptocurrency/listings/latest")
            return _json(200, {"status": {"error_code": 0, "total_count": 0}, "data": []})

        async def run() -> None:
            async with _client(handler) as client:
                await fetch_cmc_market_payload(
                    client,
                    CmcConfig(cmc.DEFAULT_API_HOST, "test-key", "basic"),
                )

        with self.assertRaises(CmcError) as ctx:
            asyncio.run(run())
        self.assertEqual(ctx.exception.code, "CMC_EMPTY_MARKET")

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
        self.assertIsNone(snapshot["fallback_provider"])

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


class CmcOnlyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_market_payload_requires_cmc_key(self) -> None:
        from backend.main import fetch_market_payload

        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: _json(500, {}))) as client:
                return await fetch_market_payload(client)

        with self.assertRaises(CmcError) as ctx:
            asyncio.run(run())
        self.assertEqual(ctx.exception.code, "CMC_NOT_CONFIGURED")

    def test_market_payload_propagates_cmc_failure_without_fallback(self) -> None:
        from backend import main

        os.environ["CMC_API_KEY"] = "test-key"

        async def failing_cmc(client, config):
            raise CmcError(429, "CMC_RATE_LIMIT", "limited")

        with patch.object(main, "fetch_cmc_market_payload", new=failing_cmc):
            async def run():
                async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: _json(500, {}))) as client:
                    return await main.fetch_market_payload(client)

            with self.assertRaises(CmcError) as ctx:
                asyncio.run(run())
        self.assertEqual(ctx.exception.code, "CMC_RATE_LIMIT")

    def test_status_reports_cmc_without_exposing_the_key(self) -> None:
        from backend.main import market_provider_status

        os.environ["CMC_API_KEY"] = "super-secret-key"
        payload = asyncio.run(market_provider_status())
        serialized = json.dumps(payload)
        self.assertEqual(payload["mode"], "cmc")
        self.assertEqual(payload["provider"], "CoinMarketCap")
        self.assertEqual(payload["plan"], "basic")
        self.assertIsNone(payload["fallback_provider"])
        self.assertEqual(payload["provider_order"], ["coinmarketcap"])
        self.assertNotIn("super-secret-key", serialized)
        self.assertEqual(payload["readiness"], "configured_unverified")

    def test_status_fails_closed_without_cmc_key(self) -> None:
        from backend.main import market_provider_status

        payload = asyncio.run(market_provider_status())
        self.assertEqual(payload["provider"], "CoinMarketCap")
        self.assertFalse(payload["configured"])
        self.assertIsNone(payload["fallback_provider"])
        self.assertEqual(payload["provider_order"], ["coinmarketcap"])
        self.assertEqual(payload["readiness"], "not_configured")


class CmcHistoricalSeriesTests(unittest.TestCase):
    def test_fetch_historical_series_returns_real_cmc_points(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/v3/cryptocurrency/quotes/historical")
            self.assertEqual(request.url.params.get("count"), "2")
            return _json(
                200,
                {
                    "status": {"error_code": 0},
                    "data": {
                        "1": {
                            "id": 1,
                            "slug": "bitcoin",
                            "name": "Bitcoin",
                            "symbol": "BTC",
                            "quotes": [
                                {
                                    "timestamp": "2026-12-01T00:00:00.000Z",
                                    "quote": {"USD": {"price": 100.0}},
                                },
                                {
                                    "timestamp": "2026-12-02T00:00:00.000Z",
                                    "quote": {"USD": {"price": 101.0}},
                                },
                            ],
                        }
                    },
                },
            )

        async def run():
            async with _client(handler) as client:
                return await fetch_historical_series(
                    client,
                    CmcConfig(cmc.DEFAULT_API_HOST, "test-key", "basic"),
                    1,
                    count=2,
                    interval="daily",
                )

        coin, quotes = asyncio.run(run())
        self.assertEqual(coin["slug"], "bitcoin")
        self.assertEqual([item["quote"]["USD"]["price"] for item in quotes], [100.0, 101.0])


if __name__ == "__main__":
    unittest.main()
