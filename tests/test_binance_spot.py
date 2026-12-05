from backend.binance_spot import build_converter_assets, normalize_market_ticker, _clean_symbol
from fastapi import HTTPException


def test_normalize_market_ticker_keeps_only_requested_quote_asset():
    row = {
        "symbol": "BTCUSDT", "lastPrice": "68000.12",
        "priceChange": "200.12", "priceChangePercent": "0.29",
        "highPrice": "69000", "lowPrice": "66000",
        "volume": "123.4", "quoteVolume": "8400000",
        "bidPrice": "67999.9", "bidQty": "1.2",
        "askPrice": "68000.2", "askQty": "0.8",
        "count": 12345, "openTime": 1, "closeTime": 2,
    }
    normalized = normalize_market_ticker(row, "USDT")
    assert normalized is not None
    assert normalized["base_asset"] == "BTC"
    assert normalized["last_price"] == 68000.12
    assert normalized["quote_volume"] == 8400000.0
    assert normalized["bid_price"] == 67999.9
    assert normalized["ask_price"] == 68000.2
    assert normalize_market_ticker(row, "USDC") is None


def test_clean_symbol_rejects_malformed_pairs():
    try:
        _clean_symbol("BTC/USDT")
    except HTTPException as exc:
        assert exc.status_code == 422
    else:
        raise AssertionError("Malformed pair must be rejected")


def test_clean_symbol_accepts_usdt_pair():
    assert _clean_symbol("btcusdt") == "BTCUSDT"


def test_converter_assets_prefers_usdt_pairs_and_adds_quote_reference():
    usdt_rows = [{
        "base_asset": "BTC", "symbol": "BTCUSDT", "name": "Bitcoin",
        "quote_asset": "USDT", "last_price": 68000.0,
        "price_change_percent": 2.5, "quote_volume": 1000000,
        "close_time": 123456,
    }]
    usdc_rows = [
        {
            "base_asset": "BTC", "symbol": "BTCUSDC", "name": "Bitcoin",
            "quote_asset": "USDC", "last_price": 67900.0,
            "price_change_percent": 2.0, "quote_volume": 900000,
            "close_time": 123450,
        },
        {
            "base_asset": "SOL", "symbol": "SOLUSDC", "name": "Solana",
            "quote_asset": "USDC", "last_price": 150.0,
            "price_change_percent": 1.0, "quote_volume": 500000,
            "close_time": 123455,
        },
    ]
    assets = build_converter_assets(usdt_rows, usdc_rows)
    by_symbol = {item["symbol"]: item for item in assets}
    assert by_symbol["BTC"]["pair_symbol"] == "BTCUSDT"
    assert by_symbol["BTC"]["price_quote"] == 68000.0
    assert by_symbol["SOL"]["pair_symbol"] == "SOLUSDC"
    assert by_symbol["SOL"]["quote_asset"] == "USDC"
    assert by_symbol["USDT"]["is_quote_reference"] is True
    assert by_symbol["USDT"]["price_quote"] == 1.0



def test_converter_assets_rank_live_binance_markets_by_volume():
    usdt_rows = [
        {
            "base_asset": "ETH", "symbol": "ETHUSDT", "name": "Ethereum",
            "quote_asset": "USDT", "last_price": 3000.0,
            "quote_volume": 200.0, "close_time": 10,
        },
        {
            "base_asset": "BTC", "symbol": "BTCUSDT", "name": "Bitcoin",
            "quote_asset": "USDT", "last_price": 60000.0,
            "quote_volume": 900.0, "close_time": 11,
        },
    ]
    usdc_rows = [
        {
            "base_asset": "SOL", "symbol": "SOLUSDC", "name": "Solana",
            "quote_asset": "USDC", "last_price": 150.0,
            "quote_volume": 500.0, "close_time": 12,
        },
    ]

    assets = build_converter_assets(usdt_rows, usdc_rows)
    assert [item["symbol"] for item in assets] == ["USDT", "BTC", "SOL", "ETH"]
    assert assets[0]["is_quote_reference"] is True
    assert all(item["pair_symbol"] in {"USDT", "BTCUSDT", "SOLUSDC", "ETHUSDT"} for item in assets)
