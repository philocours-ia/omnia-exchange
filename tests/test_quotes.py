from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException, Response

from backend.cmc import CmcConfig
from backend.main import app
from backend.quotes import build_omnia_rate_rows, purchase_simulation


class PurchaseSimulationTests(unittest.TestCase):
    def test_three_usd_quote_returns_only_final_customer_total(self) -> None:
        async def run():
            with patch(
                "backend.quotes._usd_mga_reference",
                new=AsyncMock(return_value={"rate": 4500.0, "date": "2026-12-04", "provider": "BFM"}),
            ), patch(
                "backend.quotes.get_cmc_config",
                return_value=CmcConfig("https://pro-api.coinmarketcap.com", "", "basic"),
            ):
                return await purchase_simulation(Response(), amount_usd=3.0, symbol="USD")

        result = asyncio.run(run())
        self.assertEqual(result["estimated_total_mga"], 14310.0)
        self.assertEqual(result["mode"], "simulation_only")
        self.assertNotIn("market_value_mga", result)
        self.assertNotIn("platform_margin_mga", result)
        self.assertNotIn("platform_sell_margin_percent", result)
        self.assertNotIn("reference_usd_mga", result)
        self.assertIn("Aucun ordre", result["notice"])

    def test_crypto_simulation_uses_the_coinmarketcap_unit_price(self) -> None:
        async def run():
            with patch(
                "backend.quotes._usd_mga_reference",
                new=AsyncMock(return_value={"rate": 4500.0, "date": "2026-12-04", "provider": "BFM"}),
            ), patch(
                "backend.quotes.get_cmc_config",
                return_value=CmcConfig("https://pro-api.coinmarketcap.com", "test-key", "basic"),
            ), patch(
                "backend.quotes.fetch_quotes",
                new=AsyncMock(return_value=[{"symbol": "BTC"}]),
            ), patch(
                "backend.quotes.normalize_cmc_asset",
                return_value={
                    "name": "Bitcoin", "symbol": "BTC", "price_usd": 60000.0,
                    "market_cap_rank": 1, "last_updated": "2026-12-04T07:00:00Z",
                },
            ):
                return await purchase_simulation(Response(), amount_usd=3.0, symbol="BTC")

        result = asyncio.run(run())
        self.assertEqual(result["estimated_asset_quantity"], 0.00005)
        self.assertEqual(result["estimated_total_mga"], 14310.0)

    def test_omnia_buy_sell_rates_use_market_bid_ask_in_mga(self) -> None:
        rates = build_omnia_rate_rows(
            [{
                "symbol": "BTC",
                "name": "Bitcoin",
                "icon_url": None,
                "icon_fallback": "B",
                "pair_symbol": "BTCUSDT",
                "quote_asset": "USDT",
                "price_quote": 10.0,
                "bid_price": 9.9,
                "ask_price": 10.1,
                "quote_volume": 1000.0,
            }],
            {"USDT": 4500.0},
        )
        self.assertEqual(len(rates), 1)
        self.assertAlmostEqual(rates[0]["buy_price_mga"], 41877.0)
        self.assertAlmostEqual(rates[0]["sell_price_mga"], 48177.0)

    def test_quote_simulation_routes_are_registered(self) -> None:
        paths = app.openapi()["paths"]
        self.assertIn("/api/quotes/purchase-simulation", paths)
        self.assertIn("/api/quotes/omnia-rates", paths)

    def test_crypto_simulation_fails_closed_without_cmc_key(self) -> None:
        async def run():
            with patch(
                "backend.quotes.get_cmc_config",
                return_value=CmcConfig("https://pro-api.coinmarketcap.com", "", "basic"),
            ):
                return await purchase_simulation(Response(), amount_usd=3.0, symbol="BTC")

        with self.assertRaises(HTTPException) as captured:
            asyncio.run(run())
        self.assertEqual(captured.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
