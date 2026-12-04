from backend.binance_spot import normalize_market_ticker, _clean_symbol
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
